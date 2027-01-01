"""AI Private Credit Monitor engine for Alpha Macro Horizon & Metis.

Tracks the shadow balance sheet funding the AI boom across three distinct risk buckets:
  1. ARR Software Credit (Databricks model) — recurring enterprise software revenue backing
     senior secured term loans and bank revolvers.
  2. GPU-Collateralized Neocloud Debt (CoreWeave / xAI / Crusoe model) — equipment-backed
     delayed draw term loans (DDTLs) facing rapid 3-year chip depreciation ("GPU Treadmill").
  3. Data Center & Power Infrastructure JVs (Meta/Blue Owl Hyperion, Oracle, Vantage) —
     long-duration real assets backed by hyperscaler leases and power purchase agreements.

Data layers:
  - FRED macro credit series: SOFR, HY OAS, BBB OAS, Fed SLOOS C&I tightening, BUSLOANS.
  - Public market canaries (yfinance): Alt-Manager lenders, public BDCs (+ P/NAV & yield),
    and public AI infra / neocloud borrowers vs. SPY & HYG.
  - Live SEC EDGAR EFTS BDC / private-fund 10-Q & 10-K filing X-ray for key borrowers.
  - Structured verified deal ledger (16 landmark 2024–2026 deals) enriched with live SOFR
    all-in yield estimates, volume/bucket rollups, lender syndicate matrix, and glossary.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html as html_lib
import json
import math
import re
import sqlite3
import statistics
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus
import xml.etree.ElementTree as ET

import requests
import yfinance as yf

from .insider import SEC_HEADERS
from .macro_engine import _fetch_fred_batch

AI_CREDIT_CACHE_KEY = "ai_credit_snapshot"
AI_CREDIT_TTL_SECONDS = 6 * 3600

_REFRESH_LOCK = threading.Lock()

FRED_CREDIT_SERIES: Dict[str, Dict[str, str]] = {
    "SOFR": {"label": "SOFR Overnight Rate", "unit": "%", "freq": "daily"},
    "BAMLH0A0HYM2": {"label": "US High Yield OAS", "unit": "%", "freq": "daily"},
    "BAMLC0A4CBBB": {"label": "BBB Corporate OAS", "unit": "%", "freq": "daily"},
    "DRTSCILM": {"label": "Banks Tightening C&I (SLOOS)", "unit": "%", "freq": "quarterly"},
    "BUSLOANS": {"label": "Commercial & Industrial Loans", "unit": "$B", "freq": "monthly"},
}

LENDER_TICKERS: List[Tuple[str, str]] = [
    ("BX", "Blackstone"),
    ("OWL", "Blue Owl Capital"),
    ("APO", "Apollo Global"),
    ("ARES", "Ares Management"),
    ("KKR", "KKR & Co."),
    ("CG", "Carlyle Group"),
]

BDC_TICKERS: List[Tuple[str, str]] = [
    ("BIZD", "VanEck BDC Income ETF"),
    ("ARCC", "Ares Capital Corp"),
    ("OBDC", "Blue Owl Capital Corp"),
    ("BXSL", "Blackstone Secured Lending"),
    ("HTGC", "Hercules Capital"),
    ("FSK", "FS KKR Capital Corp"),
]

BORROWER_TICKERS: List[Tuple[str, str]] = [
    ("CRWV", "CoreWeave"),
    ("NBIS", "Nebius Group"),
    ("APLD", "Applied Digital"),
    ("IREN", "IREN Limited"),
    ("ORCL", "Oracle Corp"),
    ("EQIX", "Equinix"),
    ("DLR", "Digital Realty"),
]

EXTRA_LENDER_QUOTES: Dict[str, str] = {
    "JPM": "JPMorgan Chase",
    "MS": "Morgan Stanley",
}

BUCKET_META: Dict[str, Dict[str, str]] = {
    "arr_software": {
        "label": "ARR Software Credit",
        "short_label": "ARR Software",
        "typical_spread": "SOFR + 100–450 bps",
        "collateral_summary": "Contracted enterprise SaaS / data platform recurring revenue & IP.",
        "key_risk": "Lower hardware obsolescence risk; primary risk is customer churn, AI repricing, or valuation compression before IPO.",
        "anchor_example": "Databricks ($7.05B total), OpenAI ($4B revolver), Anthropic ($2.5B revolver)",
    },
    "gpu_neocloud": {
        "label": "GPU Neocloud Debt",
        "short_label": "GPU Neocloud",
        "typical_spread": "SOFR + 550–850 bps",
        "collateral_summary": "Ring-fenced Nvidia GPU clusters (H100/H200/Blackwell) + signed compute off-take contracts.",
        "key_risk": "GPU Treadmill: 3-year chip depreciation cycles vs. 5–7-year debt tenors; parent unsecured notes diverge sharply from secured SPVs.",
        "anchor_example": "CoreWeave (~$20.3B tracked facilities), xAI ($5B), Crusoe ($3.4B)",
    },
    "dc_infra_jv": {
        "label": "Data Center & Power JVs",
        "short_label": "Data Center JV",
        "typical_spread": "SOFR + 175–350 bps / IG ABS",
        "collateral_summary": "Land, powered shells, substations, cooling, and 15–20 year hyperscaler lease streams.",
        "key_risk": "Permitting/grid-interconnect delays, interest-rate duration, and single-tenant concentration on mega-campuses.",
        "anchor_example": "Meta–Blue Owl Hyperion ($27B), Oracle ($18B), Blackstone/QTS ($10B)",
    },
}

EDGAR_BORROWER_QUERIES: List[Tuple[str, str, str]] = [
    ("Databricks", '"Databricks" "Schedule of Investments"', "arr_software"),
    ("CoreWeave", '"CoreWeave" "SOFR"', "gpu_neocloud"),
    ("Vantage Data Centers", '"Vantage Data Centers" "Schedule of Investments"', "dc_infra_jv"),
    ("Applied Digital", '"Applied Digital" "Schedule of Investments"', "gpu_neocloud"),
    ("xAI", '"xAI" "Schedule of Investments"', "gpu_neocloud"),
    ("Anthropic", '"Anthropic" "Schedule of Investments"', "arr_software"),
]

LENDER_INFO_MAP: Dict[str, Dict[str, Optional[str]]] = {
    "Blackstone": {"ticker": "BX", "role_note": "Dominant anchor across GPU DDTLs (CoreWeave), data centers (QTS), and software direct lending."},
    "Blue Owl": {"ticker": "OWL", "role_note": "Co-anchors Mega-Campus JVs (Meta Hyperion, Crusoe Abilene, Oracle) plus ARR software loans."},
    "JPMorgan": {"ticker": "JPM", "role_note": "Lead bank arranger bridging Wall Street revolvers with private credit syndicates (Databricks, Oracle)."},
    "Apollo": {"ticker": "APO", "role_note": "Direct lending and insurance-backed capital targeting first-lien AI software & IG infrastructure."},
    "Ares": {"ticker": "ARES", "role_note": "Major BDC & infra-credit lender active in hyperscale data center platforms (Vantage) and software."},
    "Macquarie": {"ticker": None, "role_note": "Specialist infrastructure & equipment financier backing early GPU SPVs (Lambda, Applied Digital)."},
    "Morgan Stanley": {"ticker": "MS", "role_note": "Arranger of hybrid debt/equity cluster packages including xAI and investment-grade AI builds."},
    "Carlyle": {"ticker": "CG", "role_note": "Credit & co-invest participant across neocloud GPU debt and mid-market tech direct lending."},
    "Magnetar": {"ticker": None, "role_note": "Early pioneer structuring asset-backed GPU-as-collateral debt alongside Blackstone on CoreWeave."},
}

AI_CREDIT_DEALS: List[Dict[str, Any]] = [
    # --- Bucket 1: ARR Software Credit ---
    {
        "id": "databricks-2025-package",
        "borrower": "Databricks",
        "ticker": None,
        "bucket": "arr_software",
        "bucket_label": "ARR Software",
        "structure": "ARR Term Loan",
        "size_b": 5.25,
        "date": "Jan 2025",
        "lead_lenders": ["JPMorgan", "Blackstone", "Apollo", "Blue Owl"],
        "pricing_label": "SOFR + 450 bps",
        "spread_bps": 450,
        "maturity": "2030–2031",
        "collateral": "First-lien claim on enterprise ARR contracts & IP",
        "purpose": "Non-dilutive growth capital, AI product buildout, and employee tender/tax liquidity alongside $10B Series J.",
        "status": "Performing",
        "how_it_works": "Instead of lending against EBITDA (which high-growth AI firms reinvest), lenders size the $2.25B term loan + $500M DDTL against contracted Annual Recurring Revenue alongside a $2.5B bank revolver.",
        "risk_note": "Minimal chip-depreciation exposure, though covenant tests rely on keeping net dollar retention and enterprise software renewals high.",
        "source_label": "Private Equity Wire / PR Newswire",
        "source_url": "https://www.privateequitywire.co.uk/",
    },
    {
        "id": "databricks-2026-extension",
        "borrower": "Databricks (Extension)",
        "ticker": None,
        "bucket": "arr_software",
        "bucket_label": "ARR Software",
        "structure": "ARR Term Loan",
        "size_b": 1.80,
        "date": "Jan 2026",
        "lead_lenders": ["JPMorgan", "Blackstone", "Apollo"],
        "pricing_label": "SOFR + 400–450 bps",
        "spread_bps": 425,
        "maturity": "2031+",
        "collateral": "Expanded first-lien ARR & corporate balance sheet",
        "purpose": "Upsized total debt capacity past $7B (expanding revolving line toward ~$3.65B) to fund acquisitions and R&D.",
        "status": "Performing",
        "how_it_works": "As Databricks scaled past a $5.4B+ revenue run-rate, lenders extended extra capacity inside the same senior secured structure — showing strong institutional comfort with software-layer AI cash flows.",
        "risk_note": "Signals late-stage private tech using permanent debt as a bridge to IPO while rates stay elevated.",
        "source_label": "SiliconANGLE / Seeking Alpha",
        "source_url": "https://siliconangle.com/",
    },
    {
        "id": "openai-2024-revolver",
        "borrower": "OpenAI",
        "ticker": None,
        "bucket": "arr_software",
        "bucket_label": "ARR Software",
        "structure": "Bank Revolver",
        "size_b": 4.00,
        "date": "Oct 2024",
        "lead_lenders": ["JPMorgan", "Morgan Stanley"],
        "pricing_label": "SOFR + 100 bps",
        "spread_bps": 100,
        "maturity": "2027",
        "collateral": "Relationship-backed senior corporate credit line",
        "purpose": "Working-capital liquidity cushion alongside $6.6B equity raise without taking on expensive high-yield debt.",
        "status": "Performing",
        "how_it_works": "A classic investment-grade-style bank revolver: undrawn until needed, priced very tightly at SOFR + 100 bps because major Wall Street banks want flagship advisory & IPO relationships.",
        "risk_note": "Low spread leaves banks minimal cushion if cash burn accelerates, making equity backing the true support.",
        "source_label": "Reuters / CNBC",
        "source_url": "https://www.reuters.com/",
    },
    {
        "id": "anthropic-2025-revolver",
        "borrower": "Anthropic",
        "ticker": None,
        "bucket": "arr_software",
        "bucket_label": "ARR Software",
        "structure": "Bank Revolver",
        "size_b": 2.50,
        "date": "May 2025",
        "lead_lenders": ["Morgan Stanley", "JPMorgan"],
        "pricing_label": "SOFR + 100–125 bps",
        "spread_bps": 115,
        "maturity": "2030",
        "collateral": "Unsecured 5-year senior revolving credit facility",
        "purpose": "Flexible balance-sheet liquidity to smooth massive compute pre-commitments and enterprise scaling.",
        "status": "Performing",
        "how_it_works": "Like OpenAI's line, a bank syndicate extends 5-year revolving credit as a liquidity backstop rather than financing individual GPU racks directly.",
        "risk_note": "Relies on continued hyperscaler cloud partnerships and rapid enterprise API revenue scaling.",
        "source_label": "CNBC / SEC 10-Q References",
        "source_url": "https://www.cnbc.com/",
    },
    {
        "id": "scale-ai-2025-credit",
        "borrower": "Scale AI",
        "ticker": None,
        "bucket": "arr_software",
        "bucket_label": "ARR Software",
        "structure": "ARR Term Loan",
        "size_b": 1.00,
        "date": "2025",
        "lead_lenders": ["JPMorgan", "Apollo"],
        "pricing_label": "SOFR + 350–425 bps",
        "spread_bps": 390,
        "maturity": "2029–2030",
        "collateral": "Enterprise & defense data-labeling contracts",
        "purpose": "Working capital and strategic expansion in frontier-model evaluation and government AI contracts.",
        "status": "Performing",
        "how_it_works": "Contracted cash flows from frontier labs and federal customers give lenders predictable revenue visibility comparable to mid-cap enterprise SaaS.",
        "risk_note": "Customer concentration risk if top frontier-lab buyers shift training pipelines in-house.",
        "source_label": "Bloomberg / SEC EDGAR",
        "source_url": "https://www.sec.gov/edgar/search/",
    },
    # --- Bucket 2: GPU Neocloud Debt ---
    {
        "id": "coreweave-2024-ddtl",
        "borrower": "CoreWeave (DDTL 2.0)",
        "ticker": "CRWV",
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "GPU-Backed / DDTL",
        "size_b": 7.50,
        "date": "May 2024",
        "lead_lenders": ["Blackstone", "Magnetar", "Carlyle"],
        "pricing_label": "~SOFR + 750 bps",
        "spread_bps": 750,
        "maturity": "2029",
        "collateral": "Nvidia H100/H200 clusters + Microsoft/Meta compute contracts",
        "purpose": "Rapidly procure tens of thousands of GPUs to fulfill contracted AI training and inference backlogs.",
        "status": "Bifurcated",
        "how_it_works": "A Delayed Draw Term Loan (DDTL) placed inside a bankruptcy-remote SPV: CoreWeave draws cash only as Nvidia delivers chips and signed customer contracts kick in to amortize the loan.",
        "risk_note": "Pioneer of the GPU-as-collateral boom — protected at the SPV level, but requires aggressive amortization before next-gen chips erode resale value.",
        "source_label": "CoreWeave / Blackstone",
        "source_url": "https://www.coreweave.com/",
    },
    {
        "id": "coreweave-2026-meta-facility",
        "borrower": "CoreWeave (Meta-Backed)",
        "ticker": "CRWV",
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "GPU-Backed / DDTL",
        "size_b": 8.50,
        "date": "Early 2026",
        "lead_lenders": ["Blackstone", "Magnetar"],
        "pricing_label": "~SOFR + 600 bps",
        "spread_bps": 600,
        "maturity": "2030–2031",
        "collateral": "Blackwell GPU racks + long-term Meta off-take contract",
        "purpose": "Fund next-generation Blackwell data center deployments anchored by investment-grade hyperscaler demand.",
        "status": "Performing",
        "how_it_works": "Because Meta sits on the other side of the compute contract, lenders essentially underwrite Meta's creditworthiness with the physical GPUs pledged as extra collateral.",
        "risk_note": "Contract renewal risk at year 4–5 when newer chip architectures arrive and CapEx must repeat.",
        "source_label": "Private Equity Wire / Dealroom",
        "source_url": "https://www.privateequitywire.co.uk/",
    },
    {
        "id": "coreweave-2026-late-ddtl",
        "borrower": "CoreWeave (Late 2026 DDTL)",
        "ticker": "CRWV",
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "GPU-Backed / DDTL",
        "size_b": 4.30,
        "date": "Late 2026",
        "lead_lenders": ["Blackstone", "Apollo", "Carlyle"],
        "pricing_label": "SOFR + 650–800 bps",
        "spread_bps": 725,
        "maturity": "2031",
        "collateral": "Ring-fenced backlog contracts (vs. unsecured parent notes)",
        "purpose": "Bridge massive ~$50B total debt footprint and backlog capex alongside customer prepayments and equity issuance.",
        "status": "Watch / Stress",
        "how_it_works": "Case study in credit bifurcation: secured, contract-ring-fenced loans traded near par while CoreWeave's unsecured parent-level notes widened sharply toward 15%–16% yields.",
        "risk_note": "Primary canary for the entire 'GPU Treadmill' — if secured lenders stop rolling DDTLs, equity absorbs the shock first.",
        "source_label": "NYLIM / CoreWeave IR",
        "source_url": "https://www.coreweave.com/",
    },
    {
        "id": "xai-colossus-debt",
        "borrower": "xAI (Colossus Cluster)",
        "ticker": None,
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "GPU-Backed / DDTL",
        "size_b": 5.00,
        "date": "2025–2026",
        "lead_lenders": ["Morgan Stanley", "Apollo"],
        "pricing_label": "SOFR + 650–775 bps",
        "spread_bps": 710,
        "maturity": "2030",
        "collateral": "Memphis Colossus GPU hardware & corporate guarantees",
        "purpose": "Scale custom supercomputer cluster capacity without relying purely on dilutive venture equity.",
        "status": "Bifurcated",
        "how_it_works": "Blends equipment-style secured debt with institutional credit distribution coordinated by Morgan Stanley alongside parallel mega-equity rounds.",
        "risk_note": "Single-company usage risk (less diversified multi-tenant off-take than hyperscale neocloud contracts).",
        "source_label": "SEC EDGAR / Bloomberg",
        "source_url": "https://www.sec.gov/edgar/search/",
    },
    {
        "id": "crusoe-abilene-debt",
        "borrower": "Crusoe (Abilene / Stargate)",
        "ticker": None,
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "Infra JV / ABS",
        "size_b": 3.40,
        "date": "2024–2025",
        "lead_lenders": ["Blue Owl", "JPMorgan"],
        "pricing_label": "SOFR + 400–550 bps",
        "spread_bps": 475,
        "maturity": "2031+",
        "collateral": "Abilene, TX powered campus + long-term lease contracts",
        "purpose": "Build one of the flagship mega-scale AI training campuses in West Texas.",
        "status": "Performing",
        "how_it_works": "Pairs real-estate project finance (land, power interconnects, cooling buildings) with long-term tenant commitments inside a dedicated joint venture.",
        "risk_note": "Construction timeline, transformer lead times, and regional power grid constraints.",
        "source_label": "JPMorgan / Blue Owl",
        "source_url": "https://www.blueowl.com/",
    },
    {
        "id": "applied-digital-hpc",
        "borrower": "Applied Digital / Fluidstack",
        "ticker": "APLD",
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "GPU-Backed / DDTL",
        "size_b": 1.60,
        "date": "2025–2026",
        "lead_lenders": ["Macquarie"],
        "pricing_label": "SOFR + 600–800 bps",
        "spread_bps": 700,
        "maturity": "2029–2030",
        "collateral": "North Dakota HPC hosting campuses & contracted leases",
        "purpose": "Convert/expand high-density liquid-cooled AI data centers while minimizing parent dilution.",
        "status": "Bifurcated",
        "how_it_works": "Specialized infrastructure capital and private credit BDCs fund construction phases step-by-step against lease milestones (confirmed via live BDC 10-Q filings).",
        "risk_note": "Higher execution risk than Tier-1 hyperscalers; heavy equity volatility around lease signings.",
        "source_label": "SEC EDGAR 10-Q Filings",
        "source_url": "https://www.sec.gov/edgar/search/",
    },
    {
        "id": "lambda-gpu-spv",
        "borrower": "Lambda Labs (GPU SPV)",
        "ticker": None,
        "bucket": "gpu_neocloud",
        "bucket_label": "GPU Neocloud",
        "structure": "GPU-Backed / DDTL",
        "size_b": 0.50,
        "date": "Apr 2024",
        "lead_lenders": ["Macquarie"],
        "pricing_label": "SOFR + 650–750 bps",
        "spread_bps": 700,
        "maturity": "2028",
        "collateral": "Ring-fenced Nvidia H100 GPUs in dedicated SPV",
        "purpose": "Expand developer-focused cloud GPU inventory ahead of larger institutional rounds.",
        "status": "Performing",
        "how_it_works": "Classic blueprint for mid-sized neocloud financing: isolate GPUs inside a Special Purpose Vehicle (SPV) so lenders control the hardware if payments slip.",
        "risk_note": "Rapid price compression on H100 rental rates as newer Blackwell capacity scales.",
        "source_label": "Macquarie / TechCrunch",
        "source_url": "https://techcrunch.com/",
    },
    # --- Bucket 3: Data Center & Power JVs ---
    {
        "id": "meta-blue-owl-hyperion",
        "borrower": "Meta–Blue Owl (Hyperion JV)",
        "ticker": None,
        "bucket": "dc_infra_jv",
        "bucket_label": "Data Center JV",
        "structure": "Infra JV / ABS",
        "size_b": 27.00,
        "date": "2025–2026",
        "lead_lenders": ["Blue Owl"],
        "pricing_label": "IG-Grade ~5.5–6.5% Fixed",
        "spread_bps": 210,
        "maturity": "2035+",
        "collateral": "Massive Louisiana Hyperion data center campus + Meta lease",
        "purpose": "Finance multi-gigawatt AI campus buildout largely off Meta's primary balance sheet via structured JV.",
        "status": "Performing",
        "how_it_works": "Hyperscaler puts in land/demand commitment while Blue Owl and institutional bondholders supply the bulk of long-duration capital backed by lease payments.",
        "risk_note": "Shows how Big Tech shifts CapEx off corporate balance sheets into private credit & insurance portfolios.",
        "source_label": "AMCompute / Financial Press",
        "source_url": "https://www.blueowl.com/",
    },
    {
        "id": "oracle-mega-campus-debt",
        "borrower": "Oracle AI Mega-Campuses",
        "ticker": "ORCL",
        "bucket": "dc_infra_jv",
        "bucket_label": "Data Center JV",
        "structure": "Infra JV / ABS",
        "size_b": 18.00,
        "date": "2025–2026",
        "lead_lenders": ["JPMorgan", "Blue Owl"],
        "pricing_label": "SOFR + 200–325 bps",
        "spread_bps": 265,
        "maturity": "2032+",
        "collateral": "Dedicated OCI AI cloud campuses & power contracts",
        "purpose": "Fund enormous multi-year OCI buildout tied to frontier AI training commitments.",
        "status": "Bifurcated",
        "how_it_works": "Combines bank construction syndications with private-credit JV partners so Oracle can expand megawatts faster than organic free cash flow allows.",
        "risk_note": "Leverage creep and negative FCF pressure during peak construction quarters.",
        "source_label": "Private Equity Wire / Oracle",
        "source_url": "https://www.oracle.com/",
    },
    {
        "id": "blackstone-qts-dlr-jv",
        "borrower": "Blackstone / QTS & Digital Realty JV",
        "ticker": None,
        "bucket": "dc_infra_jv",
        "bucket_label": "Data Center JV",
        "structure": "Infra JV / ABS",
        "size_b": 10.00,
        "date": "2024–2026",
        "lead_lenders": ["Blackstone"],
        "pricing_label": "SOFR + 225–300 bps",
        "spread_bps": 260,
        "maturity": "2033+",
        "collateral": "Hyperscale real estate campuses in Northern VA, Dallas, Frankfurt",
        "purpose": "Develop multi-gigawatt powered shells pre-leased to investment-grade cloud providers.",
        "status": "Performing",
        "how_it_works": "20-to-30-year real estate lifespans match pension and insurer liabilities cleanly — much less volatile than short-lived GPU chip collateral.",
        "risk_note": "Power substation bottlenecks and rising municipal pushback on local grid/water load.",
        "source_label": "Blackstone IR",
        "source_url": "https://www.blackstone.com/",
    },
    {
        "id": "vantage-data-centers-abs",
        "borrower": "Vantage Data Centers",
        "ticker": None,
        "bucket": "dc_infra_jv",
        "bucket_label": "Data Center JV",
        "structure": "Infra JV / ABS",
        "size_b": 9.20,
        "date": "2024–2026",
        "lead_lenders": ["Ares", "Apollo"],
        "pricing_label": "ABS / SOFR + 250–375 bps",
        "spread_bps": 310,
        "maturity": "2030–2034",
        "collateral": "Securitized multi-tenant hyperscale campus leases",
        "purpose": "Recycle capital from stabilized North American & EU campuses into fresh AI capacity.",
        "status": "Performing",
        "how_it_works": "Bundles long-term data center lease checks into Asset-Backed Securities (ABS) and private BDC tranches (visible directly in Ares Strategic Income Fund 10-Q filings).",
        "risk_note": "Refinancing risk if long-term Treasury yields stay higher when fixed-rate ABS tranches mature.",
        "source_label": "SEC EDGAR (Ares 10-Q)",
        "source_url": "https://www.sec.gov/edgar/search/",
    },
]

CREDIT_GLOSSARY: List[Dict[str, str]] = [
    {
        "term": "Private Credit vs. Bank Loans",
        "category": "Basics",
        "definition": "Direct loans originated by non-bank asset managers (Blackstone, Apollo, Blue Owl, Ares) and insurance funds instead of traditional banks. They usually float above SOFR, trade less frequently, and earn higher spreads for locking up capital.",
    },
    {
        "term": "ARR-Backed Term Loan (Databricks Model)",
        "category": "Structures",
        "definition": "A loan sized off contracted Annual Recurring Revenue (ARR) rather than EBITDA profit. Fast-growing AI software giants like Databricks borrow against sticky enterprise renewals to fund R&D or employee liquidity without issuing equity.",
    },
    {
        "term": "SOFR + Spread (bps)",
        "category": "Pricing",
        "definition": "Floating-rate formula: Secured Overnight Financing Rate (benchmark cash rate) plus a risk spread measured in basis points (100 bps = 1.00%). If SOFR is 4.20% and spread is 450 bps, the borrower pays ~8.70% annual interest.",
    },
    {
        "term": "DDTL (Delayed Draw Term Loan)",
        "category": "Structures",
        "definition": "A committed loan line drawn in chunks over time as milestones happen — for example, drawing cash only when Nvidia actually delivers GPU racks or a customer lease goes live. Popular in CoreWeave builds.",
    },
    {
        "term": "GPU-Collateralized SPV & 'GPU Treadmill'",
        "category": "Risk",
        "definition": "Lenders place GPUs inside a ring-fenced Special Purpose Vehicle (SPV) as collateral. The 'GPU Treadmill' is the mismatch between 3-year chip obsolescence and 5–7-year debt maturities — requiring rapid paydown before hardware loses value.",
    },
    {
        "term": "BDC & Schedule of Investments (10-Q/10-K)",
        "category": "Filings",
        "definition": "Business Development Companies (BXSL, OBDC, ARCC, HTGC, FSK) are publicly reporting private-credit funds. Every quarter their SEC Schedule of Investments discloses exact borrowers, spreads, maturity dates, cost, and fair value.",
    },
    {
        "term": "Mark-to-Par (¢ on the $)",
        "category": "Filings",
        "definition": "Ratio of a loan's reported Fair Value to its Principal Cost in a BDC filing. Healthy loans sit near 99¢–100¢ on the dollar. A drop toward 90¢–95¢ signals stress or borrower trouble well before a headline default.",
    },
    {
        "term": "PIK Toggle (Payment-in-Kind)",
        "category": "Risk",
        "definition": "Allows a borrower to pay interest by piling more debt onto the loan balance instead of sending cash. Occasional PIK at origination is normal; a surprise shift from cash interest to PIK is an early private-credit warning flag.",
    },
    {
        "term": "Off-Balance-Sheet Data Center JV",
        "category": "Structures",
        "definition": "A joint venture (like Meta–Blue Owl's Hyperion) where private credit owns most of the physical building and leases it back to a hyperscaler — keeping billions of construction debt off the Big Tech company's main balance sheet.",
    },
    {
        "term": "Senior Secured vs. Unsecured Parent Notes",
        "category": "Risk",
        "definition": "In late-2026 neocloud stress tests, ring-fenced SPV loans backed by contracts traded near par while parent-level unsecured bonds blew out to 15%–16% yields. Where you sit in the capital stack decides everything.",
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(val)))


def _scale(val: Optional[float], lo: float, hi: float, default: float = 50.0) -> float:
    if val is None or not math.isfinite(val) or hi == lo:
        return default
    return _clamp(((val - lo) / (hi - lo)) * 100.0)


def _median_valid(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None and math.isfinite(v)]
    if not clean:
        return None
    return round(statistics.median(clean), 2)


def _safe_float(val: Any) -> Optional[float]:
    try:
        v = float(val)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _normalize_div_yield(raw: Any) -> Optional[float]:
    v = _safe_float(raw)
    if v is None or v <= 0:
        return None
    # yfinance occasionally reports percentage (9.4) vs decimal (0.094) depending on security/version
    if v < 0.45:
        v = v * 100.0
    return round(v, 2) if 0.0 < v <= 35.0 else None


def _fetch_fred_credit_series() -> Dict[str, Any]:
    raw_map = _fetch_fred_batch(list(FRED_CREDIT_SERIES.keys()), months_back=24)
    out: Dict[str, Any] = {}
    for sid, meta in FRED_CREDIT_SERIES.items():
        pts = sorted(raw_map.get(sid) or [], key=lambda p: p[0])
        if not pts:
            continue
        latest_date, latest_val = pts[-1]
        n = len(pts)

        # Approximate 1M / 3M / YoY lookups according to series frequency
        freq = meta["freq"]
        idx_1m = max(0, n - (22 if freq == "daily" else 2 if freq == "monthly" else 1))
        idx_3m = max(0, n - (65 if freq == "daily" else 4 if freq == "monthly" else 2))
        idx_1y = max(0, n - (252 if freq == "daily" else 13 if freq == "monthly" else 5))

        delta_1m = round(latest_val - pts[idx_1m][1], 2) if n > 1 else None
        delta_3m = round(latest_val - pts[idx_3m][1], 2) if n > 2 else None
        yoy_pct = (
            round(((latest_val / pts[idx_1y][1]) - 1.0) * 100.0, 2)
            if n > 4 and pts[idx_1y][1] > 0
            else None
        )
        # Sample up to 18 evenly spaced points for crisp sparklines
        step = max(1, len(pts) // 18)
        sampled = pts[::step]
        if sampled[-1][0] != latest_date:
            sampled.append(pts[-1])
        out[sid] = {
            "id": sid,
            "label": meta["label"],
            "unit": meta["unit"],
            "freq": freq,
            "latest_date": latest_date,
            "latest_value": round(latest_val, 2),
            "delta_1m": delta_1m,
            "delta_3m": delta_3m,
            "yoy_pct": yoy_pct,
            "history": [{"date": d, "value": round(v, 2)} for d, v in sampled[-18:]],
        }
    return out


def _fetch_bdc_meta(symbol: str) -> Tuple[Optional[float], Optional[float]]:
    try:
        info = yf.Ticker(symbol).info or {}
        pb = _safe_float(info.get("priceToBook"))
        pnav = round(pb, 2) if pb is not None and 0.2 <= pb <= 3.0 else None
        dy = _normalize_div_yield(info.get("dividendYield"))
        return pnav, dy
    except Exception:
        return None, None


def _compute_ticker_metrics(series: Any, symbol: str, name: str) -> Optional[Dict[str, Any]]:
    try:
        s = series.dropna()
        if len(s) < 2:
            return None
        price = float(s.iloc[-1])
        if not math.isfinite(price) or price <= 0:
            return None
        idx_1m = max(0, len(s) - 22)
        idx_3m = max(0, len(s) - 64)
        p_1m = float(s.iloc[idx_1m])
        p_3m = float(s.iloc[idx_3m])
        hi_52w = float(s.max())
        ret_1m = round(((price / p_1m) - 1.0) * 100.0, 2) if p_1m > 0 else None
        ret_3m = round(((price / p_3m) - 1.0) * 100.0, 2) if p_3m > 0 else None
        dd_52w = round(((price / hi_52w) - 1.0) * 100.0, 2) if hi_52w > 0 else None
        return {
            "symbol": symbol,
            "name": name,
            "price": round(price, 2),
            "ret_1m_pct": ret_1m,
            "ret_3m_pct": ret_3m,
            "drawdown_52w_pct": dd_52w,
        }
    except Exception:
        return None


def _fetch_market_baskets() -> Dict[str, Any]:
    all_pairs = (
        LENDER_TICKERS
        + BDC_TICKERS
        + BORROWER_TICKERS
        + list(EXTRA_LENDER_QUOTES.items())
        + [("SPY", "S&P 500 ETF"), ("HYG", "High Yield Bond ETF")]
    )
    symbols = list(dict.fromkeys(sym for sym, _ in all_pairs))
    name_map = {sym: nm for sym, nm in all_pairs}

    df = None
    try:
        raw = yf.download(symbols, period="1y", progress=False, auto_adjust=True)
        if raw is not None and not raw.empty:
            df = raw["Close"] if "Close" in raw else raw
    except Exception:
        df = None

    quote_map: Dict[str, Dict[str, Any]] = {}
    if df is not None:
        for sym in symbols:
            try:
                if hasattr(df, "columns") and sym in df.columns:
                    item = _compute_ticker_metrics(df[sym], sym, name_map[sym])
                    if item:
                        quote_map[sym] = item
            except Exception:
                continue

    # Fetch P/NAV & yield for BDCs in parallel (guarded)
    bdc_meta: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {sym: pool.submit(_fetch_bdc_meta, sym) for sym, _ in BDC_TICKERS}
        for sym, fut in futs.items():
            try:
                bdc_meta[sym] = fut.result(timeout=12)
            except Exception:
                bdc_meta[sym] = (None, None)

    spy_3m = (quote_map.get("SPY") or {}).get("ret_3m_pct")
    hyg_3m = (quote_map.get("HYG") or {}).get("ret_3m_pct")

    def _pack(pairs: List[Tuple[str, str]], include_bdc: bool = False) -> Dict[str, Any]:
        rows: List[Dict[str, Any]] = []
        for sym, nm in pairs:
            q = dict(quote_map.get(sym) or {"symbol": sym, "name": nm, "price": None, "ret_1m_pct": None, "ret_3m_pct": None, "drawdown_52w_pct": None})
            if include_bdc:
                pnav, dy = bdc_meta.get(sym, (None, None))
                q["price_to_nav"] = pnav
                q["div_yield_pct"] = dy
            rows.append(q)
        ret_3m_med = _median_valid([r.get("ret_3m_pct") for r in rows])
        ret_1m_med = _median_valid([r.get("ret_1m_pct") for r in rows])
        dd_med = _median_valid([r.get("drawdown_52w_pct") for r in rows])
        out: Dict[str, Any] = {
            "tickers": rows,
            "ret_1m_median_pct": ret_1m_med,
            "ret_3m_median_pct": ret_3m_med,
            "drawdown_52w_median_pct": dd_med,
            "vs_spy_3m_pp": round(ret_3m_med - spy_3m, 2) if (ret_3m_med is not None and spy_3m is not None) else None,
        }
        if include_bdc:
            out["median_price_to_nav"] = _median_valid([r.get("price_to_nav") for r in rows])
            out["median_div_yield_pct"] = _median_valid([r.get("div_yield_pct") for r in rows])
        return out

    return {
        "benchmarks": {
            "spy_ret_3m_pct": spy_3m,
            "hyg_ret_3m_pct": hyg_3m,
            "jpm_ret_3m_pct": (quote_map.get("JPM") or {}).get("ret_3m_pct"),
            "ms_ret_3m_pct": (quote_map.get("MS") or {}).get("ret_3m_pct"),
        },
        "lenders": _pack(LENDER_TICKERS),
        "bdcs": _pack(BDC_TICKERS, include_bdc=True),
        "borrowers": _pack(BORROWER_TICKERS),
        "quote_map": quote_map,
    }


def _build_sec_filing_url(cik_raw: str, hit_id: str) -> str:
    cik_digits = "".join(ch for ch in str(cik_raw or "") if ch.isdigit())
    if not cik_digits:
        return "https://www.sec.gov/edgar/search/"
    cik_int = str(int(cik_digits))
    if ":" in str(hit_id or ""):
        acc, fname = str(hit_id).split(":", 1)
        acc_clean = acc.replace("-", "").strip()
        fname_clean = fname.strip()
        if acc_clean and fname_clean:
            return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{fname_clean}"
    return f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik_digits.zfill(10)}&type=10-Q"


def parse_edgar_efts_hits(payload: Dict[str, Any], borrower: str, bucket: str) -> Dict[str, Any]:
    """Parse SEC EDGAR EFTS search-index response into a compact borrower filing X-ray."""
    hits_obj = (payload or {}).get("hits") or {}
    total_raw = hits_obj.get("total")
    if isinstance(total_raw, dict):
        total_filings = int(total_raw.get("value") or 0)
    else:
        total_filings = int(total_raw or 0)

    hits = hits_obj.get("hits") or []
    seen_funds: set[str] = set()
    recent_filings: List[Dict[str, str]] = []
    all_funds: set[str] = set()
    latest_date = ""

    # Sort hits newest file_date first so recent_filings surfaces freshest disclosures
    sorted_hits = sorted(
        hits,
        key=lambda h: str(((h or {}).get("_source") or {}).get("file_date") or ""),
        reverse=True,
    )
    for h in sorted_hits:
        src = (h or {}).get("_source") or {}
        display_names = src.get("display_names") or []
        raw_name = str(display_names[0] if display_names else "Unknown Fund").strip()
        fund_name = raw_name.split("(CIK")[0].strip()
        ciks = src.get("ciks") or []
        cik = str(ciks[0] if ciks else "").zfill(10) if ciks else ""
        form = str(src.get("form") or "").strip()
        file_date = str(src.get("file_date") or "").strip()
        hit_id = str((h or {}).get("_id") or "")
        accession = hit_id.split(":", 1)[0] if ":" in hit_id else hit_id

        if file_date and file_date > latest_date:
            latest_date = file_date
        fund_key = cik or fund_name.lower()
        all_funds.add(fund_key)
        if fund_key not in seen_funds and len(recent_filings) < 4:
            seen_funds.add(fund_key)
            recent_filings.append(
                {
                    "fund_name": fund_name[:68],
                    "cik": cik,
                    "form": form,
                    "file_date": file_date,
                    "accession": accession,
                    "url": _build_sec_filing_url(cik, hit_id),
                }
            )

    return {
        "borrower": borrower,
        "bucket": bucket,
        "total_filings": total_filings,
        "distinct_funds": len(all_funds),
        "latest_file_date": latest_date or None,
        "recent_filings": recent_filings,
    }


def _fetch_edgar_ai_credit_filings() -> List[Dict[str, Any]]:
    headers = dict(SEC_HEADERS)
    headers["Accept"] = "application/json"
    results: List[Dict[str, Any]] = []
    for idx, (borrower, query, bucket) in enumerate(EDGAR_BORROWER_QUERIES):
        if idx > 0:
            time.sleep(0.25)
        parsed = None
        for attempt in range(2):
            try:
                r = requests.get(
                    "https://efts.sec.gov/LATEST/search-index",
                    params={
                        "q": query,
                        "forms": "10-Q,10-K",
                        "dateRange": "custom",
                        "startdt": "2025-07-01",
                    },
                    headers=headers,
                    timeout=18,
                )
                r.encoding = "utf-8"
                if r.status_code == 200:
                    parsed = parse_edgar_efts_hits(r.json(), borrower, bucket)
                    break
            except Exception:
                pass
            if attempt == 0:
                time.sleep(0.5)
        if parsed is not None:
            results.append(parsed)
        else:
            results.append(
                {
                    "borrower": borrower,
                    "bucket": bucket,
                    "total_filings": 0,
                    "distinct_funds": 0,
                    "latest_file_date": None,
                    "recent_filings": [],
                }
            )
    results.sort(key=lambda x: x["total_filings"], reverse=True)
    return results


def enrich_deals_and_rollups(
    deals: List[Dict[str, Any]],
    sofr_pct: Optional[float],
    quote_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
    """Enrich deals with live SOFR all-in yields and compute bucket, structure & lender rollups."""
    qmap = quote_map or {}
    enriched: List[Dict[str, Any]] = []
    bucket_totals: Dict[str, float] = {k: 0.0 for k in BUCKET_META}
    bucket_counts: Dict[str, int] = {k: 0 for k in BUCKET_META}
    structure_totals: Dict[str, float] = {}
    structure_counts: Dict[str, int] = {}
    lender_stats: Dict[str, Dict[str, Any]] = {}

    total_vol = 0.0
    for raw in deals:
        d = dict(raw)
        d["borrower_slug"] = resolve_borrower_slug(str(d.get("borrower") or ""))
        size = float(d.get("size_b") or 0.0)
        spread = d.get("spread_bps")
        if sofr_pct is not None and spread is not None:
            d["est_all_in_yield_pct"] = round(float(sofr_pct) + float(spread) / 100.0, 2)
        else:
            d["est_all_in_yield_pct"] = None
        enriched.append(d)

        total_vol += size
        bk = str(d.get("bucket") or "arr_software")
        bucket_totals[bk] = bucket_totals.get(bk, 0.0) + size
        bucket_counts[bk] = bucket_counts.get(bk, 0) + 1

        st = str(d.get("structure") or "Other")
        structure_totals[st] = structure_totals.get(st, 0.0) + size
        structure_counts[st] = structure_counts.get(st, 0) + 1

        for lender in d.get("lead_lenders") or []:
            entry = lender_stats.setdefault(
                lender,
                {
                    "name": lender,
                    "deal_count": 0,
                    "participated_volume_b": 0.0,
                    "bucket_vol": {},
                },
            )
            entry["deal_count"] += 1
            entry["participated_volume_b"] += size
            entry["bucket_vol"][bk] = entry["bucket_vol"].get(bk, 0.0) + size

    total_vol_r = round(total_vol, 2)
    buckets_out: List[Dict[str, Any]] = []
    for bk, meta in BUCKET_META.items():
        vol = round(bucket_totals.get(bk, 0.0), 2)
        share = round((vol / total_vol) * 100.0, 1) if total_vol > 0 else 0.0
        buckets_out.append(
            {
                "id": bk,
                "label": meta["label"],
                "short_label": meta["short_label"],
                "volume_b": vol,
                "share_pct": share,
                "deal_count": bucket_counts.get(bk, 0),
                "typical_spread": meta["typical_spread"],
                "collateral_summary": meta["collateral_summary"],
                "key_risk": meta["key_risk"],
                "anchor_example": meta["anchor_example"],
            }
        )

    structures_out = [
        {
            "structure": st,
            "volume_b": round(vol, 2),
            "share_pct": round((vol / total_vol) * 100.0, 1) if total_vol > 0 else 0.0,
            "deal_count": structure_counts.get(st, 0),
        }
        for st, vol in sorted(structure_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    lender_matrix: List[Dict[str, Any]] = []
    for lender_name, st_info in lender_stats.items():
        bvol = st_info["bucket_vol"]
        top_bk = max(bvol, key=bvol.get) if bvol else "arr_software"
        meta = LENDER_INFO_MAP.get(lender_name, {})
        sym = meta.get("ticker")
        q = qmap.get(sym) if sym else None
        lender_matrix.append(
            {
                "name": lender_name,
                "ticker": sym,
                "ret_3m_pct": (q or {}).get("ret_3m_pct"),
                "deal_count": st_info["deal_count"],
                "participated_volume_b": round(st_info["participated_volume_b"], 2),
                "primary_bucket": BUCKET_META.get(top_bk, {}).get("short_label", top_bk),
                "role_note": meta.get("role_note") or "Syndicate / direct lending participant.",
            }
        )
    lender_matrix.sort(key=lambda r: r["participated_volume_b"], reverse=True)

    volume_summary = {
        "total_tracked_b": total_vol_r,
        "deal_count": len(enriched),
        "stress_deal_count": sum(1 for d in enriched if d.get("status") == "Watch / Stress"),
        "bifurcated_deal_count": sum(1 for d in enriched if d.get("status") == "Bifurcated"),
        "buckets": buckets_out,
        "structures": structures_out,
    }
    return enriched, volume_summary, lender_matrix


def score_and_classify_ai_credit(
    fred: Dict[str, Any],
    baskets: Dict[str, Any],
    edgar_filings: List[Dict[str, Any]],
    deals: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute transparent 0–100 pillar scores, regime label, and learner signal flags."""
    sofr = (fred.get("SOFR") or {}).get("latest_value")
    hy_oas = (fred.get("BAMLH0A0HYM2") or {}).get("latest_value")
    bbb_oas = (fred.get("BAMLC0A4CBBB") or {}).get("latest_value")
    sloos = (fred.get("DRTSCILM") or {}).get("latest_value")

    lenders = baskets.get("lenders") or {}
    bdcs = baskets.get("bdcs") or {}
    borrowers = baskets.get("borrowers") or {}

    # Pillar 1: Macro Credit Fuel (tighter spreads & easier bank standards = higher score)
    p1_components = [
        _scale(hy_oas, 6.5, 2.6, 55.0),
        _scale(bbb_oas, 2.2, 0.9, 55.0),
        _scale(sofr, 6.0, 2.5, 50.0),
        _scale(sloos, 35.0, -10.0, 55.0),
    ]
    p1_score = round(sum(p1_components) / len(p1_components), 1)

    # Pillar 2: Lender & BDC Health
    pnav = bdcs.get("median_price_to_nav")
    p2_components = [
        _scale(lenders.get("vs_spy_3m_pp"), -18.0, 12.0, 50.0),
        _scale(bdcs.get("vs_spy_3m_pp"), -15.0, 10.0, 50.0),
        _scale(pnav, 0.78, 1.04, 52.0),
    ]
    p2_score = round(sum(p2_components) / len(p2_components), 1)

    # Pillar 3: AI Borrower & Structure Health
    total_sec_filings = sum(int(x.get("total_filings") or 0) for x in edgar_filings)
    stress_share = (
        sum(1 for d in deals if d.get("status") == "Watch / Stress") / max(1, len(deals))
    ) * 100.0
    p3_components = [
        _scale(borrowers.get("ret_3m_median_pct"), -25.0, 25.0, 50.0),
        _scale(borrowers.get("drawdown_52w_median_pct"), -55.0, -10.0, 50.0),
        _scale(total_sec_filings, 0.0, 250.0, 50.0),
        _scale(stress_share, 30.0, 0.0, 60.0),
    ]
    p3_score = round(sum(p3_components) / len(p3_components), 1)

    composite = round((p1_score * 0.35) + (p2_score * 0.35) + (p3_score * 0.30), 1)
    if composite >= 62.0:
        regime = "Abundant Fuel"
        tone = "bullish"
        verdict = "Tight corporate credit spreads and resilient lenders are actively funding ARR software loans, GPU clusters, and hyperscale data-center JVs."
    elif composite >= 42.0:
        regime = "Selective / Bifurcated"
        tone = "neutral"
        verdict = "Capital remains open for contracted ARR software (Databricks) and hyperscaler-backed JVs, while unsecured neocloud debt faces sharper scrutiny."
    else:
        regime = "Credit Treadmill Stress"
        tone = "bearish"
        verdict = "Widening spreads or discounted BDC marks warn that refinancing rapid-depreciation GPU debt is getting meaningfully tighter."

    signals: List[Dict[str, str]] = []
    if hy_oas is not None:
        if hy_oas <= 3.75:
            signals.append({
                "id": "hy_oas_tight",
                "kind": "bullish",
                "title": "Public Credit Spreads Wide Open",
                "detail": f"US High Yield OAS at {hy_oas:.2f}% keeps refinancing windows open for private credit and infra ABS.",
                "metric_badge": f"HY OAS {hy_oas:.2f}%",
            })
        elif hy_oas >= 4.75:
            signals.append({
                "id": "hy_oas_wide",
                "kind": "bearish",
                "title": "High-Yield Spreads Widening",
                "detail": f"HY OAS at {hy_oas:.2f}% increases funding costs across sub-investment-grade AI borrowers.",
                "metric_badge": f"HY OAS {hy_oas:.2f}%",
            })

    if pnav is not None:
        if pnav < 0.90:
            signals.append({
                "id": "bdc_discount",
                "kind": "watch",
                "title": "BDCs Trading Below Book Value",
                "detail": f"Median public BDC Price-to-NAV sits at {pnav:.2f}x — markets are pricing in cautious marks on private loan books.",
                "metric_badge": f"P/NAV {pnav:.2f}x",
            })
        else:
            signals.append({
                "id": "bdc_healthy",
                "kind": "bullish",
                "title": "BDC Marks Holding Near Par",
                "detail": f"Median public BDC Price-to-NAV sits at {pnav:.2f}x with healthy income yields.",
                "metric_badge": f"P/NAV {pnav:.2f}x",
            })

    signals.append({
        "id": "gpu_treadmill_bifurcation",
        "kind": "watch",
        "title": "Secured SPV vs. Unsecured Parent Split",
        "detail": "Ring-fenced GPU loans tied to hyperscaler contracts hold par while parent-level unsecured neocloud debt reprices sharply higher.",
        "metric_badge": "3-yr chip vs 5-yr debt",
    })

    if sofr is not None:
        signals.append({
            "id": "databricks_arr_benchmark",
            "kind": "bullish",
            "title": "Databricks ARR Benchmark Pricing",
            "detail": f"At SOFR {sofr:.2f}%, first-lien ARR loans at +450 bps imply ~{sofr + 4.5:.2f}% all-in floating cost — cheaper than late-stage equity dilution.",
            "metric_badge": f"Est. {sofr + 4.5:.2f}%",
        })

    if total_sec_filings > 0:
        signals.append({
            "id": "sec_edgar_breadth",
            "kind": "bullish",
            "title": "Live SEC 10-Q/10-K Footprint Active",
            "detail": f"Detected {total_sec_filings} recent SEC filing mentions across tracked AI borrowers — click into any Schedule of Investments below to audit marks.",
            "metric_badge": f"{total_sec_filings} filings",
        })

    pillars = [
        {
            "id": "macro_fuel",
            "title": "Macro Credit Fuel",
            "subtitle": "Spreads, SOFR & Bank Standards",
            "score": p1_score,
            "weight_pct": 35,
            "metrics": [
                {"label": "SOFR Overnight", "value": f"{sofr:.2f}%" if sofr is not None else "—", "delta": (fred.get("SOFR") or {}).get("latest_date")},
                {"label": "US High Yield OAS", "value": f"{hy_oas:.2f}%" if hy_oas is not None else "—", "delta": f"{(fred.get('BAMLH0A0HYM2') or {}).get('delta_3m'):+.2f}pp 3M" if (fred.get("BAMLH0A0HYM2") or {}).get("delta_3m") is not None else None},
                {"label": "BBB Corporate OAS", "value": f"{bbb_oas:.2f}%" if bbb_oas is not None else "—", "delta": (fred.get("BAMLC0A4CBBB") or {}).get("latest_date")},
                {"label": "SLOOS Tightening", "value": f"{sloos:+.1f}%" if sloos is not None else "—", "delta": (fred.get("DRTSCILM") or {}).get("latest_date")},
            ],
        },
        {
            "id": "lender_health",
            "title": "Lender & BDC Health",
            "subtitle": "Alt Managers, BDC Returns & P/NAV",
            "score": p2_score,
            "weight_pct": 35,
            "metrics": [
                {"label": "Alt-Manager 3M Med", "value": f"{lenders.get('ret_3m_median_pct'):+.1f}%" if lenders.get("ret_3m_median_pct") is not None else "—", "delta": f"{lenders.get('vs_spy_3m_pp'):+.1f}pp vs SPY" if lenders.get("vs_spy_3m_pp") is not None else None},
                {"label": "BDC Basket 3M Med", "value": f"{bdcs.get('ret_3m_median_pct'):+.1f}%" if bdcs.get("ret_3m_median_pct") is not None else "—", "delta": f"{bdcs.get('vs_spy_3m_pp'):+.1f}pp vs SPY" if bdcs.get("vs_spy_3m_pp") is not None else None},
                {"label": "BDC Median P/NAV", "value": f"{pnav:.2f}x" if pnav is not None else "—", "delta": "≥0.95x healthy"},
                {"label": "BDC Median Yield", "value": f"{bdcs.get('median_div_yield_pct'):.1f}%" if bdcs.get("median_div_yield_pct") is not None else "—", "delta": "Trailing income"},
            ],
        },
        {
            "id": "borrower_stress",
            "title": "Borrower & Structure Health",
            "subtitle": "Neocloud Equity, Drawdowns & Filings",
            "score": p3_score,
            "weight_pct": 30,
            "metrics": [
                {"label": "AI Infra 3M Med", "value": f"{borrowers.get('ret_3m_median_pct'):+.1f}%" if borrowers.get("ret_3m_median_pct") is not None else "—", "delta": f"{borrowers.get('vs_spy_3m_pp'):+.1f}pp vs SPY" if borrowers.get("vs_spy_3m_pp") is not None else None},
                {"label": "52W Drawdown Med", "value": f"{borrowers.get('drawdown_52w_median_pct'):.1f}%" if borrowers.get("drawdown_52w_median_pct") is not None else "—", "delta": "7 public names"},
                {"label": "SEC 10-Q/10-K Hits", "value": str(total_sec_filings), "delta": "Since Jul 2025"},
                {"label": "Watch/Stress Deals", "value": f"{sum(1 for d in deals if d.get('status') == 'Watch / Stress')}/{len(deals)}", "delta": "Tracked ledger"},
            ],
        },
    ]

    return {
        "composite_score": composite,
        "regime": regime,
        "tone": tone,
        "verdict": verdict,
        "pillars": pillars,
        "signals": signals[:5],
    }


