import type {
  PtBuilderInputs,
  PtBuilderOutput,
  PtExceptionFlag,
  PtImpliedExpectations,
  PtMethodResult,
  PtSensitivityCell,
  PtWaterfallStep,
} from "../types";

const clamp = (v: number, lo: number, hi: number): number =>
  Math.max(lo, Math.min(hi, v));

const round2 = (v: number): number => Math.round(v * 100) / 100;
const round1 = (v: number): number => Math.round(v * 10) / 10;
const round4 = (v: number): number => Math.round(v * 10000) / 10000;

function safeRr(price: number, bear: number | null, base: number | null): number | null {
  if (!price || price <= 0 || !base || base <= 0) return null;
  if (base <= price) return 0;
  if (bear != null && price > bear) {
    return round2((base - price) / (price - bear));
  }
  return null;
}

function evaluateMethodsForScale(
  inputs: PtBuilderInputs,
  metricScale = 1,
  multipleDelta = 0
): {
  methods: PtMethodResult[];
  rawBlendedPt: number | null;
  unavailableEnabled: string[];
} {
  const rawFcf =
    inputs.fcf_per_share != null && inputs.fcf_per_share > 0
      ? inputs.fcf_per_share * metricScale
      : null;
  const sbcPs =
    inputs.sbc_per_share != null && inputs.sbc_per_share > 0
      ? inputs.sbc_per_share * metricScale
      : 0;
  const fcf =
    rawFcf != null && inputs.subtract_sbc_from_fcf && sbcPs > 0
      ? rawFcf - sbcPs
      : rawFcf;
  const eps =
    inputs.ntm_eps != null && inputs.ntm_eps > 0
      ? inputs.ntm_eps * metricScale
      : null;
  const ebitda =
    inputs.ebitda_per_share != null && inputs.ebitda_per_share > 0
      ? inputs.ebitda_per_share * metricScale
      : null;
  const rev =
    inputs.revenue_per_share != null && inputs.revenue_per_share > 0
      ? inputs.revenue_per_share * metricScale
      : null;
  const tbv =
    inputs.tbv_per_share != null && inputs.tbv_per_share > 0
      ? inputs.tbv_per_share * metricScale
      : null;
  const netDebt = Number(inputs.net_debt_per_share || 0);
  const street =
    inputs.street_target != null && inputs.street_target > 0
      ? inputs.street_target
      : null;

  const results: PtMethodResult[] = [];
  const unavailableEnabled: string[] = [];
  let activeRawWeight = 0;

  for (const m of inputs.methods) {
    const mid = m.id;
    const label = m.label || mid;
    let mult: number | null = m.target_multiple ?? null;
    if (mult != null && mid !== "street_anchor") {
      if (mid === "ev_sales") {
        mult = Math.max(0.5, round2(mult + multipleDelta * 0.25));
      } else if (mid === "p_tbv") {
        mult = Math.max(0.3, round2(mult + multipleDelta * 0.15));
      } else {
        mult = Math.max(3, round2(mult + multipleDelta));
      }
    }

    let available = false;
    let implied: number | null = null;
    let inputVal: number | null = null;
    let inputSource = "Unavailable";
    let formulaText = "";
    let reason: string | null = null;

    if (mid === "fcf_multiple") {
      inputVal = fcf != null ? round2(fcf) : null;
      inputSource =
        inputs.subtract_sbc_from_fcf && sbcPs > 0 && rawFcf != null
          ? `${inputs.fcf_source} (-SBC)`
          : inputs.fcf_source;
      if (rawFcf != null && inputs.subtract_sbc_from_fcf && sbcPs > 0 && fcf != null && fcf <= 0) {
        reason = "FCF <= 0 after subtracting SBC";
      } else if (fcf != null && fcf > 0 && mult != null && mult > 0) {
        implied = round2(fcf * mult);
        available = true;
        if (inputs.subtract_sbc_from_fcf && sbcPs > 0 && rawFcf != null) {
          formulaText = `($${rawFcf.toFixed(2)} FCF − $${sbcPs.toFixed(2)} SBC) × ${mult.toFixed(1)}x`;
        } else {
          formulaText = `$${fcf.toFixed(2)} FCF/sh × ${mult.toFixed(1)}x`;
        }
      } else {
        reason = fcf == null ? "Missing or non-positive FCF/sh" : "Set target multiple > 0";
      }
    } else if (mid === "forward_pe") {
      inputVal = eps != null ? round2(eps) : null;
      inputSource = inputs.eps_source;
      if (eps != null && eps > 0 && mult != null && mult > 0) {
        implied = round2(eps * mult);
        available = true;
        formulaText = `$${eps.toFixed(2)} EPS × ${mult.toFixed(1)}x`;
      } else {
        reason = eps == null ? "Missing or non-positive EPS" : "Set target P/E > 0";
      }
    } else if (mid === "ev_ebitda") {
      inputVal = ebitda != null ? round2(ebitda) : null;
      inputSource = inputs.ebitda_source;
      if (ebitda != null && ebitda > 0 && mult != null && mult > 0) {
        const eqPs = ebitda * mult - netDebt;
        if (eqPs > 0) {
          implied = round2(eqPs);
          available = true;
          const ndSign =
            netDebt >= 0 ? `- $${Math.abs(netDebt).toFixed(2)}` : `+ $${Math.abs(netDebt).toFixed(2)}`;
          formulaText = `$${ebitda.toFixed(2)} EBITDA/sh × ${mult.toFixed(1)}x ${ndSign} NetDebt`;
        } else {
          reason = "Implied equity value <= 0 after net debt";
        }
      } else {
        reason = ebitda == null ? "EBITDA/sh unavailable" : "Set target EV/EBITDA > 0";
      }
    } else if (mid === "ev_sales") {
      inputVal = rev != null ? round2(rev) : null;
      inputSource = inputs.revenue_source || "Unavailable";
      if (rev != null && rev > 0 && mult != null && mult > 0) {
        const eqPs = rev * mult - netDebt;
        if (eqPs > 0) {
          implied = round2(eqPs);
          available = true;
          const ndSign =
            netDebt >= 0 ? `- $${Math.abs(netDebt).toFixed(2)}` : `+ $${Math.abs(netDebt).toFixed(2)}`;
          formulaText = `$${rev.toFixed(2)} Rev/sh × ${mult.toFixed(2)}x ${ndSign} NetDebt`;
        } else {
          reason = "Implied equity value <= 0 after net debt";
        }
      } else {
        reason = rev == null ? "Revenue/sh unavailable" : "Set target EV/Sales > 0";
      }
    } else if (mid === "p_tbv") {
      inputVal = tbv != null ? round2(tbv) : null;
      inputSource = inputs.tbv_source || "Unavailable";
      if (tbv != null && tbv > 0 && mult != null && mult > 0) {
        implied = round2(tbv * mult);
        available = true;
        formulaText = `$${tbv.toFixed(2)} TBV/Book/sh × ${mult.toFixed(2)}x`;
      } else {
        reason = tbv == null ? "TBV/Book/sh unavailable" : "Set target P/TBV > 0";
      }
    } else if (mid === "street_anchor") {
      inputVal = street != null ? round2(street) : null;
      inputSource = street != null ? "Street Consensus" : "Unavailable";
      if (street != null && street > 0) {
        implied = round2(street);
        available = true;
        formulaText = `$${street.toFixed(2)} Street Mean PT`;
      } else {
        reason = "Wall Street target unavailable";
      }
    }

    if (m.enabled && !available && m.weight > 0) {
      unavailableEnabled.push(label);
    }
    if (m.enabled && available && m.weight > 0 && implied != null) {
      activeRawWeight += m.weight;
    }

    results.push({
      id: mid,
      label,
      enabled: Boolean(m.enabled),
      available,
      input_value: inputVal,
      input_source: inputSource,
      target_multiple: mult,
      implied_price: implied,
      raw_weight: round1(m.weight),
      effective_weight_pct: 0,
      formula_text: formulaText,
      unavailable_reason: reason,
    });
  }

  if (activeRawWeight <= 0) {
    return { methods: results, rawBlendedPt: null, unavailableEnabled };
  }

  const activeIndices: number[] = [];
  results.forEach((res, idx) => {
    if (res.enabled && res.available && res.raw_weight > 0 && res.implied_price != null) {
      activeIndices.push(idx);
    }
  });

  let runningPct = 0;
  let rawBlended = 0;
  activeIndices.forEach((idx, pos) => {
    const res = results[idx];
    const norm = res.raw_weight / activeRawWeight;
    const effPct =
      pos === activeIndices.length - 1 ? round1(100 - runningPct) : round1(norm * 100);
    if (pos < activeIndices.length - 1) runningPct += effPct;
    res.effective_weight_pct = effPct;
    rawBlended += (res.implied_price || 0) * norm;
  });

  return {
    methods: results,
    rawBlendedPt: round2(rawBlended),
    unavailableEnabled,
  };
}

