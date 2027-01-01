import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Database,
  ExternalLink,
  FileText,
  Landmark,
  Loader2,
  Newspaper,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import type {
  AiCreditBorrowerProbeResponse,
  AiCreditDeal,
  AiCreditEmergingEntrant,
  AiCreditResponse,
} from "../types";
import { BorrowerMiniDossierModal } from "./BorrowerMiniDossierModal";
import { InfoTooltip } from "./InfoTooltip";

type CanaryTab = "bdcs" | "lenders" | "borrowers";
type StatusFilter = "all" | "Performing" | "Bifurcated" | "Watch / Stress";
type WireFilter = "all" | "Deal / Facility" | "Stress / Risk" | "CMBS / ABS";

const BUCKET_STYLES: Record<string, { bar: string; badge: string; border: string; icon: React.ReactNode }> = {
  arr_software: {
    bar: "bg-cyan-400",
    badge: "bg-cyan-500/15 border-cyan-500/40 text-cyan-300",
    border: "border-cyan-500/35",
    icon: <Database className="w-3.5 h-3.5 text-cyan-300 shrink-0" />,
  },
  gpu_neocloud: {
    bar: "bg-amber-400",
    badge: "bg-amber-500/15 border-amber-500/40 text-amber-300",
    border: "border-amber-500/35",
    icon: <Cpu className="w-3.5 h-3.5 text-amber-300 shrink-0" />,
  },
  dc_infra_jv: {
    bar: "bg-emerald-400",
    badge: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
    border: "border-emerald-500/35",
    icon: <Building2 className="w-3.5 h-3.5 text-emerald-300 shrink-0" />,
  },
};

const STRUCT_COLORS = ["bg-emerald-400", "bg-amber-400", "bg-cyan-400", "bg-violet-400"];

function pctCls(v?: number | null): string {
  if (v == null) return "text-slate-500";
  if (v > 0) return "text-emerald-300";
  if (v < 0) return "text-rose-300";
  return "text-slate-300";
}