def _read_cached_row(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    try:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ? LIMIT 1",
            (AI_CREDIT_CACHE_KEY,),
        ).fetchone()
        if not row or not row[0]:
            return None
        return json.loads(row[0])
    except Exception:
        return None


def _write_cached_row(conn: sqlite3.Connection, payload: Dict[str, Any]) -> None:
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (AI_CREDIT_CACHE_KEY, json.dumps(payload)),
        )
        conn.commit()
    except Exception:
        pass


def get_cached_ai_credit(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """Zero-network fast read of the cached AI Private Credit snapshot."""
    return _read_cached_row(conn)


EDGAR_BORROWER_REGEX: Dict[str, str] = {
    "Databricks": r"\bDatabricks\b",
    "CoreWeave": r"\bCoreWeave\b",
    "Vantage Data Centers": r"\bVantage\s+Data\b",
    "Applied Digital": r"\bApplied\s+Digital\b",
    "xAI": r"\bxAI\b",
    "Anthropic": r"\bAnthropic\b",
}

DEAL_WIRE_QUERIES: List[Tuple[str, str]] = [
    ("private credit AI data center debt", "dc_infra_jv"),
    ("Databricks OR CoreWeave OR xAI debt facility OR credit", "gpu_neocloud"),
    ("Blue Owl OR Blackstone OR Apollo AI data center financing", "dc_infra_jv"),
]

_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_TD_CELL_RE = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.I | re.S)
_WS_RE = re.compile(r"\s+")
_NUM_CLEAN_RE = re.compile(r"^\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*$")
_SPREAD_ONE_CELL_RE = re.compile(r"\b(SOFR|SF|S|Euribor(?:\s*\([A-Z]\))?)\s*\+\s*(\d+\.\d{1,2})\s*%?", re.I)
_SPREAD_PREFIX_RE = re.compile(r"^(?:SOFR|SF|S|Euribor(?:\s*\([A-Z]\))?)\s*\+?$", re.I)
_PCT_VAL_RE = re.compile(r"(\d+\.\d{1,2})\s*%")
_FIXED_RATE_RE = re.compile(r"fixed(?:\s+interest)?(?:\s+rate)?\s+(\d+(?:\.\d{1,2})?)\s*%", re.I)
_DATE_FULL_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b")
_DATE_MY_RE = re.compile(r"\b(\d{1,2})/(20\d{2})\b")
_DATE_TEXT_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},\s+(20\d{2})\b",
    re.I,
)
_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_AMOUNT_BADGE_RE = re.compile(r"\$\s*(\d+(?:\.\d+)?)\s*(trillion|billion|million|[TBM])\b", re.I)
_SKIP_ROW_SUBSTRS = (
    "equity investment",
    "common stock",
    "preferred equity",
    "preferred stock",
    "warrant",
    "membership interest",
)