function computeExpectationsLocal(
  currentPrice: number,
  finalBasePt: number | null,
  effMinUpside: number,
  methods: PtMethodResult[],
  netDebtPerShare: number,
  epsGrowthFwd: number | null
): PtImpliedExpectations {
  if (!currentPrice || currentPrice <= 0 || !finalBasePt || finalBasePt <= 0) {
    return {
      primary_lens_label: "",
      verdict: "Unavailable",
      summary: "Insufficient valuation inputs to infer expectations.",
    };
  }
  const nonStreet = methods.filter(
    (m) => m.effective_weight_pct > 0 && m.id !== "street_anchor" && m.input_value != null && m.input_value > 0
  );
  const primary = nonStreet.reduce<PtMethodResult | null>(
    (best, cur) => (!best || cur.effective_weight_pct > best.effective_weight_pct ? cur : best),
    null
  );
  let impliedExitMult: number | null = null;
  if (primary && primary.input_value && primary.input_value > 0) {
    impliedExitMult =
      primary.id === "ev_ebitda" || primary.id === "ev_sales"
        ? round1((currentPrice + netDebtPerShare) / primary.input_value)
        : round1(currentPrice / primary.input_value);
  }
  const implied1yDeltaPct = round1((currentPrice / finalBasePt - 1) * 100);
  const hurdleTarget = currentPrice * (1 + effMinUpside / 100);
  const ratio = hurdleTarget / finalBasePt;
  const implied3yCagrPct = ratio > 0 ? round1((Math.pow(ratio, 1 / 3) - 1) * 100) : null;
  const consPct = epsGrowthFwd != null ? round1(epsGrowthFwd * 100) : null;
  const effCons = consPct != null ? Math.min(consPct, 25) : null;

  let verdict: PtImpliedExpectations["verdict"] = "Unavailable";
  if (implied3yCagrPct != null) {
    if (implied3yCagrPct <= 0 && finalBasePt >= currentPrice) verdict = "Underpriced Bar";
    else if (implied3yCagrPct > 22) verdict = "Rich Expectations";
    else if (effCons != null) {
      if (implied3yCagrPct < effCons - 3 && implied3yCagrPct <= 18) verdict = "Underpriced Bar";
      else if (implied3yCagrPct > effCons + 3) verdict = "Rich Expectations";
      else verdict = "Fairly Priced";
    } else {
      if (implied3yCagrPct < 8) verdict = "Underpriced Bar";
      else if (implied3yCagrPct > 18) verdict = "Rich Expectations";
      else verdict = "Fairly Priced";
    }
  }

  let summary = "";
  if (implied3yCagrPct != null && implied3yCagrPct <= 0 && finalBasePt >= currentPrice) {
    summary = `Current fundamentals already clear your +${effMinUpside.toFixed(0)}% hurdle at today's target multiples.`;
  } else if (implied3yCagrPct != null && consPct != null && consPct > 25) {
    summary = `Needs ${implied3yCagrPct.toFixed(1)}%/yr 3Y CAGR to clear +${effMinUpside.toFixed(0)}% hurdle vs 25% capped 3Y benchmark (${consPct.toFixed(1)}% 1Y est).`;
  } else if (implied3yCagrPct != null && consPct != null) {
    summary = `Needs ${implied3yCagrPct.toFixed(1)}%/yr 3Y CAGR to clear +${effMinUpside.toFixed(0)}% hurdle vs ${consPct.toFixed(1)}% fwd consensus.`;
  } else if (implied3yCagrPct != null) {
    summary = `Needs ${implied3yCagrPct.toFixed(1)}%/yr 3Y CAGR to clear +${effMinUpside.toFixed(0)}% hurdle at these multiples.`;
  }

  return {
    implied_exit_multiple: impliedExitMult,
    primary_lens_label: primary?.label ?? "Blended",
    implied_1y_delta_for_spot_pct: implied1yDeltaPct,
    implied_3y_cagr_for_hurdle_pct: implied3yCagrPct,
    consensus_fwd_growth_pct: consPct,
    verdict,
    summary,
  };
}