function fmtPct(v?: number | null, digits = 1): string {
  if (v == null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

function fmtTimeShort(iso?: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function statusBadgeCls(status: string): string {
  if (status === "Performing") return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (status === "Watch / Stress") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  return "bg-amber-500/15 border-amber-500/40 text-amber-300";
}

interface HintCopy {
  title: string;
  summary: string;
  ideal?: string;
  why?: string;
}

const KPI_HINTS: Record<string, HintCopy> = {
  "Tracked Deals": {
    title: "Tracked Landmark Facilities",
    summary: "Total face value of major disclosed 2024–2026 AI private-credit loans, DDTLs, revolvers, and data-center JVs curated in this ledger.",
    why: "Shows where capital is actually flowing across software (ARR), GPU clusters, and real-asset JVs.",
  },
  "Live SOFR": {
    title: "SOFR Overnight Rate",
    summary: "Secured Overnight Financing Rate — the benchmark floating interest rate nearly all private-credit loans price off.",
    ideal: "Lower SOFR reduces floating-rate interest burden on leveraged AI borrowers.",
    why: "All-in loan yield = SOFR + Spread. At 4.20% SOFR, a +450 bps Databricks loan costs ~8.70%.",
  },
  "US HY OAS": {
    title: "US High Yield OAS (ICE BofA)",
    summary: "Extra yield bond investors demand over Treasuries to hold sub-investment-grade corporate debt.",
    ideal: "< 3.75% = wide-open credit; > 5.00% = tightening stress.",
    why: "Public HY spreads lead private-credit refinancing risk.",
  },
  "BDC Med P/NAV": {
    title: "Public BDC Median Price / NAV",
    summary: "Share price divided by reported Net Asset Value across 6 major private-credit lenders (BIZD, ARCC, OBDC, BXSL, HTGC, FSK).",
    ideal: "≥ 0.96x = healthy near-par confidence; < 0.88x = market pricing cautious loan marks.",
    why: "Because private loans don't trade every minute, BDC stock discounts act as the live canary.",
  },
  "SEC 10-Q/10-K": {
    title: "Live SEC Filing Mentions",
    summary: "Count of SEC 10-Q and 10-K filings mentioning tracked AI borrowers inside BDC/fund Schedules of Investments since July 2025.",
    why: "Confirms which private companies are held inside publicly audited credit portfolios.",
  },
};

const PILLAR_HINTS: Record<string, HintCopy> = {
  macro_fuel: {
    title: "Macro Credit Fuel (35% wt)",
    summary: "Measures how cheap and accessible corporate borrowing is using SOFR, HY/BBB spreads, and Fed SLOOS bank lending standards.",
    ideal: "HY OAS < 3.75%, BBB OAS < 1.30%, SLOOS ≤ +5%.",
    why: "Tight public spreads keep refinancing and ABS markets wide open.",
  },
  lender_health: {
    title: "Lender & BDC Health (35% wt)",
    summary: "Tracks whether public private-credit managers (BX, OWL, APO, ARES, KKR, CG) and BDCs are outperforming SPY and holding book value.",
    ideal: "BDC P/NAV ≥ 0.95x and lenders keeping pace with SPY.",
    why: "When lenders sell off sharply below NAV, underwriting standards tighten rapidly.",
  },
  borrower_stress: {
    title: "Borrower & Structure Health (30% wt)",
    summary: "Tracks public AI infra/neocloud equity drawdowns, SEC filing transparency, and the share of Watch/Stress deals in the ledger.",
    ideal: "Shallow drawdowns (> -20%) and active audited SEC disclosure breadth.",
    why: "Deep equity drawdowns shrink the junior cushion protecting senior debt holders.",
  },
};

const SPARK_HINTS: Record<string, HintCopy> = {
  "SOFR Overnight": KPI_HINTS["Live SOFR"],
  "US HY OAS Spread": KPI_HINTS["US HY OAS"],
  "BBB Corp OAS": {
    title: "BBB Investment-Grade OAS",
    summary: "Lowest investment-grade corporate credit spread — benchmark for hyperscaler and data-center JV bond financing.",
    ideal: "< 1.35% signals easy IG funding for Oracle/Meta-grade campuses.",
  },
  "SLOOS Tightening": {
    title: "Fed SLOOS Bank Tightening",
    summary: "Net % of senior U.S. loan officers tightening C&I lending standards (quarterly Fed survey).",
    ideal: "Near 0% or negative = banks willing to lend; > +20% = credit crunch territory.",
    why: "When banks pull back, private credit fills the gap at wider spreads.",
  },
};

const CreditSpark: React.FC<{
  title: string;
  data: Array<{ date: string; value: number }>;
  color: string;
  suffix?: string;
  latest?: number;
  hint?: HintCopy;
}> = ({ title, data, color, suffix = "%", latest, hint }) => {
  if (!data || data.length < 2) return null;
  const shown = latest ?? data[data.length - 1].value;
  return (
    <div className="rounded-lg border border-slate-800/80 bg-[#080e1c] p-2.5 space-y-1">
      <div className="flex items-center justify-between gap-2 text-[11px]">
        {hint ? (
          <InfoTooltip title={hint.title} summary={hint.summary} ideal={hint.ideal} why={hint.why}>
            <span className="text-slate-400 font-semibold truncate">{title}</span>
          </InfoTooltip>
        ) : (
          <span className="text-slate-400 font-semibold truncate">{title}</span>
        )}
        <span className="font-mono font-bold text-slate-100 tabular-nums shrink-0">
          {shown.toFixed(2)}
          {suffix}
        </span>
      </div>
      <div className="h-14 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 2, right: 2, left: 2, bottom: 0 }}>
            <XAxis dataKey="date" hide />
            <YAxis domain={["dataMin", "dataMax"]} hide />
            <Tooltip
              contentStyle={{
                background: "#0b1220",
                border: "1px solid #334155",
                borderRadius: 8,
                fontSize: 11,
                padding: "4px 8px",
              }}
              labelStyle={{ color: "#94a3b8" }}
              formatter={(v: unknown) => [`${Number(v).toFixed(2)}${suffix}`, title]}
            />
            <Area
              type="monotone"
              dataKey="value"
              stroke={color}
              strokeWidth={1.8}
              fill={color}
              fillOpacity={0.14}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};

export const AiCreditTab: React.FC<{ onNavigateHash?: (hash: string) => void }> = ({
  onNavigateHash,
}) => {
  const [data, setData] = useState<AiCreditResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [bucketFilter, setBucketFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [dealQuery, setDealQuery] = useState("");
  const [expandedDealId, setExpandedDealId] = useState<string | null>("databricks-2025-package");
  const [canaryTab, setCanaryTab] = useState<CanaryTab>("bdcs");
  const [primerOpen, setPrimerOpen] = useState(true);
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  const [wireFilter, setWireFilter] = useState<WireFilter>("all");
  const [markBorrowerFilter, setMarkBorrowerFilter] = useState<string>("all");
  const [selectedBorrowerSlug, setSelectedBorrowerSlug] = useState<string | null>(null);
  const [trackOpen, setTrackOpen] = useState(false);
  const [trackQuery, setTrackQuery] = useState("");
  const [trackTicker, setTrackTicker] = useState("");
  const [trackBucket, setTrackBucket] = useState("gpu_neocloud");
  const [probeLoading, setProbeLoading] = useState(false);
  const [probeError, setProbeError] = useState<string | null>(null);
  const [probeResult, setProbeResult] = useState<AiCreditBorrowerProbeResponse | null>(null);
  const [promoSizeB, setPromoSizeB] = useState("");
  const [promoStructure, setPromoStructure] = useState("GPU-Backed / DDTL");
  const [mutatingEntrant, setMutatingEntrant] = useState<string | null>(null);
  const [emergingOpen, setEmergingOpen] = useState(true);

  const loadData = useCallback(async (forceRefresh = false) => {
    if (forceRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getAiCredit(forceRefresh);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI Private Credit Monitor");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  const jumpStock = useCallback(
    (symbol?: string | null) => {
      if (!symbol) return;
      const hash = `#/stocks/${encodeURIComponent(symbol)}`;
      if (onNavigateHash) onNavigateHash(hash);
      else window.location.hash = hash;
    },
    [onNavigateHash]
  );

  const filteredDeals = useMemo<AiCreditDeal[]>(() => {
    const list = data?.deals ?? [];
    const q = dealQuery.trim().toLowerCase();
    return list.filter((d) => {
      if (bucketFilter !== "all" && d.bucket !== bucketFilter) return false;
      if (statusFilter !== "all" && d.status !== statusFilter) return false;
      if (q) {
        const hay = `${d.borrower} ${d.bucket_label} ${d.structure} ${d.collateral} ${d.lead_lenders.join(" ")} ${d.pricing_label}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [data, bucketFilter, statusFilter, dealQuery]);

  const totalEdgarHits = useMemo(
    () => (data?.edgar_filings ?? []).reduce((sum, b) => sum + (b.total_filings || 0), 0),
    [data]
  );

  const filteredWire = useMemo(() => {
    const list = data?.deal_wire ?? [];
    if (wireFilter === "all") return list;
    return list.filter((w) => w.tag === wireFilter);
  }, [data, wireFilter]);

  const markBorrowers = useMemo(() => {
    const uniq = new Set<string>();
    for (const m of data?.bdc_marks ?? []) uniq.add(m.borrower);
    return Array.from(uniq);
  }, [data]);

  const filteredMarks = useMemo(() => {
    const list = data?.bdc_marks ?? [];
    if (markBorrowerFilter === "all") return list;
    return list.filter((m) => m.borrower === markBorrowerFilter);
  }, [data, markBorrowerFilter]);

  const slugByName = useMemo(() => {
    const map: Record<string, string> = {};
    for (const b of data?.borrower_directory ?? []) {
      map[b.name.toLowerCase()] = b.slug;
      map[b.name.split(" ")[0].toLowerCase()] = b.slug;
    }
    map["vantage data centers"] = "vantage";
    map["applied digital"] = "applied-digital";
    map["scale ai"] = "scale-ai";
    map["lambda labs"] = "lambda";
    map["crusoe energy"] = "crusoe";
    map["xai (spacex subsidiary)"] = "xai";
    return map;
  }, [data]);

  const runProbe = useCallback(async () => {
    const q = trackQuery.trim();
    if (q.length < 2) {
      setProbeError("Enter at least 2 characters.");
      return;
    }
    setProbeLoading(true);
    setProbeError(null);
    setProbeResult(null);
    try {
      const res = await api.probeAiCreditBorrower({
        query: q,
        ticker: trackTicker.trim() || undefined,
        bucket: trackBucket || undefined,
      });
      setProbeResult(res);
      setPromoSizeB(res.detected_amount_b != null ? String(res.detected_amount_b) : "");
      setPromoStructure(
        res.bucket === "arr_software"
          ? "ARR Term Loan"
          : res.bucket === "dc_infra_jv"
          ? "Infra JV / ABS"
          : "GPU-Backed / DDTL"
      );
    } catch (err) {
      setProbeError(err instanceof Error ? err.message : "Live probe failed");
    } finally {
      setProbeLoading(false);
    }
  }, [trackQuery, trackTicker, trackBucket]);

  const handleSaveProbed = useCallback(async () => {
    if (!probeResult) return;
    setMutatingEntrant(probeResult.slug);
    setProbeError(null);
    try {
      const parsedSize = promoSizeB.trim() ? Number(promoSizeB) : null;
      await api.promoteAiCreditEntrant({
        name: probeResult.name,
        slug: probeResult.slug,
        ticker: probeResult.ticker,
        cik: probeResult.cik,
        bucket: probeResult.bucket,
        facility_size_b: parsedSize != null && Number.isFinite(parsedSize) && parsedSize > 0 ? parsedSize : null,
        structure: promoStructure,
        lenders: probeResult.detected_lenders,
        is_rumor_only: probeResult.is_rumor_only,
        headline: probeResult.headlines[0]?.title,
        source_url: probeResult.headlines[0]?.url,
      });
      await loadData(false);
      setSelectedBorrowerSlug(probeResult.slug);
      setProbeResult(null);
      setTrackQuery("");
      setTrackTicker("");
      setTrackOpen(false);
    } catch (err) {
      setProbeError(err instanceof Error ? err.message : "Failed to save borrower");
    } finally {
      setMutatingEntrant(null);
    }
  }, [probeResult, promoSizeB, promoStructure, loadData]);

  const handlePromoteEmerging = useCallback(
    async (e: AiCreditEmergingEntrant) => {
      setMutatingEntrant(e.slug);
      try {
        await api.promoteAiCreditEntrant({
          name: e.name,
          slug: e.slug,
          ticker: e.ticker,
          bucket: e.bucket,
          facility_size_b: e.detected_amount_b,
          lenders: e.detected_lenders,
          is_rumor_only: e.is_rumor_only,
          headline: e.headline,
          source_url: e.url,
        });
        await loadData(false);
      } finally {
        setMutatingEntrant(null);
      }
    },
    [loadData]
  );

  const handleDismissEmerging = useCallback(
    async (slug: string) => {
      setMutatingEntrant(slug);
      try {
        await api.dismissAiCreditEntrant(slug);
        await loadData(false);
      } finally {
        setMutatingEntrant(null);
      }
    },
    [loadData]
  );

  if (loading && !data) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-8 flex items-center justify-center gap-2.5 text-xs text-slate-300">
        <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
        Loading AI Private Credit Monitor (FRED spreads, BDCs &amp; live SEC EDGAR 10-Q filings)...
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 flex items-center justify-between gap-3 text-xs text-rose-200">
        <span>{error}</span>
        <button
          type="button"
          onClick={() => void loadData(true)}
          className="px-2.5 py-1 rounded bg-rose-500/20 border border-rose-500/40 text-rose-100 font-semibold"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  const toneCls =
    data.tone === "bullish"
      ? {
          card: "bg-emerald-500/[0.06] border-emerald-500/35",
          badge: "bg-emerald-500/15 border-emerald-500/45 text-emerald-300",
          icon: <TrendingUp className="w-5 h-5 text-emerald-300 shrink-0 mt-0.5" />,
        }
      : data.tone === "bearish"
      ? {
          card: "bg-rose-500/[0.06] border-rose-500/35",
          badge: "bg-rose-500/15 border-rose-500/45 text-rose-300",
          icon: <TrendingDown className="w-5 h-5 text-rose-300 shrink-0 mt-0.5" />,
        }
      : {
          card: "bg-amber-500/[0.06] border-amber-500/35",
          badge: "bg-amber-500/15 border-amber-500/45 text-amber-300",
          icon: <Activity className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />,
        };

  const sofr = data.fred.SOFR?.latest_value;
  const hyOas = data.fred.BAMLH0A0HYM2?.latest_value;
  const bdcPnav = data.baskets.bdcs?.median_price_to_nav;
  const activeCanaries =
    canaryTab === "bdcs"
      ? data.baskets.bdcs?.tickers ?? []
      : canaryTab === "lenders"
      ? data.baskets.lenders?.tickers ?? []
      : data.baskets.borrowers?.tickers ?? [];

  return (
    <div className="space-y-4">
      {/* 1. Credit Regime & Live KPI Strip */}
      <div className={`rounded-xl border p-4 space-y-3 ${toneCls.card}`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0 flex-1">
            {toneCls.icon}
            <div className="min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <InfoTooltip
                  title="AI Private Credit Score"
                  summary="Composite 0–100 health gauge combining Macro Credit Fuel (35% — SOFR, HY/BBB OAS, SLOOS), Lender & BDC Health (35% — Alt-Manager/BDC returns & P/NAV), and Borrower & Structure Stress (30%)."
                  ideal="≥ 62 = Abundant Fuel; 42–61 = Selective / Bifurcated; < 42 = Credit Treadmill Stress."
                  why="Reveals whether private credit is amplifying the AI buildout or tightening refinancing conditions behind the scenes."
                  showIcon
                >
                  <span className="text-sm font-black uppercase tracking-wider text-slate-100">
                    AI Private Credit Score
                  </span>
                </InfoTooltip>
                <span className={`px-2.5 py-0.5 rounded-full border text-xs font-bold ${toneCls.badge}`}>
                  {data.regime}
                </span>
                <span className="text-[10.5px] text-slate-400 tabular-nums">
                  {fmtTimeShort(data.generated_at)}
                </span>
              </div>
              <p className="text-xs text-slate-200 leading-relaxed max-w-3xl">{data.verdict}</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <div className="text-right">
              <div className="text-2xl font-black tabular-nums text-slate-100 leading-none">
                {data.composite_score.toFixed(1)}
                <span className="text-xs text-slate-400 font-semibold">/100</span>
              </div>
              <div className="text-[10px] text-slate-400 uppercase tracking-wide">Regime Gauge</div>
            </div>
            <button
              type="button"
              onClick={() => void loadData(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold disabled:opacity-50 transition"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {refreshing ? "Refreshing..." : "Refresh"}
            </button>
          </div>
        </div>

        {/* Compact Live KPI Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 pt-1">
          {[
            { label: "Tracked Deals", val: `$${data.volume_summary.total_tracked_b.toFixed(1)}B`, sub: `${data.volume_summary.deal_count} landmark facilities` },
            { label: "Live SOFR", val: sofr != null ? `${sofr.toFixed(2)}%` : "—", sub: "Base floating rate" },
            { label: "US HY OAS", val: hyOas != null ? `${hyOas.toFixed(2)}%` : "—", sub: "Public credit spread" },
            { label: "BDC Med P/NAV", val: bdcPnav != null ? `${bdcPnav.toFixed(2)}x` : "—", sub: "≥0.95x near par" },
            { label: "SEC 10-Q/10-K", val: String(totalEdgarHits), sub: "AI borrower mentions" },
          ].map((k) => {
            const kh = KPI_HINTS[k.label];
            return (
              <div key={k.label} className="rounded-lg border border-slate-800/80 bg-[#080e1c]/90 px-2.5 py-2">
                {kh ? (
                  <InfoTooltip title={kh.title} summary={kh.summary} ideal={kh.ideal} why={kh.why} showIcon>
                    <span className="text-[10px] uppercase tracking-wide text-slate-400">{k.label}</span>
                  </InfoTooltip>
                ) : (
                  <div className="text-[10px] uppercase tracking-wide text-slate-400">{k.label}</div>
                )}
                <div className="text-sm font-black text-slate-100 tabular-nums">{k.val}</div>
                <div className="text-[10px] text-slate-500 truncate">{k.sub}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2. 60-Second Primer: The 3 Active AI Credit Buckets */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Landmark className="w-4 h-4 text-cyan-300 shrink-0" />
            <span className="text-xs font-bold uppercase tracking-wider text-slate-100">
              Where Private Credit Is Active (3 Distinct Risk Buckets)
            </span>
          </div>
          <button
            type="button"
            onClick={() => setPrimerOpen((v) => !v)}
            className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:text-cyan-200 font-semibold shrink-0"
          >
            {primerOpen ? "Hide Primer" : "Show Primer"}
            {primerOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        </div>

        {primerOpen && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
            {data.volume_summary.buckets.map((bk) => {
              const st = BUCKET_STYLES[bk.id] || BUCKET_STYLES.arr_software;
              const isSelected = bucketFilter === bk.id;
              return (
                <button
                  key={bk.id}
                  type="button"
                  onClick={() => setBucketFilter(isSelected ? "all" : bk.id)}
                  className={`text-left rounded-xl border p-3 bg-[#091122]/90 space-y-2 transition hover:brightness-110 ${
                    isSelected ? `${st.border} ring-1 ring-cyan-400/40` : "border-slate-800/90"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {st.icon}
                      <span className="text-xs font-bold text-slate-100 truncate">{bk.label}</span>
                    </div>
                    <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold tabular-nums shrink-0 ${st.badge}`}>
                      ${bk.volume_b.toFixed(1)}B · {bk.share_pct}%
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div className={`h-full ${st.bar}`} style={{ width: `${Math.min(100, bk.share_pct)}%` }} />
                  </div>
                  <div className="text-[11px] text-slate-300 leading-snug">{bk.collateral_summary}</div>
                  <div className="text-[10.5px] text-slate-400 leading-snug">
                    <span className="text-amber-300 font-semibold">Risk:</span> {bk.key_risk}
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-1 border-t border-slate-800/80 text-[10px]">
                    <span className="font-mono text-slate-300">{bk.typical_spread}</span>
                    <span className="text-cyan-300 font-semibold">
                      {isSelected ? "Showing · Clear" : `Filter ${bk.deal_count} deals →`}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* 3. 3-Pillar Health Cards + Signal Flags */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        {data.pillars.map((p) => {
          const ph = PILLAR_HINTS[p.id];
          return (
            <div key={p.id} className="rounded-xl border border-slate-800 bg-[#091122]/90 p-3.5 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  {ph ? (
                    <InfoTooltip title={ph.title} summary={ph.summary} ideal={ph.ideal} why={ph.why} showIcon>
                      <span className="text-xs font-bold text-slate-100">{p.title}</span>
                    </InfoTooltip>
                  ) : (
                    <div className="text-xs font-bold text-slate-100">{p.title}</div>
                  )}
                  <div className="text-[10.5px] text-slate-400 truncate">
                    {p.subtitle} · {p.weight_pct}% wt
                  </div>
                </div>
                <div className="text-lg font-black tabular-nums text-cyan-300 leading-none">
                  {p.score.toFixed(0)}
                </div>
              </div>
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className={`h-full ${
                    p.score >= 62 ? "bg-emerald-400" : p.score >= 42 ? "bg-amber-400" : "bg-rose-400"
                  }`}
                  style={{ width: `${Math.min(100, Math.max(0, p.score))}%` }}
                />
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {p.metrics.map((m) => (
                  <div key={m.label} className="rounded-lg border border-slate-800/80 bg-[#080e1c] px-2 py-1.5">
                    <div className="text-[9.5px] text-slate-400 truncate">{m.label}</div>
                    <div className="text-xs font-bold text-slate-100 tabular-nums">{m.value}</div>
                    {m.delta && <div className="text-[9.5px] text-slate-500 truncate">{m.delta}</div>}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>

      {/* Signal Strip */}
      {data.signals.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
          {data.signals.map((s) => (
            <div
              key={s.id}
              className={`rounded-lg border px-3 py-2 flex items-start gap-2 ${
                s.kind === "bullish"
                  ? "bg-emerald-500/[0.06] border-emerald-500/35"
                  : s.kind === "bearish"
                  ? "bg-rose-500/[0.06] border-rose-500/35"
                  : "bg-amber-500/[0.06] border-amber-500/35"
              }`}
            >
              {s.kind === "bullish" ? (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300 shrink-0 mt-0.5" />
              ) : (
                <AlertTriangle
                  className={`w-3.5 h-3.5 shrink-0 mt-0.5 ${
                    s.kind === "bearish" ? "text-rose-300" : "text-amber-300"
                  }`}
                />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold text-slate-100 truncate">{s.title}</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-950/70 border border-slate-700/80 text-[9.5px] font-mono text-slate-200 shrink-0">
                    {s.metric_badge}
                  </span>
                </div>
                <p className="text-[10.5px] text-slate-400 leading-snug mt-0.5">{s.detail}</p>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* FRED Credit Sparklines */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
        {data.fred.SOFR && (
          <CreditSpark title="SOFR Overnight" data={data.fred.SOFR.history} color="#22d3ee" latest={data.fred.SOFR.latest_value} hint={SPARK_HINTS["SOFR Overnight"]} />
        )}
        {data.fred.BAMLH0A0HYM2 && (
          <CreditSpark title="US HY OAS Spread" data={data.fred.BAMLH0A0HYM2.history} color="#f59e0b" latest={data.fred.BAMLH0A0HYM2.latest_value} hint={SPARK_HINTS["US HY OAS Spread"]} />
        )}
        {data.fred.BAMLC0A4CBBB && (
          <CreditSpark title="BBB Corp OAS" data={data.fred.BAMLC0A4CBBB.history} color="#34d399" latest={data.fred.BAMLC0A4CBBB.latest_value} hint={SPARK_HINTS["BBB Corp OAS"]} />
        )}
        {data.fred.DRTSCILM && (
          <CreditSpark title="SLOOS Tightening" data={data.fred.DRTSCILM.history} color="#a78bfa" latest={data.fred.DRTSCILM.latest_value} hint={SPARK_HINTS["SLOOS Tightening"]} />
        )}
      </div>

      {/* 4. Who's Writing the Checks: Structure Bar + Lender Syndicate Matrix */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Who&apos;s Writing the Checks (Lender Syndicate &amp; Structure Mix)
          </div>
          <span className="text-[10.5px] text-slate-400">
            Syndicate participation counts overlap when multiple lenders co-anchor one deal
          </span>
        </div>

        {/* Structure Segmented Bar */}
        <div className="space-y-1.5">
          <div className="h-3 rounded-full overflow-hidden flex bg-slate-800">
            {data.volume_summary.structures.map((st, idx) => (
              <div
                key={st.structure}
                className={STRUCT_COLORS[idx % STRUCT_COLORS.length]}
                style={{ width: `${st.share_pct}%` }}
                title={`${st.structure}: $${st.volume_b}B (${st.share_pct}%)`}
              />
            ))}
          </div>
          <div className="flex flex-wrap gap-3 text-[10.5px] text-slate-300">
            {data.volume_summary.structures.map((st, idx) => (
              <span key={st.structure} className="inline-flex items-center gap-1.5">
                <span className={`w-2 h-2 rounded-full ${STRUCT_COLORS[idx % STRUCT_COLORS.length]}`} />
                <span className="font-semibold text-slate-200">{st.structure}</span>
                <span className="tabular-nums text-slate-400">
                  ${st.volume_b.toFixed(1)}B ({st.share_pct}%)
                </span>
              </span>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wide text-slate-400 text-left">
                <th className="py-1.5 pr-3">Lender / Arranger</th>
                <th className="py-1.5 px-2 text-right">Deals</th>
                <th className="py-1.5 px-2 text-right">Participated</th>
                <th className="py-1.5 px-2">Primary Focus</th>
                <th className="py-1.5 px-2 text-right">Public 3M</th>
                <th className="py-1.5 pl-3 hidden md:table-cell">Role in AI Credit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {data.lender_matrix.map((row) => (
                <tr key={row.name} className="hover:bg-slate-800/35">
                  <td className="py-2 pr-3 font-semibold text-slate-100 whitespace-nowrap">
                    {row.name}
                    {row.ticker && (
                      <button
                        type="button"
                        onClick={() => jumpStock(row.ticker)}
                        className="ml-1.5 px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-mono text-cyan-300 hover:bg-cyan-500/25"
                      >
                        {row.ticker}
                      </button>
                    )}
                  </td>
                  <td className="py-2 px-2 text-right tabular-nums text-slate-300">{row.deal_count}</td>
                  <td className="py-2 px-2 text-right tabular-nums font-mono text-slate-100">
                    ${row.participated_volume_b.toFixed(1)}B
                  </td>
                  <td className="py-2 px-2 text-slate-300 whitespace-nowrap">{row.primary_bucket}</td>
                  <td className={`py-2 px-2 text-right tabular-nums font-mono ${pctCls(row.ret_3m_pct)}`}>
                    {row.ticker ? fmtPct(row.ret_3m_pct) : "Private"}
                  </td>
                  <td className="py-2 pl-3 text-[11px] text-slate-400 hidden md:table-cell">{row.role_note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 4b. Inspect Company (Mini Stock Detail Picker) */}
      {(data.borrower_directory?.length ?? 0) > 0 && (
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/[0.04] p-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <InfoTooltip
              title="Borrower Mini Stock Detail"
              summary="Click any private or public AI borrower to inspect ownership (cap table + SEC Form D SPVs), valuation progression, revenue/ARR, live SEC XBRL quarterly income statements (for public names), and audited BDC 10-Q marks."
              showIcon
            >
              <span className="text-[11px] font-bold uppercase tracking-wider text-cyan-200">
                Inspect Company — Mini Stock Detail (Ownership, Valuation &amp; Financials)
              </span>
            </InfoTooltip>
            <div className="flex flex-wrap items-center gap-2">
              <InfoTooltip
                title="3-Part Institutional Entrant Gate"
                summary={data.gate_policy?.rule_summary || "≥$500M GPU/Infra or ≥$250M ARR software · Tier-1 lender or SEC 10-Q/10-K holding · Closed vs. Pipeline/Rumored separation."}
                showIcon
              >
                <span className="px-2 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-[10px] font-semibold text-slate-300">
                  Gate Bar: ≥$500M / $250M ARR
                </span>
              </InfoTooltip>
              <button
                type="button"
                onClick={() => setTrackOpen((v) => !v)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/50 text-cyan-200 text-[10.5px] font-bold transition"
              >
                <Plus className="w-3 h-3" />
                Track Borrower
              </button>
            </div>
          </div>

          {trackOpen && (
            <div className="rounded-xl border border-cyan-500/35 bg-[#080e1c] p-3 space-y-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={trackQuery}
                  onChange={(e) => setTrackQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void runProbe();
                  }}
                  placeholder="Company name (e.g. Nebius, Cohere, Nscale, Switch)..."
                  className="flex-1 min-w-[200px] px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/60"
                />
                <input
                  type="text"
                  value={trackTicker}
                  onChange={(e) => setTrackTicker(e.target.value.toUpperCase())}
                  placeholder="Ticker (opt)"
                  className="w-24 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/60"
                />
                <select
                  value={trackBucket}
                  onChange={(e) => setTrackBucket(e.target.value)}
                  className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-200"
                >
                  <option value="gpu_neocloud">GPU Neocloud</option>
                  <option value="arr_software">ARR Software</option>
                  <option value="dc_infra_jv">Data Center JV</option>
                </select>
                <button
                  type="button"
                  onClick={() => void runProbe()}
                  disabled={probeLoading}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/50 text-cyan-100 text-xs font-bold disabled:opacity-50"
                >
                  {probeLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
                  Probe Live
                </button>
              </div>

              {probeError && (
                <div className="text-[11px] text-rose-300 bg-rose-500/10 border border-rose-500/35 rounded-lg px-2.5 py-1.5">
                  {probeError}
                </div>
              )}

              {probeResult && (
                <div className="rounded-lg border border-slate-700/80 bg-[#0b1324] p-3 space-y-2.5 text-[11px]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-black text-slate-100">{probeResult.name}</span>
                      {probeResult.ticker && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono text-[10px] text-cyan-300">
                          {probeResult.ticker}
                        </span>
                      )}
                      <span
                        className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${
                          probeResult.gate.stage === "Active Eligible"
                            ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-300"
                            : probeResult.gate.stage === "Pipeline / Rumored"
                            ? "bg-amber-500/15 border-amber-500/45 text-amber-300"
                            : "bg-slate-800 border-slate-700 text-slate-300"
                        }`}
                      >
                        {probeResult.gate.stage}
                      </span>
                    </div>
                    <span className="text-[10px] text-slate-400">
                      10-Q/10-K: <b className="text-slate-200">{probeResult.sec_10q_count}</b> · Form D: <b className="text-slate-200">{probeResult.form_d_count}</b>
                      {probeResult.xbrl.quarters.length > 0 && ` · XBRL: ${probeResult.xbrl.quarters.length} qtrs`}
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-2 text-[10.5px]">
                    {[
                      ["Size Floor", probeResult.gate.checks.size_ok],
                      ["Tier-1 Lender / 10-Q", probeResult.gate.checks.lender_ok],
                      ["Closed (Non-Rumor)", probeResult.gate.checks.closed_ok],
                    ].map(([lbl, ok]) => (
                      <span
                        key={String(lbl)}
                        className={`px-2 py-0.5 rounded border font-semibold ${
                          ok
                            ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-300"
                            : "bg-rose-500/10 border-rose-500/35 text-rose-300"
                        }`}
                      >
                        {ok ? "✓" : "✗"} {String(lbl)}
                      </span>
                    ))}
                  </div>

                  <ul className="text-[10.5px] text-slate-400 list-disc pl-4 space-y-0.5">
                    {probeResult.gate.reasons.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>

                  {probeResult.headlines.length > 0 && (
                    <div className="space-y-1">
                      {probeResult.headlines.slice(0, 3).map((h) => (
                        <a
                          key={h.id}
                          href={h.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center justify-between gap-2 text-[10.5px] text-slate-200 hover:text-cyan-200"
                        >
                          <span className="truncate">{h.title}</span>
                          <span className="text-slate-500 font-mono shrink-0">{h.published_date}</span>
                        </a>
                      ))}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800">
                    <input
                      type="number"
                      step="0.1"
                      min="0"
                      value={promoSizeB}
                      onChange={(e) => setPromoSizeB(e.target.value)}
                      placeholder="Facility $B (opt)"
                      className="w-32 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-slate-100"
                    />
                    <select
                      value={promoStructure}
                      onChange={(e) => setPromoStructure(e.target.value)}
                      className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-xs text-slate-200"
                    >
                      <option value="GPU-Backed / DDTL">GPU-Backed / DDTL</option>
                      <option value="ARR Term Loan">ARR Term Loan</option>
                      <option value="Infra JV / ABS">Infra JV / ABS</option>
                      <option value="Bank Revolver">Bank Revolver</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => void handleSaveProbed()}
                      disabled={mutatingEntrant === probeResult.slug || probeResult.already_tracked}
                      className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/50 text-emerald-200 text-xs font-bold disabled:opacity-50"
                    >
                      {probeResult.already_tracked ? "Already Tracked" : mutatingEntrant === probeResult.slug ? "Saving..." : "Save & Track"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="flex flex-wrap gap-1.5">
            {data.borrower_directory?.map((b) => (
              <button
                key={b.slug}
                type="button"
                onClick={() => setSelectedBorrowerSlug(b.slug)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#080e1c] hover:bg-cyan-500/15 border border-slate-700/80 hover:border-cyan-500/50 text-[11px] text-slate-100 transition"
              >
                {b.is_custom && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" title="Custom tracked borrower" />}
                <span className="font-semibold">{b.name}</span>
                <span className="text-[9.5px] font-mono text-cyan-300">
                  {b.ticker
                    ? b.ticker
                    : b.latest_valuation_b != null
                    ? `$${b.latest_valuation_b >= 1000 ? `${(b.latest_valuation_b / 1000).toFixed(1)}T` : `${Math.round(b.latest_valuation_b)}B`}`
                    : "Dossier"}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 5. Who & What Is Getting Funded (Filterable Deal Ledger) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-slate-100">
              AI Private Credit Deal Ledger ({filteredDeals.length} of {data.deals.length})
            </div>
            <div className="text-[10.5px] text-slate-400">
              Click any facility to see collateral, plain-English mechanics, key risk &amp; source receipt
            </div>
          </div>

          <div className="relative w-full sm:w-56">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={dealQuery}
              onChange={(e) => setDealQuery(e.target.value)}
              placeholder="Filter borrower or lender..."
              className="w-full pl-8 pr-2.5 py-1 rounded-lg bg-[#080e1c] border border-slate-700/80 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/60"
            />
          </div>
        </div>

        {/* Filter Pills */}
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            ["all", "All Buckets"],
            ["arr_software", "ARR Software"],
            ["gpu_neocloud", "GPU Neocloud"],
            ["dc_infra_jv", "Data Center JV"],
          ].map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setBucketFilter(id)}
              className={`px-2 py-0.5 rounded-full border text-[10.5px] font-semibold transition ${
                bucketFilter === id
                  ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                  : "bg-[#080e1c] border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
          <span className="text-slate-700 mx-0.5">|</span>
          {(["all", "Performing", "Bifurcated", "Watch / Stress"] as StatusFilter[]).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`px-2 py-0.5 rounded-full border text-[10.5px] font-semibold transition ${
                statusFilter === st
                  ? "bg-amber-500/20 border-amber-500/50 text-amber-200"
                  : "bg-[#080e1c] border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {st === "all" ? "All Status" : st}
            </button>
          ))}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wide text-slate-400 text-left">
                <th className="py-1.5 pr-3">Borrower</th>
                <th className="py-1.5 px-2">Bucket</th>
                <th className="py-1.5 px-2 hidden sm:table-cell">Structure</th>
                <th className="py-1.5 px-2 text-right">Size</th>
                <th className="py-1.5 px-2">Pricing / Est. Yield</th>
                <th className="py-1.5 px-2 hidden lg:table-cell">Lead Lenders</th>
                <th className="py-1.5 pl-2 text-right">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {filteredDeals.map((d) => {
                const isOpen = expandedDealId === d.id;
                const bSt = BUCKET_STYLES[d.bucket] || BUCKET_STYLES.arr_software;
                return (
                  <React.Fragment key={d.id}>
                    <tr
                      onClick={() => setExpandedDealId(isOpen ? null : d.id)}
                      className="cursor-pointer hover:bg-slate-800/40 transition"
                    >
                      <td className="py-2 pr-3 font-semibold text-slate-100 whitespace-nowrap">
                        <span className="inline-flex items-center gap-1.5">
                          {isOpen ? (
                            <ChevronUp className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
                          ) : (
                            <ChevronDown className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                          )}
                          <span>{d.borrower}</span>
                          {d.ticker && (
                            <span className="px-1 py-0.5 rounded bg-slate-800 border border-slate-700 text-[9px] font-mono text-cyan-300">
                              {d.ticker}
                            </span>
                          )}
                          {(d.borrower_slug || slugByName[d.borrower.toLowerCase()]) && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setSelectedBorrowerSlug(d.borrower_slug || slugByName[d.borrower.toLowerCase()] || null);
                              }}
                              className="px-1.5 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-[9px] font-semibold text-cyan-200"
                            >
                              Profile
                            </button>
                          )}
                        </span>
                      </td>
                      <td className="py-2 px-2 whitespace-nowrap">
                        <span className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${bSt.badge}`}>
                          {d.bucket_label}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-slate-300 hidden sm:table-cell whitespace-nowrap">
                        {d.structure}
                      </td>
                      <td className="py-2 px-2 text-right font-mono font-bold text-slate-100 tabular-nums whitespace-nowrap">
                        ${d.size_b.toFixed(2)}B
                      </td>
                      <td className="py-2 px-2 whitespace-nowrap">
                        <div className="font-mono text-[11px] text-slate-200">{d.pricing_label}</div>
                        {d.est_all_in_yield_pct != null && (
                          <div className="text-[10px] text-cyan-300 tabular-nums">
                            ~{d.est_all_in_yield_pct.toFixed(2)}% all-in @ live SOFR
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-2 text-[11px] text-slate-400 hidden lg:table-cell">
                        {d.lead_lenders.join(", ")}
                      </td>
                      <td className="py-2 pl-2 text-right whitespace-nowrap">
                        <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${statusBadgeCls(d.status)}`}>
                          {d.status}
                        </span>
                      </td>
                    </tr>
                    {isOpen && (
                      <tr className="bg-[#080e1c]/95">
                        <td colSpan={7} className="px-4 py-3">
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-[11px] leading-relaxed">
                            <div className="space-y-1">
                              <div>
                                <span className="text-slate-400 font-semibold">Date &amp; Maturity:</span>{" "}
                                <span className="text-slate-200">{d.date} → {d.maturity}</span>
                              </div>
                              <div>
                                <span className="text-slate-400 font-semibold">Collateral:</span>{" "}
                                <span className="text-slate-200">{d.collateral}</span>
                              </div>
                              <div>
                                <span className="text-slate-400 font-semibold">Purpose:</span>{" "}
                                <span className="text-slate-300">{d.purpose}</span>
                              </div>
                            </div>
                            <div className="space-y-1">
                              <div className="text-cyan-300 font-semibold uppercase text-[10px] tracking-wide">
                                How This Deal Works
                              </div>
                              <p className="text-slate-200">{d.how_it_works}</p>
                            </div>
                            <div className="space-y-1.5">
                              <div className="text-amber-300 font-semibold uppercase text-[10px] tracking-wide">
                                Key Credit Risk
                              </div>
                              <p className="text-slate-300">{d.risk_note}</p>
                              <div className="flex flex-wrap items-center gap-2 pt-1">
                                <a
                                  href={d.source_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[10px] font-semibold text-cyan-200"
                                >
                                  {d.source_label} <ExternalLink className="w-2.5 h-2.5" />
                                </a>
                                {d.ticker && (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      jumpStock(d.ticker);
                                    }}
                                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-[10px] font-semibold text-cyan-200"
                                  >
                                    Open {d.ticker} Stock Detail →
                                  </button>
                                )}
                              </div>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
              {filteredDeals.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-xs text-slate-500">
                    No deals match the current filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* 5a. Emerging Entrants Queue (Auto-Discovered from Deal Wire) */}
      {(data.emerging_entrants?.length ?? 0) > 0 && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/[0.04] p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <InfoTooltip
              title="Emerging Entrants Gate Queue"
              summary="Rising AI, neocloud, and data-center borrowers spotted in the live Deal Wire. Scored against the 3-part institutional bar (size floor, Tier-1 lender/10-Q, closed vs. rumor)."
              showIcon
            >
              <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-emerald-200">
                <Sparkles className="w-3.5 h-3.5 text-emerald-300" />
                Emerging Entrants Queue ({data.emerging_entrants?.length})
              </span>
            </InfoTooltip>
            <button
              type="button"
              onClick={() => setEmergingOpen((v) => !v)}
              className="text-[11px] font-semibold text-emerald-300 hover:text-emerald-200 inline-flex items-center gap-1"
            >
              {emergingOpen ? "Hide" : "Show"}
              {emergingOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          </div>

          {emergingOpen && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {data.emerging_entrants?.map((e) => {
                const stCls =
                  e.gate.stage === "Active Eligible"
                    ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-300"
                    : e.gate.stage === "Pipeline / Rumored"
                    ? "bg-amber-500/15 border-amber-500/45 text-amber-300"
                    : "bg-slate-800 border-slate-700 text-slate-300";
                return (
                  <div key={e.slug} className="rounded-xl border border-slate-800 bg-[#080e1c] p-2.5 flex flex-col gap-1.5 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="font-bold text-slate-100">{e.name}</span>
                        {e.ticker && <span className="px-1 py-0.5 rounded bg-slate-800 font-mono text-[9px] text-cyan-300">{e.ticker}</span>}
                        {e.detected_amount_b != null && (
                          <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 font-mono text-[9.5px] text-cyan-200">
                            ${e.detected_amount_b.toFixed(2)}B
                          </span>
                        )}
                      </div>
                      <InfoTooltip title={`${e.name} Gate Check`} summary={e.gate.reasons.join(" • ")}>
                        <span className={`px-1.5 py-0.5 rounded-full border text-[9.5px] font-bold ${stCls}`}>
                          {e.gate.stage}
                        </span>
                      </InfoTooltip>
                    </div>
                    <a href={e.url} target="_blank" rel="noopener noreferrer" className="text-[10.5px] text-slate-300 hover:text-cyan-200 line-clamp-1">
                      {e.headline}
                    </a>
                    <div className="flex items-center justify-between gap-2 pt-1">
                      <span className="text-[10px] text-slate-500 truncate">
                        {e.published_date} · {e.source}
                        {e.detected_lenders.length > 0 && ` · ${e.detected_lenders.join(", ")}`}
                      </span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => void handlePromoteEmerging(e)}
                          disabled={mutatingEntrant === e.slug}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-[10px] font-bold text-emerald-200 disabled:opacity-50"
                        >
                          <Plus className="w-2.5 h-2.5" /> Promote
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDismissEmerging(e.slug)}
                          disabled={mutatingEntrant === e.slug}
                          className="p-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-400 hover:text-slate-200"
                          title="Dismiss candidate"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* 5b. Live AI Private Credit Deal Wire */}
      {(data.deal_wire?.length ?? 0) > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-100">
              <Newspaper className="w-3.5 h-3.5 text-cyan-300" />
              Live AI Private Credit Deal Wire ({filteredWire.length})
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {(["all", "Deal / Facility", "Stress / Risk", "CMBS / ABS"] as WireFilter[]).map((wf) => (
                <button
                  key={wf}
                  type="button"
                  onClick={() => setWireFilter(wf)}
                  className={`px-2 py-0.5 rounded-full border text-[10.5px] font-semibold transition ${
                    wireFilter === wf
                      ? wf === "Stress / Risk"
                        ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                        : wf === "CMBS / ABS"
                        ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-200"
                        : "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                      : "bg-[#080e1c] border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {wf === "all" ? "All" : wf}
                </button>
              ))}
            </div>
          </div>

          <div className="divide-y divide-slate-800/60">
            {filteredWire.map((w) => {
              const bSt = BUCKET_STYLES[w.bucket] || BUCKET_STYLES.dc_infra_jv;
              const tagCls =
                w.tag === "Stress / Risk"
                  ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                  : w.tag === "CMBS / ABS"
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                  : w.tag === "Deal / Facility"
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : "bg-slate-800 border-slate-700 text-slate-300";
              return (
                <a
                  key={w.id}
                  href={w.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="py-2 flex flex-wrap items-center justify-between gap-2 hover:bg-slate-800/35 px-1.5 rounded transition"
                >
                  <div className="min-w-0 flex-1 flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[10px] text-slate-500 tabular-nums shrink-0">
                      {w.published_date || "—"}
                    </span>
                    <span className="text-xs text-slate-100 hover:text-cyan-200 font-medium leading-snug">
                      {w.title}
                    </span>
                    {w.amount_badge && (
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 font-mono text-[10px] font-bold text-cyan-200 shrink-0">
                        {w.amount_badge}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold ${tagCls}`}>
                      {w.tag}
                    </span>
                    <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold hidden sm:inline ${bSt.badge}`}>
                      {w.bucket === "arr_software" ? "ARR" : w.bucket === "gpu_neocloud" ? "GPU" : "DC JV"}
                    </span>
                    <span className="text-[10px] text-slate-400 truncate max-w-[120px]">{w.source}</span>
                    <ExternalLink className="w-3 h-3 text-slate-500" />
                  </div>
                </a>
              );
            })}
            {filteredWire.length === 0 && (
              <div className="py-4 text-center text-xs text-slate-500">No headlines match this filter.</div>
            )}
          </div>
        </div>
      )}

      {/* 6. Live SEC EDGAR BDC Filing X-Ray */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-100">
              <FileText className="w-3.5 h-3.5 text-emerald-300" />
              SEC EDGAR BDC Filing X-Ray &amp; Audited Mark-to-Par (Live 10-Q / 10-K)
            </div>
            <p className="text-[10.5px] text-slate-400 mt-0.5">
              Parsed directly from BDC <span className="text-slate-200 font-semibold">Schedules of Investments</span> — watch{" "}
              <span className="text-emerald-300 font-semibold">Mark-to-Par (¢/$)</span> stay near 100¢ and check for surprise{" "}
              <span className="text-amber-300 font-semibold">PIK</span> flags.
            </p>
          </div>
          <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-[10px] font-bold text-emerald-300 tabular-nums shrink-0">
            {totalEdgarHits} live hits since Jul 2025
          </span>
        </div>

        {/* Audited 10-Q Mark-to-Par Table */}
        {(data.bdc_marks?.length ?? 0) > 0 && (
          <div className="rounded-xl border border-slate-800/90 bg-[#080e1c]/90 p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                <span className="px-2 py-0.5 rounded bg-slate-800/90 border border-slate-700 font-bold text-slate-100 tabular-nums">
                  {data.bdc_marks_summary?.count ?? data.bdc_marks?.length ?? 0} Audited Loans
                </span>
                {data.bdc_marks_summary?.median_mark_to_par_cents != null && (
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 font-bold text-emerald-300 tabular-nums">
                    Median Mark: {data.bdc_marks_summary.median_mark_to_par_cents.toFixed(1)}¢/$
                  </span>
                )}
                <span
                  className={`px-2 py-0.5 rounded border font-bold tabular-nums ${
                    (data.bdc_marks_summary?.pik_count ?? 0) > 0
                      ? "bg-amber-500/15 border-amber-500/40 text-amber-300"
                      : "bg-slate-800/80 border-slate-700 text-slate-300"
                  }`}
                >
                  PIK Flags: {data.bdc_marks_summary?.pik_count ?? 0}
                </span>
                <span className="px-2 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/35 font-bold text-cyan-200 tabular-nums">
                  Audited FV: ${(data.bdc_marks_summary?.total_fair_value_m ?? 0).toFixed(1)}M
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  onClick={() => setMarkBorrowerFilter("all")}
                  className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${
                    markBorrowerFilter === "all"
                      ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                      : "bg-[#091122] border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  All
                </button>
                {markBorrowers.map((bn) => (
                  <button
                    key={bn}
                    type="button"
                    onClick={() => setMarkBorrowerFilter(bn)}
                    className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${
                      markBorrowerFilter === bn
                        ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                        : "bg-[#091122] border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {bn}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wide text-slate-400 text-left">
                    <th className="py-1.5 pr-2">Borrower</th>
                    <th className="py-1.5 px-2">BDC / Fund</th>
                    <th className="py-1.5 px-2 hidden md:table-cell">Instrument</th>
                    <th className="py-1.5 px-2">
                      <InfoTooltip title="Spread / Effective Rate" summary="Floating risk spread above SOFR (or fixed coupon) disclosed inside the BDC 10-Q filing. Higher spread = higher perceived risk.">
                        <span>Spread / Rate</span>
                      </InfoTooltip>
                    </th>
                    <th className="py-1.5 px-2 hidden sm:table-cell">Maturity</th>
                    <th className="py-1.5 px-2 text-right">
                      <InfoTooltip title="Par Principal ($M)" summary="Face value of the loan owed back at maturity (converted from filing thousands).">
                        <span>Par ($M)</span>
                      </InfoTooltip>
                    </th>
                    <th className="py-1.5 px-2 text-right">
                      <InfoTooltip title="Fair Value ($M)" summary="BDC auditor's quarterly mark-to-market estimate of what the loan is worth today.">
                        <span>FV ($M)</span>
                      </InfoTooltip>
                    </th>
                    <th className="py-1.5 px-2 text-right">
                      <InfoTooltip title="Mark-to-Par (¢ on the $)" summary="Fair Value ÷ Par Principal. Healthy loans sit near 99¢–100¢; drops below 95¢ signal credit stress." ideal="≥ 97.5¢ healthy; < 92¢ distressed.">
                        <span>Mark (¢/$)</span>
                      </InfoTooltip>
                    </th>
                    <th className="py-1.5 px-2 text-center">
                      <InfoTooltip title="PIK (Payment-in-Kind)" summary="Flags loans where interest is added to principal instead of paid in cash — an early stress indicator if flipped mid-life.">
                        <span>PIK</span>
                      </InfoTooltip>
                    </th>
                    <th className="py-1.5 pl-2 text-right">Filing</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {filteredMarks.map((m, i) => {
                    const markCls =
                      m.mark_to_par_cents >= 97.5
                        ? "text-emerald-300"
                        : m.mark_to_par_cents >= 92.0
                        ? "text-amber-300"
                        : "text-rose-300";
                    return (
                      <tr key={`${m.fund_name}-${m.borrower}-${m.par_k}-${i}`} className="hover:bg-slate-800/35">
                        <td className="py-1.5 pr-2 font-semibold text-slate-100 whitespace-nowrap">
                          {m.borrower_slug || slugByName[m.borrower.toLowerCase()] ? (
                            <button
                              type="button"
                              onClick={() => setSelectedBorrowerSlug(m.borrower_slug || slugByName[m.borrower.toLowerCase()] || null)}
                              className="hover:text-cyan-300 underline decoration-dotted decoration-slate-600 underline-offset-2"
                            >
                              {m.borrower}
                            </button>
                          ) : (
                            m.borrower
                          )}
                        </td>
                        <td className="py-1.5 px-2 text-slate-300 max-w-[190px] truncate" title={m.fund_name}>
                          {m.fund_name}
                        </td>
                        <td className="py-1.5 px-2 text-slate-400 hidden md:table-cell whitespace-nowrap">{m.instrument}</td>
                        <td className="py-1.5 px-2 font-mono text-[10.5px] whitespace-nowrap">
                          <span className="text-slate-200">{m.spread_label || "—"}</span>
                          {m.interest_rate_pct != null && (
                            <span className="text-cyan-300 ml-1">({m.interest_rate_pct.toFixed(2)}%)</span>
                          )}
                        </td>
                        <td className="py-1.5 px-2 font-mono text-[10.5px] text-slate-400 hidden sm:table-cell whitespace-nowrap">
                          {m.maturity || "—"}
                        </td>
                        <td className="py-1.5 px-2 text-right font-mono tabular-nums text-slate-300">
                          ${(m.par_k / 1000).toFixed(2)}
                        </td>
                        <td className="py-1.5 px-2 text-right font-mono tabular-nums text-slate-100">
                          ${(m.fair_value_k / 1000).toFixed(2)}
                        </td>
                        <td className={`py-1.5 px-2 text-right font-mono font-bold tabular-nums ${markCls}`}>
                          {m.mark_to_par_cents.toFixed(1)}¢
                        </td>
                        <td className="py-1.5 px-2 text-center">
                          {m.pik ? (
                            <span className="px-1 py-0.5 rounded bg-amber-500/20 border border-amber-500/45 text-[9.5px] font-bold text-amber-300">
                              PIK
                            </span>
                          ) : (
                            <span className="text-slate-600">—</span>
                          )}
                        </td>
                        <td className="py-1.5 pl-2 text-right whitespace-nowrap">
                          <a
                            href={m.filing_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[10px] font-mono text-cyan-300 hover:underline"
                          >
                            {m.form} <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
          {data.edgar_filings.map((b) => {
            const bSt = BUCKET_STYLES[b.bucket] || BUCKET_STYLES.arr_software;
            return (
              <div key={b.borrower} className="rounded-xl border border-slate-800/90 bg-[#091122]/90 p-3 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-slate-100 truncate">
                      {slugByName[b.borrower.toLowerCase()] ? (
                        <button
                          type="button"
                          onClick={() => setSelectedBorrowerSlug(slugByName[b.borrower.toLowerCase()])}
                          className="hover:text-cyan-300 underline decoration-dotted decoration-slate-600 underline-offset-2"
                        >
                          {b.borrower}
                        </button>
                      ) : (
                        b.borrower
                      )}
                    </div>
                    <div className="text-[10px] text-slate-400">
                      {b.latest_file_date ? `Latest: ${b.latest_file_date}` : "No recent hit"}
                    </div>
                  </div>
                  <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold tabular-nums shrink-0 ${bSt.badge}`}>
                    {b.total_filings} filings
                  </span>
                </div>
                {b.recent_filings.length > 0 ? (
                  <div className="space-y-1">
                    {b.recent_filings.map((f) => (
                      <a
                        key={`${f.accession}-${f.cik}`}
                        href={f.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="flex items-center justify-between gap-2 rounded-lg bg-[#080e1c] hover:bg-slate-800/80 border border-slate-800/80 px-2 py-1 text-[10.5px] transition"
                      >
                        <span className="truncate text-slate-200">{f.fund_name}</span>
                        <span className="inline-flex items-center gap-1 text-cyan-300 font-mono shrink-0">
                          {f.form} · {f.file_date.slice(5)} <ExternalLink className="w-2.5 h-2.5" />
                        </span>
                      </a>
                    ))}
                  </div>
                ) : (
                  <div className="text-[10.5px] text-slate-500">No filings returned on latest SEC probe.</div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* 7. Live Public Credit Canaries */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Live Public Credit Canaries
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["bdcs", `Public BDCs (${data.baskets.bdcs?.tickers?.length ?? 0})`],
                ["lenders", `Alt Managers (${data.baskets.lenders?.tickers?.length ?? 0})`],
                ["borrowers", `AI Infra Borrowers (${data.baskets.borrowers?.tickers?.length ?? 0})`],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setCanaryTab(k)}
                className={`px-2 py-0.5 rounded-full border text-[10.5px] font-semibold transition ${
                  canaryTab === k
                    ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                    : "bg-[#080e1c] border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wide text-slate-400 text-left">
                <th className="py-1.5 pr-3">Ticker</th>
                <th className="py-1.5 px-2">Name</th>
                <th className="py-1.5 px-2 text-right">Price</th>
                <th className="py-1.5 px-2 text-right">1M %</th>
                <th className="py-1.5 px-2 text-right">3M %</th>
                <th className="py-1.5 px-2 text-right">
                  <InfoTooltip title="52-Week Drawdown" summary="Current drop from the ticker's 52-week high. Deep borrower drawdowns shrink the equity cushion beneath private credit loans.">
                    <span>52W DD</span>
                  </InfoTooltip>
                </th>
                {canaryTab === "bdcs" && (
                  <>
                    <th className="py-1.5 px-2 text-right">
                      <InfoTooltip title="Price to NAV" summary="Market share price divided by Net Asset Value per share. Above 1.0x = premium; below 0.90x = market discounts the loan book." ideal="≥ 0.96x healthy.">
                        <span>P / NAV</span>
                      </InfoTooltip>
                    </th>
                    <th className="py-1.5 pl-2 text-right">Yield</th>
                  </>
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {activeCanaries.map((t) => (
                <tr
                  key={t.symbol}
                  onClick={() => jumpStock(t.symbol)}
                  className="cursor-pointer hover:bg-slate-800/40"
                >
                  <td className="py-2 pr-3 font-mono font-bold text-cyan-300">{t.symbol}</td>
                  <td className="py-2 px-2 text-slate-200 whitespace-nowrap">{t.name}</td>
                  <td className="py-2 px-2 text-right font-mono tabular-nums text-slate-100">
                    {t.price != null ? `$${t.price.toFixed(2)}` : "—"}
                  </td>
                  <td className={`py-2 px-2 text-right font-mono tabular-nums ${pctCls(t.ret_1m_pct)}`}>
                    {fmtPct(t.ret_1m_pct)}
                  </td>
                  <td className={`py-2 px-2 text-right font-mono tabular-nums ${pctCls(t.ret_3m_pct)}`}>
                    {fmtPct(t.ret_3m_pct)}
                  </td>
                  <td className={`py-2 px-2 text-right font-mono tabular-nums ${pctCls(t.drawdown_52w_pct)}`}>
                    {fmtPct(t.drawdown_52w_pct)}
                  </td>
                  {canaryTab === "bdcs" && (
                    <>
                      <td
                        className={`py-2 px-2 text-right font-mono tabular-nums ${
                          t.price_to_nav == null
                            ? "text-slate-500"
                            : t.price_to_nav >= 0.96
                            ? "text-emerald-300"
                            : t.price_to_nav < 0.88
                            ? "text-rose-300"
                            : "text-amber-300"
                        }`}
                      >
                        {t.price_to_nav != null ? `${t.price_to_nav.toFixed(2)}x` : "—"}
                      </td>
                      <td className="py-2 pl-2 text-right font-mono tabular-nums text-slate-200">
                        {t.div_yield_pct != null ? `${t.div_yield_pct.toFixed(1)}%` : "—"}
                      </td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="text-[10.5px] text-slate-500 flex flex-wrap gap-4">
          <span>SPY 3M: <span className={`font-mono ${pctCls(data.baskets.benchmarks.spy_ret_3m_pct)}`}>{fmtPct(data.baskets.benchmarks.spy_ret_3m_pct)}</span></span>
          <span>HYG 3M: <span className={`font-mono ${pctCls(data.baskets.benchmarks.hyg_ret_3m_pct)}`}>{fmtPct(data.baskets.benchmarks.hyg_ret_3m_pct)}</span></span>
          <span>JPM 3M: <span className={`font-mono ${pctCls(data.baskets.benchmarks.jpm_ret_3m_pct)}`}>{fmtPct(data.baskets.benchmarks.jpm_ret_3m_pct)}</span></span>
          <span>Click any row to open full Stock Detail.</span>
        </div>
      </div>

      {/* 8. Learner's Glossary (Collapsible) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 space-y-3">
        <button
          type="button"
          onClick={() => setGlossaryOpen((v) => !v)}
          className="w-full flex items-center justify-between gap-2 text-left"
        >
          <span className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-100">
            <BookOpen className="w-4 h-4 text-cyan-300" />
            Private Credit AI Field Guide ({data.glossary.length} Terms)
          </span>
          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-cyan-300">
            {glossaryOpen ? "Collapse" : "Expand"}
            {glossaryOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </span>
        </button>

        {glossaryOpen && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {data.glossary.map((g) => (
              <div key={g.term} className="rounded-lg border border-slate-800/80 bg-[#080e1c] p-3 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-100">{g.term}</span>
                  <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[9.5px] text-cyan-300 font-semibold uppercase">
                    {g.category}
                  </span>
                </div>
                <p className="text-[11px] text-slate-300 leading-relaxed">{g.definition}</p>
              </div>
            ))}
          </div>
        )}
      </div>
      <BorrowerMiniDossierModal
        slug={selectedBorrowerSlug}
        onClose={() => setSelectedBorrowerSlug(null)}
        onNavigateHash={onNavigateHash}
        onBorrowerChanged={() => void loadData(false)}
      />
    </div>
  );
};