def _extract_maturity(joined_text: str) -> Optional[str]:
    candidates: List[Tuple[int, int, str]] = []
    for m in _DATE_FULL_RE.finditer(joined_text):
        mo, _day, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 2024 <= yr <= 2045:
            candidates.append((yr, mo, f"{m.group(1)}/{m.group(2)}/{m.group(3)}"))
    for m in _DATE_TEXT_RE.finditer(joined_text):
        mo = _MONTH_MAP.get(m.group(1)[:3].lower(), 0)
        yr = int(m.group(2))
        if 1 <= mo <= 12 and 2024 <= yr <= 2045:
            candidates.append((yr, mo, f"{m.group(1)[:3].title()} {yr}"))
    if not candidates:
        for m in _DATE_MY_RE.finditer(joined_text):
            mo, yr = int(m.group(1)), int(m.group(2))
            if 1 <= mo <= 12 and 2024 <= yr <= 2045:
                candidates.append((yr, mo, f"{m.group(1)}/{m.group(2)}"))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[-1][2]


def _extract_instrument(joined_lower: str) -> str:
    for needle, label in (
        ("first lien term loan", "1L Term Loan"),
        ("second lien term loan", "2L Term Loan"),
        ("delayed draw term loan", "DDTL"),
        ("senior subordinated loan", "Sr. Sub. Loan"),
        ("equipment financing", "Equip. Finance"),
        ("private asset-backed", "Private ABS"),
        ("revolving credit", "Revolver"),
        ("term loan", "Term Loan"),
    ):
        if needle in joined_lower:
            return label
    return "Senior Debt"