export function calculatePtPreviewLocal(
  currentPrice: number,
  inputs: PtBuilderInputs,
  algoBasePt: number | null = null,
  algoHaircutPct = 0,
  minUpsidePct = 18,
  minAsymmetryRr = 1.75,
  epsGrowthFwd: number | null = null,
  hist5yPe: number | null = null,
  peerMedianPe: number | null = null
): PtBuilderOutput {
  const { methods, rawBlendedPt, unavailableEnabled } = evaluateMethodsForScale(inputs, 1, 0);
  const haircutPct = clamp(Number(inputs.cyclical_haircut_pct || 0), 0, 60);
  const mosPct = clamp(Number(inputs.mos_discount_pct || 0), 0, 50);

  let afterHaircutPt: number | null = null;
  let finalBasePt: number | null = null;
  let bearPt: number | null = null;
  let bullPt: number | null = null;
  let upsideToBasePct: number | null = null;
  let downsideToBearPct: number | null = null;
  let upsideToBullPct: number | null = null;
  let asymmetryRr: number | null = null;
  let suggestedEntryLow: number | null = null;
  let suggestedEntryHigh: number | null = null;
  let hurdleMaxBuyPrice: number | null = null;
  let hurdleLimitingFactor: string | null = null;
  let hurdleGapPct: number | null = null;
  let hurdleClearsNow = false;
  const effMinUpside = Math.max(0, Number(minUpsidePct || 0));
  const effMinRr = Math.max(0.25, Number(minAsymmetryRr || 1.75));
  let vsAlgoPct: number | null = null;
  let vsStreetPct: number | null = null;
  let waterfall: PtWaterfallStep[] = [];
  const exceptions: PtExceptionFlag[] = [];

  if (rawBlendedPt != null && rawBlendedPt > 0) {
    afterHaircutPt = round2(rawBlendedPt * (1 - haircutPct / 100));
    finalBasePt = round2(afterHaircutPt * (1 - mosPct / 100));

    const bearSpread = clamp(Number(inputs.bear_spread_pct || 20), 5, 60);
    const bullSpread = clamp(Number(inputs.bull_spread_pct || 22), 5, 80);

    bearPt =
      inputs.manual_bear_pt != null && inputs.manual_bear_pt > 0 && inputs.manual_bear_pt < finalBasePt
        ? round2(inputs.manual_bear_pt)
        : round2(finalBasePt * (1 - bearSpread / 100));

    bullPt =
      inputs.manual_bull_pt != null && inputs.manual_bull_pt > finalBasePt
        ? round2(inputs.manual_bull_pt)
        : round2(finalBasePt * (1 + bullSpread / 100));

    if (currentPrice > 0) {
      upsideToBasePct = round4((finalBasePt - currentPrice) / currentPrice);
      downsideToBearPct = round4((bearPt - currentPrice) / currentPrice);
      upsideToBullPct = round4((bullPt - currentPrice) / currentPrice);
      asymmetryRr = safeRr(currentPrice, bearPt, finalBasePt);
    }

    const pUp = finalBasePt / (1 + effMinUpside / 100);
    const pRr = (finalBasePt + effMinRr * bearPt) / (1 + effMinRr);
    hurdleMaxBuyPrice = round2(Math.min(pUp, pRr));
    if (Math.abs(pUp - pRr) <= 0.05) hurdleLimitingFactor = "both";
    else if (pUp < pRr) hurdleLimitingFactor = "upside";
    else hurdleLimitingFactor = "rr";

    if (currentPrice > 0 && hurdleMaxBuyPrice > 0) {
      hurdleGapPct = round4((hurdleMaxBuyPrice - currentPrice) / currentPrice);
      hurdleClearsNow = currentPrice <= hurdleMaxBuyPrice + 1e-6;
    }

    suggestedEntryHigh = hurdleMaxBuyPrice;
    suggestedEntryLow = round2(Math.min(bearPt * 1.02, hurdleMaxBuyPrice * 0.92));
    if (suggestedEntryLow > suggestedEntryHigh) {
      suggestedEntryLow = round2(hurdleMaxBuyPrice * 0.92);
    }

    if (algoBasePt != null && algoBasePt > 0) {
      vsAlgoPct = round4((finalBasePt - algoBasePt) / algoBasePt);
    }
    if (inputs.street_target != null && inputs.street_target > 0) {
      vsStreetPct = round4((finalBasePt - inputs.street_target) / inputs.street_target);
    }

    const activeCount = methods.filter((m) => m.effective_weight_pct > 0).length;
    waterfall = [
      {
        id: "raw_blended",
        label: "Raw Blended PT",
        value: rawBlendedPt,
        delta: 0,
        delta_pct: 0,
        note: `Weighted blend across ${activeCount} active lens(es)`,
      },
      {
        id: "cyclical_haircut",
        label: "Sector / Cyclical Haircut",
        value: afterHaircutPt,
        delta: round2(afterHaircutPt - rawBlendedPt),
        delta_pct: round1(-haircutPct),
        note:
          inputs.haircut_note.trim() ||
          (haircutPct > 0 ? `-${haircutPct.toFixed(1)}% cycle compression` : "No cyclical haircut"),
      },
      {
        id: "mos_discount",
        label: "Margin of Safety",
        value: finalBasePt,
        delta: round2(finalBasePt - afterHaircutPt),
        delta_pct: round1(-mosPct),
        note: mosPct > 0 ? `-${mosPct.toFixed(1)}% execution buffer` : "0% MOS buffer",
      },
      {
        id: "final_base",
        label: "Final Base PT",
        value: finalBasePt,
        delta: round2(finalBasePt - rawBlendedPt),
        delta_pct: rawBlendedPt > 0 ? round1(((finalBasePt - rawBlendedPt) / rawBlendedPt) * 100) : 0,
        note: `Bear $${bearPt.toFixed(2)} / Bull $${bullPt.toFixed(2)}`,
      },
    ];
  } else {
    exceptions.push({
      code: "NO_ACTIVE_METHODS",
      severity: "error",
      title: "No Active Valuation Methods",
      detail:
        "All enabled methods lack valid inputs or weights sum to 0%. Enter a manual metric or enable another lens.",
      action_hint: "apply_archetype",
    });
  }

  if (inputs.fcf_per_share == null || inputs.fcf_per_share <= 0) {
    exceptions.push({
      code: "NEGATIVE_OR_MISSING_FCF",
      severity: "warning",
      title: "FCF/Share Unavailable or Non-Positive",
      detail: "Free cash flow per share is missing or <= 0. FCF Multiple cannot price negative cash flow.",
      action_hint: "switch_fcf_to_ev_sales",
    });
  } else if (inputs.fcf_source === "TTM Fallback" || inputs.fcf_source === "Normalized") {
    exceptions.push({
      code: "USED_TTM_FCF_FALLBACK",
      severity: "info",
      title: `Using ${inputs.fcf_source} FCF`,
      detail: `Forward NTM FCF was unavailable; cascaded to ${inputs.fcf_source} ($${inputs.fcf_per_share.toFixed(2)}/sh).`,
      action_hint: "upgrade_fcf_source",
    });
  }

  if (
    inputs.sbc_per_share != null &&
    inputs.sbc_per_share > 0 &&
    inputs.fcf_per_share != null &&
    inputs.fcf_per_share > 0 &&
    !inputs.subtract_sbc_from_fcf
  ) {
    const sbcPct = (inputs.sbc_per_share / inputs.fcf_per_share) * 100;
    if (sbcPct >= 20) {
      exceptions.push({
        code: "HIGH_SBC_DRAG",
        severity: "warning",
        title: `High SBC Drag (${sbcPct.toFixed(0)}% of FCF)`,
        detail: `Stock-based comp ($${inputs.sbc_per_share.toFixed(2)}/sh) consumes ${sbcPct.toFixed(0)}% of reported FCF ($${inputs.fcf_per_share.toFixed(2)}/sh).`,
        action_hint: "enable_sbc_adjust",
      });
    }
  }

  if (unavailableEnabled.length > 0) {
    exceptions.push({
      code: "METHOD_UNAVAILABLE",
      severity: "warning",
      title: "Auto-Reweighted Missing Method(s)",
      detail: `Auto-reweighted remaining methods because ${unavailableEnabled.join(", ")} had unavailable inputs.`,
      action_hint: "disable_na_methods",
    });
  }

  if (algoHaircutPct >= 5 && haircutPct < algoHaircutPct * 0.5 && !inputs.haircut_note.trim()) {
    exceptions.push({
      code: "HAIRCUT_WAIVED_WITHOUT_NOTE",
      severity: "warning",
      title: "Cyclical Haircut Reduced Without Note",
      detail: `Algo applied ~${algoHaircutPct.toFixed(0)}% cyclical haircut vs your ${haircutPct.toFixed(0)}%. Document why in Rationale.`,
      action_hint: "focus_haircut_note",
    });
  }

  if (finalBasePt != null && currentPrice > 0) {
    if (upsideToBasePct != null && upsideToBasePct > 1.5) {
      exceptions.push({
        code: "UPSIDE_ABOVE_150PCT",
        severity: "warning",
        title: "Upside Above +150%",
        detail: `Implied upside is +${(upsideToBasePct * 100).toFixed(0)}%. Double-check per-share units or cyclical peak multiples.`,
        action_hint: "tame_extreme_upside",
      });
    }
    if (finalBasePt < currentPrice) {
      exceptions.push({
        code: "PT_BELOW_PRICE",
        severity: "warning",
        title: "Base PT Below Spot Price",
        detail: `Final Base PT ($${finalBasePt.toFixed(2)}) sits ${Math.abs((upsideToBasePct || 0) * 100).toFixed(1)}% below spot ($${currentPrice.toFixed(2)}).`,
        action_hint: "stage_pullback_or_trim",
      });
    }
  }

  const activeMethodObjs = methods.filter((m) => m.effective_weight_pct > 0 && m.implied_price != null);
  const activeImplieds = activeMethodObjs.map((m) => m.implied_price as number);
  if (activeImplieds.length >= 2) {
    const minVal = Math.min(...activeImplieds);
    const maxVal = Math.max(...activeImplieds);
    if (minVal > 0 && maxVal / minVal >= 1.75) {
      const sorted = [...activeImplieds].sort((a, b) => a - b);
      const mid = Math.floor(sorted.length / 2);
      const med = sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
      const outlier = activeMethodObjs.reduce((best, cur) =>
        Math.abs((cur.implied_price || 0) - med) > Math.abs((best.implied_price || 0) - med) ? cur : best
      );
      exceptions.push({
        code: "WIDE_METHOD_DISPERSION",
        severity: "info",
        title: "Wide Lens Dispersion",
        detail: `Highest lens ($${maxVal.toFixed(2)}) is ${(maxVal / minVal).toFixed(2)}x the lowest lens ($${minVal.toFixed(2)}). Furthest outlier: ${outlier.label} ($${(outlier.implied_price || 0).toFixed(2)}).`,
        action_hint: "drop_outlier_lens",
        action_meta: {
          outlier_id: outlier.id,
          outlier_label: outlier.label,
          outlier_price: round2(outlier.implied_price || 0),
        },
      });
    }
  }

  if (hist5yPe != null && peerMedianPe != null && hist5yPe > 0 && peerMedianPe > 0) {
    const peMethod = inputs.methods.find((m) => m.id === "forward_pe" && m.enabled);
    if (
      peMethod != null &&
      peMethod.target_multiple != null &&
      hist5yPe >= peerMedianPe * 2.2 &&
      peMethod.target_multiple < hist5yPe * 0.55
    ) {
      exceptions.push({
        code: "PEER_MULTIPLE_MISMATCH",
        severity: "warning",
        title: "Peer Multiple Mismatch",
        detail: `Stock's 5Y median P/E (${hist5yPe.toFixed(1)}x) is ${(hist5yPe / peerMedianPe).toFixed(1)}x its peer group (${peerMedianPe.toFixed(1)}x), depressing target P/E (${peMethod.target_multiple.toFixed(1)}x).`,
        action_hint: "snap_5y_multiples",
      });
    }
  }

  const expectations = computeExpectationsLocal(
    currentPrice,
    finalBasePt,
    effMinUpside,
    methods,
    Number(inputs.net_debt_per_share || 0),
    epsGrowthFwd
  );

  const growthDeltas = [-20, -10, 0, 10, 20];
  const multipleDeltas = [-4, -2, 0, 2, 4];
  const cells: PtSensitivityCell[][] = growthDeltas.map((gPct) => {
    const scale = 1 + gPct / 100;
    return multipleDeltas.map((mDelta) => {
      const { rawBlendedPt: cRaw } = evaluateMethodsForScale(inputs, scale, mDelta);
      if (cRaw != null && cRaw > 0) {
        const pt = round2(cRaw * (1 - haircutPct / 100) * (1 - mosPct / 100));
        if (currentPrice > 0) {
          const up = round4((pt - currentPrice) / currentPrice);
          const zone =
            pt < currentPrice
              ? "below_price"
              : up < 0.12
              ? "near_price"
              : up < 0.3
              ? "entry_zone"
              : "strong_upside";
          return { growth_delta_pct: gPct, multiple_delta: mDelta, pt, upside_pct: up, zone };
        }
        return { growth_delta_pct: gPct, multiple_delta: mDelta, pt, upside_pct: null, zone: "near_price" };
      }
      return { growth_delta_pct: gPct, multiple_delta: mDelta, pt: null, upside_pct: null, zone: "na" };
    });
  });

  return {
    current_price: round2(currentPrice),
    raw_blended_pt: rawBlendedPt,
    after_haircut_pt: afterHaircutPt,
    final_base_pt: finalBasePt,
    bear_pt: bearPt,
    bull_pt: bullPt,
    upside_to_base_pct: upsideToBasePct,
    downside_to_bear_pct: downsideToBearPct,
    upside_to_bull_pct: upsideToBullPct,
    asymmetry_rr: asymmetryRr,
    suggested_entry_low: suggestedEntryLow,
    suggested_entry_high: suggestedEntryHigh,
    hurdle_max_buy_price: hurdleMaxBuyPrice,
    hurdle_min_upside_pct: round1(effMinUpside),
    hurdle_min_rr: round2(effMinRr),
    hurdle_limiting_factor: hurdleLimitingFactor,
    hurdle_gap_pct: hurdleGapPct,
    hurdle_clears_now: hurdleClearsNow,
    vs_algo_pct: vsAlgoPct,
    vs_street_pct: vsStreetPct,
    expectations,
    methods,
    waterfall,
    exceptions,
    sensitivity: {
      growth_deltas: growthDeltas,
      multiple_deltas: multipleDeltas,
      cells,
    },
  };
}