def _extract_spread_and_rate(cells: List[str], joined_text: str) -> Tuple[Optional[str], Optional[float]]:
    spread_label: Optional[str] = None
    spread_num: Optional[float] = None

    m_fixed = _FIXED_RATE_RE.search(joined_text)
    if m_fixed:
        val = _safe_float(m_fixed.group(1))
        if val is not None and 0.5 <= val <= 30.0:
            spread_label = f"Fixed {val:.1f}%"
            return spread_label, round(val, 2)

    # Single-cell spread like "S + 6.00 %"
    for c in cells:
        m = _SPREAD_ONE_CELL_RE.search(c)
        if m:
            base = m.group(1).upper()
            base_norm = "Euribor" if base.startswith("EURIBOR") else "SOFR"
            val = _safe_float(m.group(2))
            if val is not None and 0.5 <= val <= 20.0:
                spread_num = val
                spread_label = f"{base_norm} + {val:.2f}%"
                break

    # Adjacent-cell spread like ["SOFR", "4.50 %"] or ["SF +", "4.50 %"]
    if spread_label is None:
        for i in range(len(cells) - 1):
            if _SPREAD_PREFIX_RE.match(cells[i].strip()):
                m_next = _PCT_VAL_RE.search(cells[i + 1])
                if m_next:
                    val = _safe_float(m_next.group(1))
                    if val is not None and 0.5 <= val <= 20.0:
                        base = cells[i].strip().upper()
                        base_norm = "Euribor" if base.startswith("EURIBOR") else "SOFR"
                        spread_num = val
                        spread_label = f"{base_norm} + {val:.2f}%"
                        break

    # All-in rate distinct from spread_num
    rate_pct: Optional[float] = None
    for m in _PCT_VAL_RE.finditer(joined_text):
        val = _safe_float(m.group(1))
        if val is None or val < 3.0 or val > 25.0:
            continue
        if spread_num is not None and abs(val - spread_num) < 0.01:
            continue
        rate_pct = round(val, 2)
        break
    # Also allow bare decimal rate cells like "8.19" (seen in HPS) when spread is present
    if rate_pct is None and spread_label is not None:
        for c in cells:
            if re.match(r"^\d{1,2}\.\d{2}$", c.strip()):
                val = _safe_float(c.strip())
                if val is not None and 3.0 <= val <= 25.0 and (spread_num is None or abs(val - spread_num) >= 0.01):
                    rate_pct = round(val, 2)
                    break

    return spread_label, rate_pct


def extract_soi_marks_from_html(
    html_text: str,
    borrower: str,
    borrower_regex: str,
    fund_name: str,
    form: str,
    file_date: str,
    filing_url: str,
    bucket: str,
) -> List[Dict[str, Any]]:
    """Extract funded Schedule of Investments (Par, Cost, Fair Value, Mark-to-Par) rows safely via slicing."""
    if not html_text or not borrower_regex:
        return []

    seen_spans: set[Tuple[int, int]] = set()
    candidates: List[Dict[str, Any]] = []
    text_len = len(html_text)

    for m in re.finditer(borrower_regex, html_text, re.I):
        pos = m.start()
        win_start = max(0, pos - 3000)
        tr_start = html_text.rfind("<tr", win_start, pos)
        if tr_start == -1:
            tr_start = html_text.rfind("<TR", win_start, pos)
        if tr_start == -1:
            continue
        win_end = min(text_len, pos + 6000)
        tr_end = html_text.find("</tr>", pos, win_end)
        if tr_end == -1:
            tr_end = html_text.find("</TR>", pos, win_end)
        if tr_end == -1:
            continue
        span = (tr_start, tr_end + 5)
        if span in seen_spans:
            continue
        seen_spans.add(span)

        tr_html = html_text[span[0]:span[1]]
        raw_cells = _TD_CELL_RE.findall(tr_html)
        cells: List[str] = []
        for rc in raw_cells:
            clean = _WS_RE.sub(" ", html_lib.unescape(_TAG_STRIP_RE.sub(" ", rc))).strip()
            if clean and clean not in ("$", "%", "—", "–", "-", "(", ")", "N/A"):
                cells.append(clean)
        if len(cells) < 4:
            continue

        joined = " ".join(cells)
        joined_lower = joined.lower()
        first_lower = cells[0].lower()
        if first_lower.startswith("total ") or first_lower.startswith("subtotal"):
            continue
        if any(bad in joined_lower for bad in _SKIP_ROW_SUBSTRS):
            continue

        # Collect candidate dollar cells (>= 100.0, not %, not /, not parenthesized negatives, not years)
        dollars: List[float] = []
        for c in cells:
            cs = c.strip()
            if "%" in cs or "/" in cs or cs.startswith("(") or cs.endswith(")"):
                continue
            nm = _NUM_CLEAN_RE.match(cs)
            if not nm:
                continue
            val = _safe_float(nm.group(1).replace(",", ""))
            if val is None or val < 100.0:
                continue
            if 2024.0 <= val <= 2040.0 and val == int(val) and "," not in cs:
                continue
            dollars.append(val)

        # Find first valid consecutive (par, cost, fair_value) triple
        triple: Optional[Tuple[float, float, float]] = None
        for i in range(len(dollars) - 2):
            a, b, c = dollars[i], dollars[i + 1], dollars[i + 2]
            if a > 0 and b > 0 and 0.50 <= (c / a) <= 1.25 and 0.50 <= (c / b) <= 1.25:
                triple = (a, b, c)
                break
        if triple is None:
            continue

        par_k, cost_k, fv_k = triple
        mark_par = round((fv_k / par_k) * 100.0, 1)
        mark_cost = round((fv_k / cost_k) * 100.0, 1)
        mark_status = "Healthy" if mark_par >= 97.5 else "Watch" if mark_par >= 92.0 else "Distressed"
        spread_label, rate_pct = _extract_spread_and_rate(cells, joined)
        maturity = _extract_maturity(joined)
        instrument = _extract_instrument(joined_lower)
        pik = bool(re.search(r"\bPIK\b", joined, re.I))

        candidates.append(
            {
                "borrower": borrower,
                "borrower_slug": resolve_borrower_slug(borrower),
                "bucket": bucket,
                "fund_name": fund_name,
                "form": form,
                "file_date": file_date,
                "filing_url": filing_url,
                "instrument": instrument,
                "spread_label": spread_label,
                "interest_rate_pct": rate_pct,
                "maturity": maturity,
                "par_k": round(par_k, 1),
                "cost_k": round(cost_k, 1),
                "fair_value_k": round(fv_k, 1),
                "mark_to_par_cents": mark_par,
                "mark_vs_cost_cents": mark_cost,
                "mark_status": mark_status,
                "pik": pik,
            }
        )

    # Deduplicate and keep up to 2 largest funded positions per (fund_name, borrower)
    dedup: Dict[Tuple[str, str, str, int], Dict[str, Any]] = {}
    for row in candidates:
        key = (row["fund_name"], row["borrower"], str(row.get("maturity") or ""), int(round(row["par_k"])))
        if key not in dedup or row["fair_value_k"] > dedup[key]["fair_value_k"]:
            dedup[key] = row
    ranked = sorted(dedup.values(), key=lambda x: x["fair_value_k"], reverse=True)
    return ranked[:2]


def _fetch_bdc_soi_marks(edgar_filings: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Fetch up to 8 unique recent 10-Q/10-K filings and parse exact Mark-to-Par rows."""
    url_tasks: Dict[str, List[Dict[str, str]]] = {}
    for b in edgar_filings or []:
        borrower = str(b.get("borrower") or "")
        bucket = str(b.get("bucket") or "arr_software")
        if borrower not in EDGAR_BORROWER_REGEX:
            continue
        for f in (b.get("recent_filings") or [])[:2]:
            url = str(f.get("url") or "")
            if not url.lower().endswith((".htm", ".html")):
                continue
            if url not in url_tasks and len(url_tasks) >= 8:
                continue
            url_tasks.setdefault(url, []).append(
                {
                    "borrower": borrower,
                    "bucket": bucket,
                    "fund_name": str(f.get("fund_name") or "BDC Filing"),
                    "form": str(f.get("form") or "10-Q"),
                    "file_date": str(f.get("file_date") or ""),
                }
            )

    marks: List[Dict[str, Any]] = []
    ua_headers = {"User-Agent": SEC_HEADERS["User-Agent"]}
    for idx, (url, tasks) in enumerate(url_tasks.items()):
        if idx > 0:
            time.sleep(0.2)
        raw_html = ""
        try:
            resp = requests.get(url, headers=ua_headers, timeout=25)
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                continue
            if len(resp.content) > 40_000_000:
                continue
            raw_html = resp.text
            for t in tasks:
                rows = extract_soi_marks_from_html(
                    html_text=raw_html,
                    borrower=t["borrower"],
                    borrower_regex=EDGAR_BORROWER_REGEX[t["borrower"]],
                    fund_name=t["fund_name"],
                    form=t["form"],
                    file_date=t["file_date"],
                    filing_url=url,
                    bucket=t["bucket"],
                )
                marks.extend(rows)
        except Exception:
            continue
        finally:
            raw_html = ""

    marks.sort(key=lambda x: (x["borrower"], -x["fair_value_k"]))
    med_mark = _median_valid([m.get("mark_to_par_cents") for m in marks])
    summary = {
        "count": len(marks),
        "median_mark_to_par_cents": med_mark,
        "pik_count": sum(1 for m in marks if m.get("pik")),
        "below_97_count": sum(1 for m in marks if (m.get("mark_to_par_cents") or 100.0) < 97.5),
        "total_fair_value_m": round(sum(float(m.get("fair_value_k") or 0.0) for m in marks) / 1000.0, 2),
    }
    return marks, summary


def _extract_amount_badge(text: str) -> Optional[str]:
    m = _AMOUNT_BADGE_RE.search(text or "")
    if not m:
        return None
    num = m.group(1)
    unit_raw = m.group(2).lower()
    suffix = "T" if unit_raw.startswith("t") else "B" if unit_raw.startswith("b") else "M"
    return f"${num}{suffix}"


def _classify_wire_bucket(title_lower: str, default_bucket: str) -> str:
    if any(k in title_lower for k in ("databricks", "anthropic", "openai", "scale ai", "saas", "arr")):
        return "arr_software"
    if any(k in title_lower for k in ("coreweave", "gpu", "xai", "neocloud", "applied digital", "crusoe", "lambda")):
        return "gpu_neocloud"
    if any(k in title_lower for k in ("data center", "data centre", "cmbs", "campus", "blue owl", "vantage", "power", "hyperion")):
        return "dc_infra_jv"
    return default_bucket


def _classify_wire_tag(title_lower: str) -> str:
    if any(k in title_lower for k in ("crisis", "selloff", "risk", "stress", "default", "woes", "bubble", "downgrade", "bust")):
        return "Stress / Risk"
    if any(k in title_lower for k in ("cmbs", "abs", "securitiz", "bond")):
        return "CMBS / ABS"
    if any(k in title_lower for k in ("loan", "facility", "credit", "debt", "seeks", "secures", "sells", "financing", "raises", "billion", "million")):
        return "Deal / Facility"
    return "Market Pulse"


def parse_deal_wire_rss(xml_text: str, default_bucket: str = "dc_infra_jv") -> List[Dict[str, Any]]:
    """Parse Google News RSS XML into compact AI private-credit wire items."""
    if not xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    out: List[Dict[str, Any]] = []
    for item in root.findall(".//item"):
        raw_title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_raw = (item.findtext("pubDate") or "").strip()
        if not raw_title or not link:
            continue

        source = ""
        title = raw_title
        if " - " in raw_title:
            head, tail = raw_title.rsplit(" - ", 1)
            if tail and len(tail) <= 45:
                title = head.strip()
                source = tail.strip()
        if not source:
            src_el = item.find("source")
            if src_el is not None and src_el.text:
                source = src_el.text.strip()

        pub_date = ""
        if pub_raw:
            try:
                pub_date = parsedate_to_datetime(pub_raw).strftime("%Y-%m-%d")
            except Exception:
                pub_date = pub_raw[:10]

        t_lower = title.lower()
        item_id = hashlib.sha1(f"{title}|{link}".encode("utf-8")).hexdigest()[:12]
        out.append(
            {
                "id": item_id,
                "title": title,
                "source": source or "Market Wire",
                "published_date": pub_date,
                "url": link,
                "amount_badge": _extract_amount_badge(title),
                "bucket": _classify_wire_bucket(t_lower, default_bucket),
                "tag": _classify_wire_tag(t_lower),
            }
        )
    return out


def _fetch_ai_credit_deal_wire() -> List[Dict[str, Any]]:
    hdr = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "*/*",
    }
    raw_items: List[Dict[str, Any]] = []
    for query, default_bucket in DEAL_WIRE_QUERIES:
        try:
            url = f"https://news.google.com/rss/search?q={quote_plus(query)}+when:45d&hl=en-US&gl=US&ceid=US:en"
            r = requests.get(url, headers=hdr, timeout=12)
            r.encoding = "utf-8"
            if r.status_code == 200:
                raw_items.extend(parse_deal_wire_rss(r.text, default_bucket=default_bucket))
        except Exception:
            continue

    seen_titles: set[str] = set()
    deduped: List[Dict[str, Any]] = []
    raw_items.sort(key=lambda x: str(x.get("published_date") or ""), reverse=True)
    for it in raw_items:
        norm = re.sub(r"[^a-z0-9]+", "", it["title"].lower())[:52]
        if not norm or norm in seen_titles:
            continue
        seen_titles.add(norm)
        deduped.append(it)
        if len(deduped) >= 15:
            break
    return deduped


def get_ai_credit(conn: sqlite3.Connection, force_refresh: bool = False) -> Dict[str, Any]:
    """Return cached or freshly computed AI Private Credit Monitor snapshot, overlaid with custom SQLite rows."""
    cached = _read_cached_row(conn)
    if cached and not force_refresh:
        try:
            gen_dt = datetime.fromisoformat(str(cached.get("generated_at") or "").replace("Z", "+00:00"))
            if (datetime.now(timezone.utc) - gen_dt).total_seconds() < AI_CREDIT_TTL_SECONDS:
                return _overlay_custom_state(conn, cached)
        except Exception:
            pass

    with _REFRESH_LOCK:
        if not force_refresh:
            cached2 = _read_cached_row(conn)
            if cached2:
                try:
                    gen_dt = datetime.fromisoformat(str(cached2.get("generated_at") or "").replace("Z", "+00:00"))
                    if (datetime.now(timezone.utc) - gen_dt).total_seconds() < AI_CREDIT_TTL_SECONDS:
                        return _overlay_custom_state(conn, cached2)
                except Exception:
                    pass

        fred: Dict[str, Any] = {}
        baskets_raw: Dict[str, Any] = {"benchmarks": {}, "lenders": {"tickers": []}, "bdcs": {"tickers": []}, "borrowers": {"tickers": []}, "quote_map": {}}
        edgar_filings: List[Dict[str, Any]] = []
        deal_wire: List[Dict[str, Any]] = []

        with ThreadPoolExecutor(max_workers=4) as pool:
            f_fred = pool.submit(_fetch_fred_credit_series)
            f_baskets = pool.submit(_fetch_market_baskets)
            f_edgar = pool.submit(_fetch_edgar_ai_credit_filings)
            f_wire = pool.submit(_fetch_ai_credit_deal_wire)
            for name, fut in (
                ("fred", f_fred),
                ("baskets", f_baskets),
                ("edgar", f_edgar),
                ("wire", f_wire),
            ):
                try:
                    res = fut.result(timeout=45)
                    if name == "fred":
                        fred = res
                    elif name == "baskets":
                        baskets_raw = res
                    elif name == "edgar":
                        edgar_filings = res
                    elif name == "wire":
                        deal_wire = res
                except Exception:
                    pass

        bdc_marks: List[Dict[str, Any]] = []
        bdc_marks_summary: Dict[str, Any] = {
            "count": 0,
            "median_mark_to_par_cents": None,
            "pik_count": 0,
            "below_97_count": 0,
            "total_fair_value_m": 0.0,
        }
        try:
            bdc_marks, bdc_marks_summary = _fetch_bdc_soi_marks(edgar_filings)
        except Exception:
            pass

        sofr_pct = (fred.get("SOFR") or {}).get("latest_value")
        quote_map = baskets_raw.pop("quote_map", {})
        deals, volume_summary, lender_matrix = enrich_deals_and_rollups(
            AI_CREDIT_DEALS,
            sofr_pct=sofr_pct,
            quote_map=quote_map,
        )
        scored = score_and_classify_ai_credit(
            fred=fred,
            baskets=baskets_raw,
            edgar_filings=edgar_filings,
            deals=deals,
        )

        snapshot: Dict[str, Any] = {
            "generated_at": _utc_now_iso(),
            **scored,
            "volume_summary": volume_summary,
            "fred": fred,
            "baskets": baskets_raw,
            "lender_matrix": lender_matrix,
            "deals": deals,
            "deal_wire": deal_wire,
            "edgar_filings": edgar_filings,
            "bdc_marks": bdc_marks,
            "bdc_marks_summary": bdc_marks_summary,
            "borrower_directory": build_borrower_directory(deals),
            "glossary": CREDIT_GLOSSARY,
        }
        _write_cached_row(conn, snapshot)
        return _overlay_custom_state(conn, snapshot)


AI_BORROWER_PROFILES: Dict[str, Dict[str, Any]] = {
    "databricks": {
        "slug": "databricks",
        "name": "Databricks",
        "ticker": None,
        "cik": None,
        "bucket": "arr_software",
        "status_badge": "Private",
        "hq": "San Francisco, CA",
        "founded": "2013",
        "ceo": "Ali Ghodsi",
        "summary": "Unified data lakehouse and enterprise AI platform enabling companies to store, govern, and run analytics and autonomous agents on proprietary data.",
        "latest_valuation_b": 236.0,
        "valuation_note": "$236B post-money (Dec 2026 strategic round; up from $190B Aug 2026 & $134B late 2025)",
        "arr_or_rev_b": 8.0,
        "arr_label": "$8.0B+ Run-Rate (>70% YoY)",
        "gross_margin_note": "~75–80% software GM (modest compression from heavy AI compute workloads)",
        "fcf_status": "Positive FCF",
        "ndr_note": ">140% Net Dollar Retention",
        "valuation_history": [
            {"date": "2021", "label": "Series H", "valuation_b": 38.0, "arr_b": 0.6},
            {"date": "Sep 2023", "label": "Series I", "valuation_b": 43.0, "arr_b": 1.5},
            {"date": "Jan 2025", "label": "Series J ($10B)", "valuation_b": 62.0, "arr_b": 3.0},
            {"date": "Late 2025", "label": "Series L", "valuation_b": 134.0, "arr_b": 5.4},
            {"date": "Aug 2026", "label": "Growth ($5B)", "valuation_b": 190.0, "arr_b": 7.0},
            {"date": "Dec 2026", "label": "Strategic ($4B)", "valuation_b": 236.0, "arr_b": 8.0},
        ],
        "ownership_note": "Privately held by co-founders (Apache Spark team), employees, and mega-cap institutional/strategic investors. No controlling single corporate owner.",
        "lead_investors": ["TPG", "Clearlake Capital", "Thrive Capital", "Andreessen Horowitz", "Insight Partners", "Coatue", "T. Rowe Price", "MGX", "GIC"],
        "strategic_backers": ["Microsoft", "Google", "Nvidia", "BlackRock", "Fidelity", "J.P. Morgan AM"],
        "why_credit_cares": "Rare scaled AI software borrower generating positive free cash flow with >140% NDR and $8B+ ARR — allowing lenders to underwrite $7B+ at SOFR + 400–450 bps with minimal chip-obsolescence risk.",
        "form_d_query": "Databricks",
        "edgar_match": "Databricks",
    },
    "coreweave": {
        "slug": "coreweave",
        "name": "CoreWeave",
        "ticker": "CRWV",
        "cik": "0001769628",
        "bucket": "gpu_neocloud",
        "status_badge": "Public · CRWV",
        "hq": "Livingston, NJ",
        "founded": "2017",
        "ceo": "Michael Intrator",
        "summary": "Specialized AI hyperscaler ('neocloud') renting large-scale Nvidia GPU clusters under multi-year contracts to Microsoft, Meta, and frontier labs.",
        "latest_valuation_b": None,
        "valuation_note": "Publicly traded (CRWV) — check live market cap & quarterly SEC XBRL income statement below",
        "arr_or_rev_b": 14.6,
        "arr_label": "~$14.6B Run-Rate (Q3 2026 $3.66B)",
        "gross_margin_note": "Heavy GPU depreciation weighs on GAAP operating & net income despite positive EBITDA",
        "fcf_status": "Heavy CapEx Burn",
        "ndr_note": "Multi-year contracted backlog",
        "valuation_history": [
            {"date": "Apr 2023", "label": "Series B", "valuation_b": 2.0, "arr_b": 0.2},
            {"date": "Dec 2023", "label": "Secondary", "valuation_b": 7.0, "arr_b": 0.5},
            {"date": "May 2024", "label": "Series C", "valuation_b": 19.0, "arr_b": 1.8},
            {"date": "Mar 2025", "label": "IPO Era", "valuation_b": 23.0, "arr_b": 3.5},
            {"date": "Q3 2026", "label": "10-Q Rev Pace", "valuation_b": 28.0, "arr_b": 14.6},
        ],
        "ownership_note": "Publicly listed equity with major historical blocks held by founders, Nvidia, Magnetar, Coatue, and Jane Street (late-2026 equity support).",
        "lead_investors": ["Magnetar", "Coatue", "Jane Street", "Fidelity", "Blackstone (Credit)"],
        "strategic_backers": ["Nvidia", "Meta (Customer)", "Microsoft (Customer)"],
        "why_credit_cares": "Bellwether of the 'GPU Treadmill': ring-fenced SPV loans backed by Meta/Microsoft contracts trade near par (~101¢ in Oaktree 10-Q) while unsecured parent debt absorbs volatility.",
        "form_d_query": None,
        "edgar_match": "CoreWeave",
    },
    "openai": {
        "slug": "openai",
        "name": "OpenAI",
        "ticker": None,
        "cik": None,
        "bucket": "arr_software",
        "status_badge": "Private PBC",
        "hq": "San Francisco, CA",
        "founded": "2015",
        "ceo": "Sam Altman",
        "summary": "Frontier AI laboratory behind ChatGPT, GPT models, and enterprise APIs transitioning into a Public Benefit Corporation anchored by the OpenAI Foundation.",
        "latest_valuation_b": 1250.0,
        "valuation_note": "~$1.25T late-2026 private valuation (up from $852B early 2026 & $500B late 2025)",
        "arr_or_rev_b": 42.0,
        "arr_label": "$35B–$50B ARR Pace (est.)",
        "gross_margin_note": "Massive training & inference compute spend keeps consolidated cash flow deeply negative",
        "fcf_status": "Heavy Burn",
        "ndr_note": "Consumer + API hypergrowth",
        "valuation_history": [
            {"date": "Oct 2024", "label": "Thrive Round", "valuation_b": 157.0, "arr_b": 3.7},
            {"date": "Late 2025", "label": "Secondary / Mega", "valuation_b": 500.0, "arr_b": 16.0},
            {"date": "Early 2026", "label": "Series G", "valuation_b": 852.0, "arr_b": 28.0},
            {"date": "Late 2026", "label": "Private Close", "valuation_b": 1250.0, "arr_b": 42.0},
        ],
        "ownership_note": "Restructured Public Benefit Corporation (PBC). Nonprofit OpenAI Foundation retains board governance while Microsoft, SoftBank, Nvidia, and Amazon hold major economic stakes.",
        "lead_investors": ["SoftBank", "MGX", "Thrive Capital", "T. Rowe Price", "Coatue"],
        "strategic_backers": ["Microsoft (~27% pre-2026)", "Nvidia", "Amazon"],
        "why_credit_cares": "Wall Street banks priced OpenAI's $4B revolver at a razor-thin SOFR + 100 bps purely for advisory/IPO access and massive equity cushion — not cash-flow coverage.",
        "form_d_query": None,
        "edgar_match": None,
    },
    "anthropic": {
        "slug": "anthropic",
        "name": "Anthropic",
        "ticker": "ANT",
        "cik": None,
        "bucket": "arr_software",
        "status_badge": "Public / PBC · ANT",
        "hq": "San Francisco, CA",
        "founded": "2021",
        "ceo": "Dario Amodei",
        "summary": "AI safety and frontier model company behind Claude and Claude Code; surged on enterprise coding adoption before its late-2026 Nasdaq debut.",
        "latest_valuation_b": 965.0,
        "valuation_note": "$965B pre-IPO Series H (May 2026); listed publicly late 2026 (ANT) amid high volatility",
        "arr_or_rev_b": 47.0,
        "arr_label": "$47B–$65B ARR Run-Rate (2026)",
        "gross_margin_note": "High enterprise API usage balanced against frontier training commitments across AWS & GCP",
        "fcf_status": "Reinvesting",
        "ndr_note": "Explosive Claude Code growth",
        "valuation_history": [
            {"date": "Mar 2025", "label": "Series E", "valuation_b": 61.5, "arr_b": 1.4},
            {"date": "FY 2025", "label": "Series F/G", "valuation_b": 183.0, "arr_b": 4.6},
            {"date": "May 2026", "label": "Series H", "valuation_b": 965.0, "arr_b": 47.0},
        ],
        "ownership_note": "Public Benefit Corporation with a Long-Term Benefit Trust; anchored historically by Amazon, Alphabet (Google), Sequoia, Spark, and Menlo Ventures.",
        "lead_investors": ["Sequoia Capital", "Spark Capital", "Menlo Ventures", "Altimeter", "Dragoneer"],
        "strategic_backers": ["Amazon", "Alphabet (Google)"],
        "why_credit_cares": "Uses its $2.5B 5-year bank revolver strictly as flexible working-capital liquidity rather than GPU-collateralized leverage.",
        "form_d_query": "Anthropic",
        "edgar_match": "Anthropic",
    },
    "xai": {
        "slug": "xai",
        "name": "xAI (SpaceX Subsidiary)",
        "ticker": "SPCX",
        "cik": None,
        "bucket": "gpu_neocloud",
        "status_badge": "SpaceX · Acquired",
        "hq": "Palo Alto, CA / Memphis, TN",
        "founded": "2023",
        "ceo": "Elon Musk",
        "summary": "Frontier AI lab and Memphis Colossus supercomputer operator; merged into SpaceX via an all-stock acquisition in February 2026 (Super Intelligence segment).",
        "latest_valuation_b": 250.0,
        "valuation_note": "$250B acquisition value inside SpaceX merger (Feb 2026; up from $230B Jan 2026 Series E)",
        "arr_or_rev_b": 3.2,
        "arr_label": "~$3.2B Combined FY25 Rev (incl. X)",
        "gross_margin_note": "Heavy GPU cluster CapEx offset inside SpaceX consolidated reporting post-merger",
        "fcf_status": "Negative (Buildout)",
        "ndr_note": "Grok + X + Compute rentals",
        "valuation_history": [
            {"date": "May 2024", "label": "Series B", "valuation_b": 24.0, "arr_b": 0.1},
            {"date": "Dec 2024", "label": "Series C", "valuation_b": 50.0, "arr_b": 0.5},
            {"date": "Jan 2026", "label": "Series E ($20B)", "valuation_b": 230.0, "arr_b": 3.2},
            {"date": "Feb 2026", "label": "SpaceX Merger", "valuation_b": 250.0, "arr_b": 3.2},
        ],
        "ownership_note": "Absorbed by SpaceX (Feb 2026 all-stock transaction). Original backers converted into SpaceX equity.",
        "lead_investors": ["Valor Equity Partners", "Andreessen Horowitz", "Sequoia Capital", "Fidelity", "BlackRock"],
        "strategic_backers": ["SpaceX / Elon Musk", "Cisco"],
        "why_credit_cares": "Diameter Credit Co's Q3 2026 10-Q shows ~$49.8M par term loan exposure at SOFR + 725 bps (11.12% coupon) — higher spread reflects single-tenant cluster risk.",
        "form_d_query": "xAI",
        "edgar_match": "xAI",
    },
    "crusoe": {
        "slug": "crusoe",
        "name": "Crusoe Energy",
        "ticker": None,
        "cik": None,
        "bucket": "gpu_neocloud",
        "status_badge": "Private · Pre-IPO",
        "hq": "Denver, CO",
        "founded": "2018",
        "ceo": "Chase Lochmiller",
        "summary": "Vertically integrated AI cloud and energy-first data center developer co-building flagship campuses like the Abilene, TX Stargate site.",
        "latest_valuation_b": 30.9,
        "valuation_note": "$30.9B post-money (Sep 2026 $3.9B Series F; up from $10B Oct 2025)",
        "arr_or_rev_b": 2.0,
        "arr_label": "~$2.0B Est. 2026 Rev ($140B+ TCV)",
        "gross_margin_note": "Capital-intensive powered-shell builds paired with long-duration tenant leases",
        "fcf_status": "Negative (Buildout)",
        "ndr_note": "$140B+ Total Contracted Value",
        "valuation_history": [
            {"date": "2024", "label": "Series D", "valuation_b": 2.8, "arr_b": 0.2},
            {"date": "Oct 2025", "label": "Series E", "valuation_b": 10.0, "arr_b": 0.5},
            {"date": "Sep 2026", "label": "Series F ($3.9B)", "valuation_b": 30.9, "arr_b": 2.0},
        ],
        "ownership_note": "Privately held by founders, sovereign wealth funds, and growth VCs; reportedly held early IPO discussions with JPMorgan, Morgan Stanley, and Goldman Sachs.",
        "lead_investors": ["Atreides Management", "Valor Equity Partners", "Mubadala Capital", "Founders Fund", "GIC", "QIA", "TPG"],
        "strategic_backers": ["Nvidia", "Blue Owl"],
        "why_credit_cares": "Hybrid profile blending real-estate project finance (Abilene JV) with AI cloud leases — lower spread than pure chip-only loans when anchored by powered real estate.",
        "form_d_query": "Crusoe Energy",
        "edgar_match": None,
    },
    "lambda": {
        "slug": "lambda",
        "name": "Lambda Labs",
        "ticker": None,
        "cik": None,
        "bucket": "gpu_neocloud",
        "status_badge": "Private · 2027 IPO Target",
        "hq": "San Jose, CA",
        "founded": "2012",
        "ceo": "Stephen Balaban",
        "summary": "Developer-focused GPU cloud provider renting Nvidia H100/B200 clusters and operating AI compute factories.",
        "latest_valuation_b": 13.2,
        "valuation_note": "$12B–$14.5B late-2026 pre-IPO talks (up from $5.9B late 2025 & $2.5B early 2025)",
        "arr_or_rev_b": 1.5,
        "arr_label": "~$1.5B Est. 2026 Rev ($760M FY25)",
        "gross_margin_note": "GPU depreciation & rental-rate compression as Blackwell scales remain key margins watch",
        "fcf_status": "Negative (CapEx)",
        "ndr_note": "Strong lab & dev demand",
        "valuation_history": [
            {"date": "Early 2025", "label": "Series D", "valuation_b": 2.5, "arr_b": 0.4},
            {"date": "Late 2025", "label": "Series E", "valuation_b": 5.9, "arr_b": 0.76},
            {"date": "Late 2026", "label": "Pre-IPO Talks", "valuation_b": 13.2, "arr_b": 1.5},
        ],
        "ownership_note": "Privately held by co-founders Stephen & Michael Balaban, employees, and institutional funds ahead of targeted 2027 IPO.",
        "lead_investors": ["TWG Global", "USIT", "Coatue", "B Capital"],
        "strategic_backers": ["Nvidia", "Blackstone"],
        "why_credit_cares": "Textbook GPU SPV borrower: isolates H100 collateral away from the parent so Macquarie and lenders control hardware recovery rights.",
        "form_d_query": "Lambda",
        "edgar_match": None,
    },
    "scale-ai": {
        "slug": "scale-ai",
        "name": "Scale AI",
        "ticker": None,
        "cik": None,
        "bucket": "arr_software",
        "status_badge": "Private · Meta 49%",
        "hq": "San Francisco, CA",
        "founded": "2016",
        "ceo": "Alexandr Wang",
        "summary": "Data-labeling, RLHF, and frontier-model evaluation platform supplying training datasets and defense AI workflows.",
        "latest_valuation_b": 29.0,
        "valuation_note": "$29B following June 2025 Meta strategic stake (up from $13.8B in 2024)",
        "arr_or_rev_b": 1.75,
        "arr_label": "~$1.5B–$2.0B ARR Pace (2025)",
        "gross_margin_note": "Services-heavy labeling margins lower than pure software SaaS",
        "fcf_status": "Mixed / Transition",
        "ndr_note": "Post-Meta client shifts",
        "valuation_history": [
            {"date": "2021", "label": "Series E", "valuation_b": 7.3, "arr_b": 0.1},
            {"date": "May 2024", "label": "Series F", "valuation_b": 13.8, "arr_b": 0.87},
            {"date": "Jun 2025", "label": "Meta Deal (49%)", "valuation_b": 29.0, "arr_b": 1.75},
        ],
        "ownership_note": "Meta Platforms holds a ~49% non-voting stake; remainder held by founders, employees, and venture backers.",
        "lead_investors": ["Accel", "Index Ventures", "Founders Fund", "Tiger Global", "Dragoneer"],
        "strategic_backers": ["Meta Platforms (~49% non-voting)"],
        "why_credit_cares": "Customer-concentration case study: following Meta's 49% investment, rival frontier labs reassessed outsourcing — reminding lenders to check contract stickiness.",
        "form_d_query": None,
        "edgar_match": None,
    },
    "vantage": {
        "slug": "vantage",
        "name": "Vantage Data Centers",
        "ticker": None,
        "cik": None,
        "bucket": "dc_infra_jv",
        "status_badge": "Private · PE-Owned",
        "hq": "Denver, CO",
        "founded": "2010",
        "ceo": "Sureel Choksi",
        "summary": "Global wholesale hyperscale data center campus operator across North America, EMEA, and APAC leased to investment-grade cloud tenants.",
        "latest_valuation_b": 9.2,
        "valuation_note": "$9.2B DigitalBridge & Silver Lake equity investment/buyout anchor (private infra platform)",
        "arr_or_rev_b": None,
        "arr_label": "Undisclosed (Private Real Asset)",
        "gross_margin_note": "High-visibility triple-net / long-duration hyperscaler lease cash flows",
        "fcf_status": "Project-Financed",
        "ndr_note": "15–20 yr IG leases",
        "valuation_history": [
            {"date": "2020", "label": "DigitalBridge Platform", "valuation_b": 3.5, "arr_b": None},
            {"date": "2024", "label": "Silver Lake / DB ($9.2B)", "valuation_b": 9.2, "arr_b": None},
        ],
        "ownership_note": "Controlled by DigitalBridge-managed funds alongside Silver Lake and sovereign co-investor GIC.",
        "lead_investors": ["DigitalBridge (Controlling)", "Silver Lake", "GIC"],
        "strategic_backers": ["Ares", "Blackstone Credit (Debt)", "Apollo"],
        "why_credit_cares": "Gold standard for AI real-asset credit: live Q3 2026 10-Q filings from Blackstone BCRED (SOFR + 250 bps) and Ares Strategic (9.50%) mark Vantage near 99.9¢–100.0¢/$.",
        "form_d_query": None,
        "edgar_match": "Vantage Data Centers",
    },
    "applied-digital": {
        "slug": "applied-digital",
        "name": "Applied Digital",
        "ticker": "APLD",
        "cik": "0001144879",
        "bucket": "gpu_neocloud",
        "status_badge": "Public · APLD",
        "hq": "Dallas, TX",
        "founded": "2001",
        "ceo": "Wes Cummins",
        "summary": "Developer and operator of high-density liquid-cooled AI/HPC data center campuses (including North Dakota megawatt builds).",
        "latest_valuation_b": None,
        "valuation_note": "Publicly traded (APLD) — inspect live quarterly SEC XBRL income statement below",
        "arr_or_rev_b": 1.37,
        "arr_label": "~$1.37B Annualized (Q1 FY27 $342M)",
        "gross_margin_note": "Transitioning from legacy hosting to long-term HPC campus leases",
        "fcf_status": "Negative (Buildout)",
        "ndr_note": "Milestone-driven leases",
        "valuation_history": [],
        "ownership_note": "Publicly listed equity; backed at the asset level by Macquarie infrastructure capital, Nvidia, and specialty lenders.",
        "lead_investors": ["Macquarie (Infra Capital)", "Trinity Capital (Credit)"],
        "strategic_backers": ["Nvidia"],
        "why_credit_cares": "Shows how high smaller-scale HPC buildouts price: Eagle Point Trinity's Q3 2026 10-Q discloses a Fixed 19.0% equipment financing tranche (marked 101.9¢).",
        "form_d_query": None,
        "edgar_match": "Applied Digital",
    },
    "oracle": {
        "slug": "oracle",
        "name": "Oracle Corp",
        "ticker": "ORCL",
        "cik": "0001341439",
        "bucket": "dc_infra_jv",
        "status_badge": "Public · ORCL",
        "hq": "Austin, TX",
        "founded": "1977",
        "ceo": "Safra Catz",
        "summary": "Enterprise database and cloud infrastructure giant (OCI) scaling multi-gigawatt AI mega-campuses via bank syndications and private-credit JVs.",
        "latest_valuation_b": None,
        "valuation_note": "Publicly traded (ORCL) — inspect live quarterly SEC XBRL income statement below",
        "arr_or_rev_b": 88.4,
        "arr_label": "~$88B Run-Rate (Q2 FY27 $22.1B)",
        "gross_margin_note": "Strong ~34% GAAP operating margin supporting investment-grade credit access",
        "fcf_status": "CapEx-Heavy Positive OpCF",
        "ndr_note": "Massive OCI AI backlog",
        "valuation_history": [],
        "ownership_note": "Public mega-cap led by founder/CTO Larry Ellison (~40%+ ownership stake) alongside Vanguard, BlackRock, and State Street.",
        "lead_investors": ["Larry Ellison (~40%+)", "Vanguard", "BlackRock", "State Street"],
        "strategic_backers": ["JPMorgan", "Blue Owl (JV Credit)"],
        "why_credit_cares": "Investment-grade balance sheet lets Oracle pair bank lines with Blue Owl private-credit JVs at SOFR + 200–325 bps — half the spread of neocloud borrowers.",
        "form_d_query": None,
        "edgar_match": None,
    },
}

_BORROWER_ALIAS_PATTERNS: List[Tuple[str, str]] = [
    ("databricks", "databricks"),
    ("coreweave", "coreweave"),
    ("openai", "openai"),
    ("anthropic", "anthropic"),
    ("xai", "xai"),
    ("crusoe", "crusoe"),
    ("lambda", "lambda"),
    ("scale ai", "scale-ai"),
    ("vantage", "vantage"),
    ("applied digital", "applied-digital"),
    ("fluidstack", "applied-digital"),
    ("oracle", "oracle"),
    ("meta", "vantage"),
    ("qts", "vantage"),
]


def resolve_borrower_slug(name: str) -> Optional[str]:
    low = (name or "").strip().lower()
    if low in AI_BORROWER_PROFILES:
        return low
    # Avoid mapping Meta–Blue Owl or Blackstone QTS wrongly to Vantage unless Vantage
    if "vantage" in low:
        return "vantage"
    if "meta" in low or "qts" in low:
        return None
    for needle, slug in _BORROWER_ALIAS_PATTERNS:
        if needle in ("meta", "qts"):
            continue
        if needle in low:
            return slug
    return None


def build_borrower_directory(deals: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    debt_by_slug: Dict[str, float] = {}
    for d in deals:
        sl = d.get("borrower_slug") or resolve_borrower_slug(str(d.get("borrower") or ""))
        if sl:
            debt_by_slug[sl] = debt_by_slug.get(sl, 0.0) + float(d.get("size_b") or 0.0)
    out: List[Dict[str, Any]] = []
    for slug, prof in AI_BORROWER_PROFILES.items():
        out.append(
            {
                "slug": slug,
                "name": prof["name"],
                "ticker": prof["ticker"],
                "bucket": prof["bucket"],
                "status_badge": prof["status_badge"],
                "latest_valuation_b": prof["latest_valuation_b"],
                "arr_or_rev_b": prof["arr_or_rev_b"],
                "tracked_debt_b": round(debt_by_slug.get(slug, 0.0), 2),
                "fcf_status": prof["fcf_status"],
            }
        )
    return out


def parse_xbrl_mini_financials(facts_json: Dict[str, Any]) -> Dict[str, Any]:
    """Extract latest 4 single-quarter income-statement rows and balance-sheet cash/debt from SEC XBRL."""
    gaap = ((facts_json or {}).get("facts") or {}).get("us-gaap") or {}

    def _single_quarters(tags: List[str]) -> Dict[str, Tuple[float, str]]:
        by_end: Dict[str, Tuple[str, float, str]] = {}
        for tag in tags:
            units = ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []
            for u in units:
                if u.get("form") not in ("10-Q", "10-K"):
                    continue
                s_str = u.get("start")
                e_str = u.get("end")
                val = _safe_float(u.get("val"))
                if not s_str or not e_str or val is None:
                    continue
                try:
                    sd = datetime.strptime(s_str, "%Y-%m-%d")
                    ed = datetime.strptime(e_str, "%Y-%m-%d")
                except ValueError:
                    continue
                days = (ed - sd).days
                if not (70 <= days <= 115):
                    continue
                filed = str(u.get("filed") or "")
                prev = by_end.get(e_str)
                if prev is None or filed >= prev[0]:
                    by_end[e_str] = (filed, val, str(u.get("form")))
            if by_end:
                break
        return {k: (v[1], v[2]) for k, v in by_end.items()}

    def _latest_instant(tags: List[str]) -> Tuple[Optional[float], Optional[str]]:
        best: Optional[Tuple[str, str, float]] = None
        for tag in tags:
            units = ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []
            for u in units:
                if u.get("form") not in ("10-Q", "10-K"):
                    continue
                e_str = u.get("end")
                val = _safe_float(u.get("val"))
                if not e_str or val is None:
                    continue
                filed = str(u.get("filed") or "")
                cand = (e_str, filed, val)
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand
        if best is None:
            return None, None
        return round(best[2] / 1e6, 1), best[0]

    revs = _single_quarters(["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"])
    ops = _single_quarters(["OperatingIncomeLoss"])
    nets = _single_quarters(["NetIncomeLoss"])
    all_ends = sorted(set(revs.keys()) | set(ops.keys()) | set(nets.keys()), reverse=True)[:4]

    quarters: List[Dict[str, Any]] = []
    for end_dt in all_ends:
        rev_tup = revs.get(end_dt)
        op_tup = ops.get(end_dt)
        net_tup = nets.get(end_dt)
        rev_m = round(rev_tup[0] / 1e6, 1) if rev_tup else None
        op_m = round(op_tup[0] / 1e6, 1) if op_tup else None
        net_m = round(net_tup[0] / 1e6, 1) if net_tup else None
        form = (rev_tup or op_tup or net_tup or (0.0, "10-Q"))[1]
        op_margin = round((op_m / rev_m) * 100.0, 1) if (rev_m and rev_m > 0 and op_m is not None) else None
        quarters.append(
            {
                "period_end": end_dt,
                "form": form,
                "revenue_m": rev_m,
                "operating_income_m": op_m,
                "operating_margin_pct": op_margin,
                "net_income_m": net_m,
            }
        )

    cash_m, cash_dt = _latest_instant(["CashAndCashEquivalentsAtCarryingValue"])
    debt_m, debt_dt = _latest_instant(["LongTermDebt", "LongTermDebtNoncurrent"])
    return {
        "quarters": quarters,
        "cash_m": cash_m,
        "long_term_debt_m": debt_m,
        "bs_period_end": cash_dt or debt_dt,
    }


def _fetch_xbrl_mini_financials(cik: str) -> Dict[str, Any]:
    cik_pad = "".join(ch for ch in str(cik or "") if ch.isdigit()).zfill(10)
    if not cik_pad.strip("0"):
        return {"quarters": [], "cash_m": None, "long_term_debt_m": None, "bs_period_end": None}
    hdr = dict(SEC_HEADERS)
    hdr["Accept"] = "application/json"
    try:
        r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_pad}.json", headers=hdr, timeout=18)
        r.encoding = "utf-8"
        if r.status_code == 200:
            return parse_xbrl_mini_financials(r.json())
    except Exception:
        pass
    return {"quarters": [], "cash_m": None, "long_term_debt_m": None, "bs_period_end": None}


def _fetch_form_d_filings(query_name: str) -> List[Dict[str, str]]:
    hdr = dict(SEC_HEADERS)
    hdr["Accept"] = "application/json"
    try:
        r = requests.get(
            "https://efts.sec.gov/LATEST/search-index",
            params={
                "q": f'"{query_name}"',
                "forms": "D,D/A",
                "dateRange": "custom",
                "startdt": "2023-01-01",
            },
            headers=hdr,
            timeout=14,
        )
        r.encoding = "utf-8"
        if r.status_code != 200:
            return []
        hits = sorted(
            (r.json().get("hits") or {}).get("hits") or [],
            key=lambda h: str(((h or {}).get("_source") or {}).get("file_date") or ""),
            reverse=True,
        )
        out: List[Dict[str, str]] = []
        seen: set[str] = set()
        for h in hits:
            src = (h or {}).get("_source") or {}
            names = src.get("display_names") or []
            raw_name = str(names[0] if names else "Form D SPV").split("(CIK")[0].strip()
            ciks = src.get("ciks") or []
            cik = str(ciks[0] if ciks else "").zfill(10) if ciks else ""
            if cik in seen:
                continue
            seen.add(cik)
            out.append(
                {
                    "entity_name": raw_name[:68],
                    "form": str(src.get("form") or "D"),
                    "file_date": str(src.get("file_date") or ""),
                    "cik": cik,
                    "url": _build_sec_filing_url(cik, str((h or {}).get("_id") or "")),
                }
            )
            if len(out) >= 4:
                break
        return out
    except Exception:
        return []


def get_ai_credit_borrower_detail(
    conn: sqlite3.Connection,
    slug: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Return Mini Stock Detail dossier for a tracked AI credit borrower (live XBRL/Form D + cached credit)."""
    key_slug = (slug or "").strip().lower()
    all_profiles = _all_borrower_profiles(conn)
    if key_slug not in all_profiles:
        raise KeyError(key_slug)

    prof = dict(all_profiles[key_slug])
    cache_key = f"ai_credit_borrower_{key_slug}"

    enrichment: Optional[Dict[str, Any]] = None
    if not force_refresh:
        try:
            row = conn.execute("SELECT value FROM settings WHERE key = ? LIMIT 1", (cache_key,)).fetchone()
            if row and row[0]:
                cached = json.loads(row[0])
                gen_dt = datetime.fromisoformat(str(cached.get("fetched_at") or "").replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - gen_dt).total_seconds() < AI_CREDIT_TTL_SECONDS:
                    enrichment = cached
        except Exception:
            enrichment = None

    if enrichment is None:
        xbrl = _fetch_xbrl_mini_financials(prof["cik"]) if prof.get("cik") else {
            "quarters": [],
            "cash_m": None,
            "long_term_debt_m": None,
            "bs_period_end": None,
        }
        form_d = _fetch_form_d_filings(prof["form_d_query"]) if prof.get("form_d_query") else []
        enrichment = {
            "fetched_at": _utc_now_iso(),
            "xbrl": xbrl,
            "form_d_filings": form_d,
        }
        try:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (cache_key, json.dumps(enrichment)),
            )
            conn.commit()
        except Exception:
            pass

    snap = get_cached_ai_credit(conn)
    all_deals = _all_credit_deals(conn, (snap or {}).get("deals"))
    matching_deals = [
        d for d in all_deals
        if (d.get("borrower_slug") or resolve_borrower_slug(str(d.get("borrower") or ""))) == key_slug
    ]
    all_marks = (snap or {}).get("bdc_marks") or []
    edgar_key = prof.get("edgar_match")
    matching_marks = [
        m for m in all_marks
        if (edgar_key and str(m.get("borrower") or "").lower() == edgar_key.lower())
        or resolve_borrower_slug(str(m.get("borrower") or "")) == key_slug
    ]
    matching_edgar = [
        e for e in ((snap or {}).get("edgar_filings") or [])
        if edgar_key and str(e.get("borrower") or "").lower() == edgar_key.lower()
    ]
    name_token = prof["name"].split()[0].lower()
    matching_wire = [
        w for w in ((snap or {}).get("deal_wire") or [])
        if name_token in str(w.get("title") or "").lower()
    ][:4]

    # Live price if present in cached baskets
    live_price: Optional[float] = None
    live_ret_3m: Optional[float] = None
    if prof.get("ticker") and snap:
        for grp in ("borrowers", "lenders", "bdcs"):
            for t in ((snap.get("baskets") or {}).get(grp) or {}).get("tickers") or []:
                if t.get("symbol") == prof["ticker"]:
                    live_price = t.get("price")
                    live_ret_3m = t.get("ret_3m_pct")
                    break

    tracked_debt_b = round(sum(float(d.get("size_b") or 0.0) for d in matching_deals), 2)
    xbrl_obj = enrichment.get("xbrl") or {"quarters": [], "cash_m": None, "long_term_debt_m": None, "bs_period_end": None}
    val_b = prof.get("latest_valuation_b")
    arr_b = prof.get("arr_or_rev_b")
    med_mark = _median_valid([m.get("mark_to_par_cents") for m in matching_marks])

    credit_metrics = {
        "tracked_debt_b": tracked_debt_b,
        "debt_to_valuation_pct": round((tracked_debt_b / val_b) * 100.0, 1) if (val_b and val_b > 0 and tracked_debt_b > 0) else None,
        "debt_to_arr_x": round(tracked_debt_b / arr_b, 2) if (arr_b and arr_b > 0 and tracked_debt_b > 0) else None,
        "ev_to_arr_x": round(val_b / arr_b, 1) if (val_b and arr_b and arr_b > 0) else None,
        "audited_marks_count": len(matching_marks),
        "median_mark_cents": med_mark,
        "live_price": live_price,
        "live_ret_3m_pct": live_ret_3m,
    }

    return {
        "generated_at": enrichment.get("fetched_at") or _utc_now_iso(),
        **prof,
        "credit_metrics": credit_metrics,
        "xbrl_quarters": xbrl_obj.get("quarters") or [],
        "cash_m": xbrl_obj.get("cash_m"),
        "long_term_debt_m": xbrl_obj.get("long_term_debt_m"),
        "bs_period_end": xbrl_obj.get("bs_period_end"),
        "form_d_filings": enrichment.get("form_d_filings") or [],
        "deals": matching_deals,
        "bdc_marks": matching_marks,
        "edgar_summary": matching_edgar[0] if matching_edgar else None,
        "related_wire": matching_wire,
    }


AI_CREDIT_CUSTOM_BORROWERS_KEY = "ai_credit_custom_borrowers"
AI_CREDIT_CUSTOM_DEALS_KEY = "ai_credit_custom_deals"
AI_CREDIT_DISMISSED_KEY = "ai_credit_dismissed_entrants"

ENTRANT_GATE_POLICY: Dict[str, Any] = {
    "min_arr_software_b": 0.25,
    "min_gpu_or_infra_b": 0.50,
    "rule_summary": "≥$500M GPU/Infra or ≥$250M ARR software · Tier-1 lender or SEC 10-Q/10-K holding · Closed vs. Pipeline/Rumored separation.",
}

_TIER1_LENDERS: List[str] = [
    "Blackstone", "Blue Owl", "Apollo", "Ares", "KKR", "Carlyle",
    "JPMorgan", "Morgan Stanley", "Goldman Sachs", "Macquarie",
    "HPS", "Oaktree", "Magnetar", "Brookfield", "PIMCO",
    "Silver Lake", "DigitalBridge", "Citi", "Barclays", "BNP",
    "Trinity", "Diameter", "MSD",
]

_RUMOR_KEYWORDS: Tuple[str, ...] = (
    "seeks", "in talks", "eyes ", "explores", "weighs", "mulls",
    "considering", "reportedly", "pitching", "talks to",
)

EMERGING_CANDIDATE_CATALOG: List[Dict[str, Any]] = [
    {"slug": "nscale", "name": "Nscale", "ticker": None, "bucket": "gpu_neocloud"},
    {"slug": "nebius", "name": "Nebius", "ticker": "NBIS", "bucket": "gpu_neocloud"},
    {"slug": "iren", "name": "IREN", "ticker": "IREN", "bucket": "gpu_neocloud"},
    {"slug": "cohere", "name": "Cohere", "ticker": None, "bucket": "arr_software"},
    {"slug": "mistral", "name": "Mistral", "ticker": None, "bucket": "arr_software"},
    {"slug": "groq", "name": "Groq", "ticker": None, "bucket": "gpu_neocloud"},
    {"slug": "together-ai", "name": "Together AI", "ticker": None, "bucket": "gpu_neocloud"},
    {"slug": "cerebras", "name": "Cerebras", "ticker": None, "bucket": "gpu_neocloud"},
    {"slug": "switch", "name": "Switch", "ticker": None, "bucket": "dc_infra_jv"},
    {"slug": "compass-datacenters", "name": "Compass Datacenters", "ticker": None, "bucket": "dc_infra_jv"},
    {"slug": "stack-infrastructure", "name": "Stack Infrastructure", "ticker": None, "bucket": "dc_infra_jv"},
    {"slug": "cyrusone", "name": "CyrusOne", "ticker": None, "bucket": "dc_infra_jv"},
    {"slug": "aligned-data-centers", "name": "Aligned Data Centers", "ticker": None, "bucket": "dc_infra_jv"},
    {"slug": "hut-8", "name": "Hut 8", "ticker": "HUT", "bucket": "gpu_neocloud"},
    {"slug": "cipher-mining", "name": "Cipher Mining", "ticker": "CIFR", "bucket": "gpu_neocloud"},
    {"slug": "terawulf", "name": "TeraWulf", "ticker": "WULF", "bucket": "gpu_neocloud"},
    {"slug": "equinix", "name": "Equinix", "ticker": "EQIX", "bucket": "dc_infra_jv"},
    {"slug": "digital-realty", "name": "Digital Realty", "ticker": "DLR", "bucket": "dc_infra_jv"},
    {"slug": "spacex", "name": "SpaceX", "ticker": "SPCX", "bucket": "gpu_neocloud"},
    {"slug": "perplexity", "name": "Perplexity", "ticker": None, "bucket": "arr_software"},
    {"slug": "poolside", "name": "Poolside", "ticker": None, "bucket": "arr_software"},
    {"slug": "thinking-machines", "name": "Thinking Machines", "ticker": None, "bucket": "arr_software"},
]

_SEC_TICKERS_CACHE: Dict[str, Any] = {"ts": 0.0, "rows": []}


def _slugify_borrower(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return s[:48] or "custom-borrower"


def _parse_amount_badge_to_b(text: str) -> Optional[float]:
    m = _AMOUNT_BADGE_RE.search(text or "")
    if not m:
        return None
    val = _safe_float(m.group(1))
    if val is None or val <= 0:
        return None
    unit = m.group(2).lower()
    if unit.startswith("t"):
        return round(val * 1000.0, 2)
    if unit.startswith("b"):
        return round(val, 2)
    return round(val / 1000.0, 3)


def _detect_lenders_in_text(text: str) -> List[str]:
    low = (text or "").lower()
    found: List[str] = []
    for lender in _TIER1_LENDERS:
        if re.search(r"\b" + re.escape(lender.lower()) + r"\b", low):
            found.append(lender)
    return found


def _is_rumor_headline(text: str) -> bool:
    low = (text or "").lower()
    return any(k in low for k in _RUMOR_KEYWORDS)


def evaluate_entrant_gate(
    bucket: str,
    amount_b: Optional[float],
    detected_lenders: List[str],
    sec_filings_count: int = 0,
    is_rumor_only: bool = False,
) -> Dict[str, Any]:
    """Evaluate a prospective AI credit borrower against the 3-part institutional gate."""
    size_floor_b = 0.25 if bucket == "arr_software" else 0.50
    size_ok = (amount_b is not None and amount_b >= size_floor_b) or sec_filings_count > 0
    lender_ok = len(detected_lenders) > 0 or sec_filings_count > 0
    closed_ok = not is_rumor_only

    reasons: List[str] = []
    if size_ok:
        if sec_filings_count > 0 and (amount_b is None or amount_b < size_floor_b):
            reasons.append(f"Confirmed in {sec_filings_count} SEC 10-Q/10-K filing(s)")
        else:
            reasons.append(f"Size ${(amount_b or 0):.2f}B meets ≥${size_floor_b:.2f}B floor")
    else:
        reasons.append(f"Below ≥${size_floor_b:.2f}B floor (no SEC 10-Q confirmation)")

    if lender_ok:
        if detected_lenders:
            reasons.append(f"Tier-1 lender signal: {', '.join(detected_lenders[:3])}")
        else:
            reasons.append(f"Audited inside {sec_filings_count} BDC/fund filing(s)")
    else:
        reasons.append("No Tier-1 lender or BDC 10-Q confirmation yet")

    if closed_ok:
        reasons.append("No rumor-only language detected")
    else:
        reasons.append("Tagged Pipeline / Rumored (headline uses 'seeks'/'in talks' wording)")

    if size_ok and lender_ok and closed_ok:
        stage = "Active Eligible"
        passes_gate = True
    elif size_ok and (lender_ok or not closed_ok):
        stage = "Pipeline / Rumored"
        passes_gate = False
    else:
        stage = "Below Gate"
        passes_gate = False

    return {
        "passes_gate": passes_gate,
        "stage": stage,
        "size_floor_b": size_floor_b,
        "checks": {
            "size_ok": size_ok,
            "lender_ok": lender_ok,
            "closed_ok": closed_ok,
        },
        "reasons": reasons,
    }


def _load_json_setting(conn: sqlite3.Connection, key: str, default: Any) -> Any:
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ? LIMIT 1", (key,)).fetchone()
        if row and row[0]:
            return json.loads(row[0])
    except Exception:
        pass
    return default


def _save_json_setting(conn: sqlite3.Connection, key: str, obj: Any) -> None:
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(obj)),
        )
        conn.commit()
    except Exception:
        pass


def _all_borrower_profiles(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in AI_BORROWER_PROFILES.items()}
    custom = _load_json_setting(conn, AI_CREDIT_CUSTOM_BORROWERS_KEY, {})
    if isinstance(custom, dict):
        for slug, prof in custom.items():
            if isinstance(prof, dict) and slug not in AI_BORROWER_PROFILES:
                p = dict(prof)
                p["is_custom"] = True
                merged[slug] = p
    return merged


def _all_credit_deals(
    conn: sqlite3.Connection,
    base_deals: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    deals: List[Dict[str, Any]] = [dict(d) for d in (base_deals if base_deals is not None else AI_CREDIT_DEALS)]
    seen_ids = {str(d.get("id") or "") for d in deals}
    custom = _load_json_setting(conn, AI_CREDIT_CUSTOM_DEALS_KEY, [])
    if isinstance(custom, list):
        for cd in custom:
            if isinstance(cd, dict) and str(cd.get("id") or "") not in seen_ids:
                row = dict(cd)
                row["is_custom"] = True
                deals.append(row)
    return deals


def discover_emerging_entrants(
    deal_wire: List[Dict[str, Any]],
    known_slugs: set[str],
    dismissed_slugs: set[str],
) -> List[Dict[str, Any]]:
    """Scan live Deal Wire headlines for rising AI/data-center entrants not yet tracked."""
    found: Dict[str, Dict[str, Any]] = {}
    for w in deal_wire or []:
        title = str(w.get("title") or "")
        if not title:
            continue
        for cand in EMERGING_CANDIDATE_CATALOG:
            sl = cand["slug"]
            if sl in known_slugs or sl in dismissed_slugs:
                continue
            pat = r"\b" + re.escape(cand["name"]) + r"\b"
            if not re.search(pat, title, re.I):
                continue
            amt_b = _parse_amount_badge_to_b(title)
            lenders = _detect_lenders_in_text(title)
            rumor = _is_rumor_headline(title)
            gate = evaluate_entrant_gate(
                bucket=cand["bucket"],
                amount_b=amt_b,
                detected_lenders=lenders,
                sec_filings_count=0,
                is_rumor_only=rumor,
            )
            existing = found.get(sl)
            pub_dt = str(w.get("published_date") or "")
            if existing is None or (gate["passes_gate"] and not existing["gate"]["passes_gate"]) or (
                (amt_b or 0) > (existing.get("detected_amount_b") or 0)
            ):
                found[sl] = {
                    "slug": sl,
                    "name": cand["name"],
                    "ticker": cand["ticker"],
                    "bucket": cand["bucket"],
                    "detected_amount_b": amt_b,
                    "detected_lenders": lenders,
                    "is_rumor_only": rumor,
                    "headline": title,
                    "source": str(w.get("source") or "Market Wire"),
                    "published_date": pub_dt,
                    "url": str(w.get("url") or ""),
                    "gate": gate,
                }
    order = {"Active Eligible": 0, "Pipeline / Rumored": 1, "Below Gate": 2}
    ranked = sorted(
        found.values(),
        key=lambda x: (order.get(x["gate"]["stage"], 9), -(x.get("detected_amount_b") or 0.0), x.get("published_date") or ""),
    )
    return ranked[:10]


def _overlay_custom_state(conn: sqlite3.Connection, snap: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(snap)
    profiles = _all_borrower_profiles(conn)
    all_deals = _all_credit_deals(conn, snap.get("deals"))
    # Recompute lightweight borrower_directory including custom entries
    debt_by_slug: Dict[str, float] = {}
    for d in all_deals:
        sl = d.get("borrower_slug") or resolve_borrower_slug(str(d.get("borrower") or ""))
        if sl:
            debt_by_slug[sl] = debt_by_slug.get(sl, 0.0) + float(d.get("size_b") or 0.0)
    directory = [
        {
            "slug": sl,
            "name": prof["name"],
            "ticker": prof.get("ticker"),
            "bucket": prof.get("bucket", "gpu_neocloud"),
            "status_badge": prof.get("status_badge", "Custom"),
            "latest_valuation_b": prof.get("latest_valuation_b"),
            "arr_or_rev_b": prof.get("arr_or_rev_b"),
            "tracked_debt_b": round(debt_by_slug.get(sl, 0.0), 2),
            "fcf_status": prof.get("fcf_status", "Undisclosed"),
            "is_custom": bool(prof.get("is_custom")),
        }
        for sl, prof in profiles.items()
    ]
    dismissed_raw = _load_json_setting(conn, AI_CREDIT_DISMISSED_KEY, [])
    dismissed = {str(s) for s in dismissed_raw} if isinstance(dismissed_raw, list) else set()
    known_slugs = set(profiles.keys())

    out["deals"] = all_deals
    out["borrower_directory"] = directory
    out["emerging_entrants"] = discover_emerging_entrants(
        out.get("deal_wire") or [],
        known_slugs=known_slugs,
        dismissed_slugs=dismissed,
    )
    out["gate_policy"] = ENTRANT_GATE_POLICY
    return out


def _lookup_sec_company_ticker(query: str, ticker: Optional[str] = None) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Lookup (ticker, zero-padded CIK, title) via cached SEC company_tickers.json."""
    now = time.time()
    rows = _SEC_TICKERS_CACHE.get("rows") or []
    if not rows or (now - float(_SEC_TICKERS_CACHE.get("ts") or 0.0)) > 86400:
        try:
            r = requests.get(
                "https://www.sec.gov/files/company_tickers.json",
                headers={"User-Agent": SEC_HEADERS["User-Agent"], "Accept": "application/json"},
                timeout=12,
            )
            r.encoding = "utf-8"
            if r.status_code == 200:
                rows = list((r.json() or {}).values())
                _SEC_TICKERS_CACHE["rows"] = rows
                _SEC_TICKERS_CACHE["ts"] = now
        except Exception:
            rows = []

    tk_clean = (ticker or "").strip().upper()
    q_low = (query or "").strip().lower()
    if tk_clean:
        for v in rows:
            if str(v.get("ticker") or "").upper() == tk_clean:
                return tk_clean, str(v.get("cik_str") or "").zfill(10), str(v.get("title") or "")
    if q_low and len(q_low) >= 3:
        for v in rows:
            title_low = str(v.get("title") or "").lower()
            if title_low == q_low or title_low.startswith(q_low + " ") or title_low.startswith(q_low + ","):
                return str(v.get("ticker") or "").upper() or None, str(v.get("cik_str") or "").zfill(10), str(v.get("title") or "")
    return tk_clean or None, None, None


def probe_ai_credit_borrower(
    conn: sqlite3.Connection,
    query: str,
    ticker: Optional[str] = None,
    bucket: Optional[str] = None,
) -> Dict[str, Any]:
    """Run an on-demand live SEC EDGAR + Form D + XBRL + RSS gate check for any AI borrower."""
    name = (query or "").strip()
    if len(name) < 2:
        raise ValueError("Borrower name must be at least 2 characters.")
    slug = _slugify_borrower(name)

    resolved_tk, resolved_cik, sec_title = _lookup_sec_company_ticker(name, ticker)

    def _probe_edgar() -> Tuple[int, List[Dict[str, str]]]:
        hdr = {"User-Agent": SEC_HEADERS["User-Agent"], "Accept": "application/json"}
        soi_count = 0
        try:
            r = requests.get(
                "https://efts.sec.gov/LATEST/search-index",
                params={"q": f'"{name}" "Schedule of Investments"', "forms": "10-Q,10-K", "dateRange": "custom", "startdt": "2025-07-01"},
                headers=hdr,
                timeout=12,
            )
            r.encoding = "utf-8"
            if r.status_code == 200:
                tot = ((r.json().get("hits") or {}).get("total"))
                soi_count = int(tot.get("value") or 0) if isinstance(tot, dict) else int(tot or 0)
        except Exception:
            pass
        form_d = _fetch_form_d_filings(name)
        return soi_count, form_d

    def _probe_news() -> List[Dict[str, Any]]:
        hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "*/*"}
        q = f'"{name}" (debt OR credit OR loan OR financing OR valuation)'
        try:
            r = requests.get(
                f"https://news.google.com/rss/search?q={quote_plus(q)}+when:90d&hl=en-US&gl=US&ceid=US:en",
                headers=hdr,
                timeout=12,
            )
            r.encoding = "utf-8"
            if r.status_code == 200:
                items = parse_deal_wire_rss(r.text, default_bucket=bucket or "gpu_neocloud")
                items.sort(key=lambda x: str(x.get("published_date") or ""), reverse=True)
                return items[:4]
        except Exception:
            pass
        return []

    soi_count = 0
    form_d_filings: List[Dict[str, str]] = []
    headlines: List[Dict[str, Any]] = []
    xbrl: Dict[str, Any] = {"quarters": [], "cash_m": None, "long_term_debt_m": None, "bs_period_end": None}

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_edgar = pool.submit(_probe_edgar)
        f_news = pool.submit(_probe_news)
        f_xbrl = pool.submit(_fetch_xbrl_mini_financials, resolved_cik) if resolved_cik else None
        try:
            soi_count, form_d_filings = f_edgar.result(timeout=20)
        except Exception:
            pass
        try:
            headlines = f_news.result(timeout=18)
        except Exception:
            pass
        if f_xbrl is not None:
            try:
                xbrl = f_xbrl.result(timeout=20)
            except Exception:
                pass

    combined_titles = " ".join(str(h.get("title") or "") for h in headlines)
    inferred_bucket = bucket if bucket in BUCKET_META else _classify_wire_bucket(f"{name} {combined_titles}".lower(), "gpu_neocloud")
    amounts = [_parse_amount_badge_to_b(str(h.get("title") or "")) for h in headlines]
    valid_amts = [a for a in amounts if a is not None]
    max_amt_b = max(valid_amts) if valid_amts else None
    lenders = _detect_lenders_in_text(combined_titles)
    is_rumor = bool(headlines) and all(_is_rumor_headline(str(h.get("title") or "")) for h in headlines[:2])

    gate = evaluate_entrant_gate(
        bucket=inferred_bucket,
        amount_b=max_amt_b,
        detected_lenders=lenders,
        sec_filings_count=soi_count,
        is_rumor_only=is_rumor,
    )
    all_profiles = _all_borrower_profiles(conn)
    return {
        "slug": slug,
        "name": name,
        "sec_title": sec_title,
        "ticker": resolved_tk,
        "cik": resolved_cik,
        "bucket": inferred_bucket,
        "already_tracked": slug in all_profiles,
        "sec_10q_count": soi_count,
        "form_d_count": len(form_d_filings),
        "form_d_filings": form_d_filings,
        "xbrl": xbrl,
        "headlines": headlines,
        "detected_amount_b": max_amt_b,
        "detected_lenders": lenders,
        "is_rumor_only": is_rumor,
        "gate": gate,
    }


def promote_ai_credit_entrant(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Promote an emerging or probed borrower into the custom SQLite borrower directory (+ optional deal)."""
    name = str(payload.get("name") or "").strip()
    if len(name) < 2:
        raise ValueError("Borrower name is required.")
    slug = _slugify_borrower(str(payload.get("slug") or name))
    if slug in AI_BORROWER_PROFILES:
        raise ValueError(f"{name} is already a core built-in borrower.")

    bucket = str(payload.get("bucket") or "gpu_neocloud")
    if bucket not in BUCKET_META:
        bucket = "gpu_neocloud"
    ticker = (str(payload.get("ticker") or "").strip().upper()) or None
    cik = ("".join(ch for ch in str(payload.get("cik") or "") if ch.isdigit()).zfill(10)) or None
    if cik == "0000000000":
        cik = None

    lenders_raw = payload.get("lenders") or []
    lenders = [str(x).strip() for x in lenders_raw if str(x).strip()]
    val_b = _safe_float(payload.get("valuation_b"))
    arr_b = _safe_float(payload.get("arr_b"))
    facility_size_b = _safe_float(payload.get("facility_size_b"))
    is_rumor_only = bool(payload.get("is_rumor_only"))
    structure = str(payload.get("structure") or ("Infra JV / ABS" if bucket == "dc_infra_jv" else "ARR Term Loan" if bucket == "arr_software" else "GPU-Backed / DDTL"))
    pricing_label = str(payload.get("pricing_label") or "Undisclosed / TBD")
    source_url = str(payload.get("source_url") or "https://www.sec.gov/edgar/search/")
    summary = str(payload.get("summary") or f"User-tracked {BUCKET_META[bucket]['label']} entrant promoted via the AI Private Credit gate.")

    custom_borrowers = _load_json_setting(conn, AI_CREDIT_CUSTOM_BORROWERS_KEY, {})
    if not isinstance(custom_borrowers, dict):
        custom_borrowers = {}
    custom_borrowers[slug] = {
        "slug": slug,
        "name": name,
        "ticker": ticker,
        "cik": cik,
        "bucket": bucket,
        "status_badge": f"Public · {ticker}" if ticker else ("Pipeline" if is_rumor_only else "Private · Tracked"),
        "hq": "See SEC / Press",
        "founded": "—",
        "ceo": "—",
        "summary": summary,
        "latest_valuation_b": val_b,
        "valuation_note": f"${val_b:.1f}B tracked valuation" if val_b else "Private / unpriced in ledger — update via live probe or filings.",
        "arr_or_rev_b": arr_b,
        "arr_label": f"${arr_b:.2f}B run-rate" if arr_b else "See SEC XBRL / press disclosures",
        "gross_margin_note": "Custom tracked borrower — check SEC filings or deal wire for margin trends.",
        "fcf_status": "Pipeline" if is_rumor_only else "Tracking",
        "ndr_note": "Custom tracked entrant",
        "valuation_history": [],
        "ownership_note": "Check Form D filings & press disclosures for current institutional backers.",
        "lead_investors": lenders or ["See Form D / Wire"],
        "strategic_backers": [],
        "why_credit_cares": str(payload.get("headline") or f"Added to {BUCKET_META[bucket]['label']} watchlist via the 3-part institutional gate."),
        "form_d_query": name if not cik else None,
        "edgar_match": name,
        "is_custom": True,
    }
    _save_json_setting(conn, AI_CREDIT_CUSTOM_BORROWERS_KEY, custom_borrowers)

    # Optional custom deal entry
    if facility_size_b is not None and facility_size_b > 0:
        custom_deals = _load_json_setting(conn, AI_CREDIT_CUSTOM_DEALS_KEY, [])
        if not isinstance(custom_deals, list):
            custom_deals = []
        deal_id = f"custom-{slug}-{hashlib.sha1(f'{slug}|{facility_size_b}|{structure}'.encode('utf-8')).hexdigest()[:8]}"
        if not any(d.get("id") == deal_id for d in custom_deals):
            custom_deals.append(
                {
                    "id": deal_id,
                    "borrower": name,
                    "borrower_slug": slug,
                    "ticker": ticker,
                    "bucket": bucket,
                    "bucket_label": BUCKET_META[bucket]["short_label"],
                    "structure": structure,
                    "size_b": round(facility_size_b, 2),
                    "date": datetime.now(timezone.utc).strftime("%b %Y"),
                    "lead_lenders": lenders or ["TBD / Syndicate"],
                    "pricing_label": pricing_label,
                    "spread_bps": None,
                    "est_all_in_yield_pct": None,
                    "maturity": "TBD",
                    "collateral": BUCKET_META[bucket]["collateral_summary"],
                    "purpose": str(payload.get("headline") or "User-promoted AI private credit facility."),
                    "status": "Pipeline / Rumored" if is_rumor_only else "Performing",
                    "how_it_works": "Added through Credenza's 3-part institutional gate; refine terms as final SEC filings publish.",
                    "risk_note": BUCKET_META[bucket]["key_risk"],
                    "source_label": "Promoted Entrant",
                    "source_url": source_url,
                    "is_custom": True,
                }
            )
            _save_json_setting(conn, AI_CREDIT_CUSTOM_DEALS_KEY, custom_deals)

    # Remove from dismissed list if previously dismissed
    dismissed = _load_json_setting(conn, AI_CREDIT_DISMISSED_KEY, [])
    if isinstance(dismissed, list) and slug in dismissed:
        _save_json_setting(conn, AI_CREDIT_DISMISSED_KEY, [s for s in dismissed if s != slug])

    # Clear borrower detail cache so fresh fetch runs on open
    try:
        conn.execute("DELETE FROM settings WHERE key = ?", (f"ai_credit_borrower_{slug}",))
        conn.commit()
    except Exception:
        pass

    return {"slug": slug, "name": name, "status": "promoted"}


def dismiss_ai_credit_entrant(conn: sqlite3.Connection, slug: str) -> List[str]:
    clean = _slugify_borrower(slug)
    dismissed = _load_json_setting(conn, AI_CREDIT_DISMISSED_KEY, [])
    if not isinstance(dismissed, list):
        dismissed = []
    if clean not in dismissed:
        dismissed.append(clean)
        _save_json_setting(conn, AI_CREDIT_DISMISSED_KEY, dismissed)
    return dismissed


def delete_custom_ai_credit_borrower(conn: sqlite3.Connection, slug: str) -> Dict[str, Any]:
    clean = (slug or "").strip().lower()
    if clean in AI_BORROWER_PROFILES:
        raise ValueError("Built-in core borrowers cannot be deleted.")
    custom_borrowers = _load_json_setting(conn, AI_CREDIT_CUSTOM_BORROWERS_KEY, {})
    if not isinstance(custom_borrowers, dict) or clean not in custom_borrowers:
        raise KeyError(clean)
    del custom_borrowers[clean]
    _save_json_setting(conn, AI_CREDIT_CUSTOM_BORROWERS_KEY, custom_borrowers)

    custom_deals = _load_json_setting(conn, AI_CREDIT_CUSTOM_DEALS_KEY, [])
    if isinstance(custom_deals, list):
        kept = [d for d in custom_deals if d.get("borrower_slug") != clean]
        _save_json_setting(conn, AI_CREDIT_CUSTOM_DEALS_KEY, kept)

    try:
        conn.execute("DELETE FROM settings WHERE key = ?", (f"ai_credit_borrower_{clean}",))
        conn.commit()
    except Exception:
        pass
    return {"slug": clean, "status": "deleted"}


def summarize_ai_credit_for_ai(snap: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Compact structured summary for Metis chat, debates, and briefings."""
    if not snap or not isinstance(snap, dict):
        return None
    fred = snap.get("fred") or {}
    vol = snap.get("volume_summary") or {}
    bdcs = (snap.get("baskets") or {}).get("bdcs") or {}
    lenders = (snap.get("baskets") or {}).get("lenders") or {}
    return {
        "generated_at": snap.get("generated_at"),
        "regime": snap.get("regime"),
        "tone": snap.get("tone"),
        "composite_score": snap.get("composite_score"),
        "verdict": snap.get("verdict"),
        "total_tracked_b": vol.get("total_tracked_b"),
        "deal_count": vol.get("deal_count"),
        "sofr_pct": (fred.get("SOFR") or {}).get("latest_value"),
        "hy_oas_pct": (fred.get("BAMLH0A0HYM2") or {}).get("latest_value"),
        "bbb_oas_pct": (fred.get("BAMLC0A4CBBB") or {}).get("latest_value"),
        "sloos_tightening_pct": (fred.get("DRTSCILM") or {}).get("latest_value"),
        "bdc_median_price_to_nav": bdcs.get("median_price_to_nav"),
        "bdc_ret_3m_median_pct": bdcs.get("ret_3m_median_pct"),
        "lenders_ret_3m_median_pct": lenders.get("ret_3m_median_pct"),
        "bdc_marks_count": (snap.get("bdc_marks_summary") or {}).get("count"),
        "bdc_marks_median_cents": (snap.get("bdc_marks_summary") or {}).get("median_mark_to_par_cents"),
        "bdc_pik_count": (snap.get("bdc_marks_summary") or {}).get("pik_count"),
        "deal_wire_count": len(snap.get("deal_wire") or []),
        "buckets": [
            {"id": b["id"], "label": b["label"], "volume_b": b["volume_b"], "share_pct": b["share_pct"]}
            for b in (vol.get("buckets") or [])
        ],
        "signals": [
            f"[{s.get('kind', '').upper()}] {s.get('title')}: {s.get('metric_badge')}"
            for s in (snap.get("signals") or [])[:5]
        ],
    }
