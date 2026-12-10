import React from "react";
import { Home, Landmark, Plus, RefreshCw, Shield, Trash2, Users, Wallet } from "lucide-react";
import type {
  EndgameAccount,
  EndgameAccountOwner,
  EndgameAccountType,
  EndgameAlphaLiveInfo,
  EndgameIncomeStream,
  EndgameMilestone,
  EndgamePlan,
  EndgameStressRegime,
  EndgameWithdrawalStrategy,
} from "../types";

interface Props {
  plan: EndgamePlan;
  alphaLive: EndgameAlphaLiveInfo;
  onChange: (next: EndgamePlan) => void;
  onNavigatePortfolio?: () => void;
}

function previewMonthlySs(fraMonthly: number, claimAge: number): number {
  if (fraMonthly <= 0) return 0;
  const monthsDiff = (claimAge - 67) * 12;
  if (monthsDiff < 0) {
    const early = Math.abs(monthsDiff);
    const first36 = Math.min(36, early);
    const beyond36 = Math.max(0, early - 36);
    const factor = Math.max(0.5, 1 - first36 * (5 / 900) - beyond36 * (5 / 1200));
    return fraMonthly * factor;
  }
  return fraMonthly * (1 + monthsDiff * (0.08 / 12));
}

export const EndgamePlanEditor: React.FC<Props> = ({
  plan,
  alphaLive,
  onChange,
  onNavigatePortfolio,
}) => {
  const updateField = <K extends keyof EndgamePlan>(key: K, value: EndgamePlan[K]) => {
    onChange({ ...plan, [key]: value });
  };

  const updateAccount = (idx: number, patch: Partial<EndgameAccount>) => {
    const next = plan.accounts.map((a, i) => (i === idx ? { ...a, ...patch } : a));
    onChange({ ...plan, accounts: next });
  };

  const addAccount = () => {
    const newAcc: EndgameAccount = {
      id: `acc_${Date.now()}`,
      name: "New Investment Account",
      account_type: "taxable",
      owner: "joint",
      balance: 25000,
      cost_basis_pct: 80,
      annual_contribution: 6000,
      employer_match: 0,
      expected_return_pct: null,
      dividend_yield_pct: 1.8,
      sync_with_alpha: false,
    };
    onChange({ ...plan, accounts: [...plan.accounts, newAcc] });
  };

  const removeAccount = (idx: number) => {
    onChange({ ...plan, accounts: plan.accounts.filter((_, i) => i !== idx) });
  };

  const addIncomeStream = () => {
    const item: EndgameIncomeStream = {
      id: `inc_${Date.now()}`,
      name: "Pension / Part-Time",
      annual_amount: 18000,
      start_age: Math.max(plan.primary_retire_age, plan.primary_age),
      end_age: 75,
      inflation_adjusted: true,
      taxable: true,
    };
    onChange({ ...plan, income_streams: [...plan.income_streams, item] });
  };

  const updateIncomeStream = (idx: number, patch: Partial<EndgameIncomeStream>) => {
    const next = plan.income_streams.map((s, i) => (i === idx ? { ...s, ...patch } : s));
    onChange({ ...plan, income_streams: next });
  };

  const removeIncomeStream = (idx: number) => {
    onChange({ ...plan, income_streams: plan.income_streams.filter((_, i) => i !== idx) });
  };

  const addMilestone = () => {
    const item: EndgameMilestone = {
      id: `ms_${Date.now()}`,
      name: "Major Milestone",
      primary_age: Math.max(plan.primary_age + 2, plan.primary_retire_age),
      amount: 30000,
      inflation_adjusted: true,
    };
    onChange({ ...plan, milestones: [...plan.milestones, item] });
  };

  const updateMilestone = (idx: number, patch: Partial<EndgameMilestone>) => {
    const next = plan.milestones.map((m, i) => (i === idx ? { ...m, ...patch } : m));
    onChange({ ...plan, milestones: next });
  };

  const removeMilestone = (idx: number) => {
    onChange({ ...plan, milestones: plan.milestones.filter((_, i) => i !== idx) });
  };

  const inputCls =
    "w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 tabular-nums focus:outline-none focus:border-cyan-500";

  return (
    <div className="space-y-5">
      {/* 1. Household (Married Filing Jointly) & Core Assumptions */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="w-4 h-4 text-cyan-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Household Profile (Married Filing Jointly) &amp; Market Assumptions
            </h3>
          </div>
          <span className="px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-[10px] font-semibold text-indigo-300">
            MFJ Progressive Brackets + State Tax
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Partner A */}
          <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-2.5">
            <div className="text-[11px] font-bold text-cyan-300 uppercase tracking-wider">Primary Spouse</div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="col-span-2 sm:col-span-1 space-y-1">
                <label className="text-[10px] text-slate-400">Name</label>
                <input
                  type="text"
                  value={plan.primary_name}
                  onChange={(e) => updateField("primary_name", e.target.value)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Age</label>
                <input
                  type="number"
                  min={18}
                  max={99}
                  value={plan.primary_age}
                  onChange={(e) => updateField("primary_age", Number(e.target.value) || 45)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Retire Age</label>
                <input
                  type="number"
                  min={25}
                  max={99}
                  value={plan.primary_retire_age}
                  onChange={(e) => updateField("primary_retire_age", Number(e.target.value) || 60)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Plan To Age</label>
                <input
                  type="number"
                  min={55}
                  max={110}
                  value={plan.primary_life_expectancy}
                  onChange={(e) => updateField("primary_life_expectancy", Number(e.target.value) || 92)}
                  className={inputCls}
                />
              </div>
            </div>
          </div>

          {/* Partner B */}
          <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-2.5">
            <div className="text-[11px] font-bold text-emerald-300 uppercase tracking-wider">Second Spouse</div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="col-span-2 sm:col-span-1 space-y-1">
                <label className="text-[10px] text-slate-400">Name</label>
                <input
                  type="text"
                  value={plan.spouse_name}
                  onChange={(e) => updateField("spouse_name", e.target.value)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Age</label>
                <input
                  type="number"
                  min={18}
                  max={99}
                  value={plan.spouse_age}
                  onChange={(e) => updateField("spouse_age", Number(e.target.value) || 44)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Retire Age</label>
                <input
                  type="number"
                  min={25}
                  max={99}
                  value={plan.spouse_retire_age}
                  onChange={(e) => updateField("spouse_retire_age", Number(e.target.value) || 60)}
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Plan To Age</label>
                <input
                  type="number"
                  min={55}
                  max={110}
                  value={plan.spouse_life_expectancy}
                  onChange={(e) => updateField("spouse_life_expectancy", Number(e.target.value) || 94)}
                  className={inputCls}
                />
              </div>
            </div>
          </div>
        </div>

        {/* Return, Volatility, Tax & Withdrawal Order */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 text-xs pt-1">
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Pre-Retire Return %</label>
            <input
              type="number"
              step="0.1"
              value={plan.pre_retire_return_pct}
              onChange={(e) => updateField("pre_retire_return_pct", Number(e.target.value))}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Post-Retire Return %</label>
            <input
              type="number"
              step="0.1"
              value={plan.post_retire_return_pct}
              onChange={(e) => updateField("post_retire_return_pct", Number(e.target.value))}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Volatility (Std %)</label>
            <input
              type="number"
              step="0.5"
              min={0}
              max={40}
              value={plan.return_volatility_pct}
              onChange={(e) => updateField("return_volatility_pct", Number(e.target.value))}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Inflation %</label>
            <input
              type="number"
              step="0.1"
              min={0}
              max={12}
              value={plan.inflation_pct}
              onChange={(e) => updateField("inflation_pct", Number(e.target.value))}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Safe Withdrawal %</label>
            <input
              type="number"
              step="0.1"
              min={1}
              max={10}
              value={plan.swr_pct}
              onChange={(e) => updateField("swr_pct", Number(e.target.value))}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">State Tax %</label>
            <input
              type="number"
              step="0.2"
              min={0}
              max={15}
              value={plan.state_tax_rate_pct}
              onChange={(e) => updateField("state_tax_rate_pct", Number(e.target.value))}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Withdrawal Order</label>
            <select
              value={plan.withdrawal_strategy}
              onChange={(e) =>
                updateField("withdrawal_strategy", e.target.value as EndgameWithdrawalStrategy)
              }
              className={inputCls}
            >
              <option value="tax_smart">Tax-Smart (Cash→Tax→Trad→Roth)</option>
              <option value="traditional_first">Trad First (Bracket Fill)</option>
              <option value="proportional">Proportional</option>
            </select>
          </div>
        </div>

        {/* Roth Conversion, Dynamic Guardrails & Historical Stress Regime */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2 border-t border-slate-800/80 text-xs">
          <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-2.5 space-y-1.5">
            <div className="text-[11px] font-semibold text-cyan-300">Roth Conversion Optimizer</div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Target MFJ Bracket</label>
                <select
                  value={plan.roth_conversion_bracket_pct ?? 0}
                  onChange={(e) =>
                    updateField("roth_conversion_bracket_pct", Number(e.target.value))
                  }
                  className={inputCls}
                >
                  <option value={0}>Off (0%)</option>
                  <option value={12}>Fill 12% MFJ</option>
                  <option value={22}>Fill 22% MFJ</option>
                  <option value={24}>Fill 24% MFJ</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Convert Thru Age</label>
                <input
                  type="number"
                  min={55}
                  max={80}
                  value={plan.roth_conversion_end_age ?? 72}
                  onChange={(e) =>
                    updateField("roth_conversion_end_age", Number(e.target.value) || 72)
                  }
                  className={inputCls}
                />
              </div>
            </div>
          </div>

          <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-2.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold text-emerald-300">Spending Guardrails</span>
              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(plan.guardrails_enabled)}
                  onChange={(e) => updateField("guardrails_enabled", e.target.checked)}
                  className="rounded border-slate-600 bg-slate-950 text-emerald-400"
                />
                Enabled
              </label>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Bear Cut %</label>
                <input
                  type="number"
                  min={0}
                  max={35}
                  step="1"
                  value={plan.guardrails_cut_pct ?? 10}
                  onChange={(e) =>
                    updateField("guardrails_cut_pct", Number(e.target.value) || 0)
                  }
                  className={inputCls}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[10px] text-slate-400">Bull Raise %</label>
                <input
                  type="number"
                  min={0}
                  max={20}
                  step="1"
                  value={plan.guardrails_raise_pct ?? 5}
                  onChange={(e) =>
                    updateField("guardrails_raise_pct", Number(e.target.value) || 0)
                  }
                  className={inputCls}
                />
              </div>
            </div>
          </div>

          <div className="bg-slate-900/50 border border-slate-800 rounded-lg p-2.5 space-y-1.5">
            <div className="text-[11px] font-semibold text-rose-300">Sequence Stress Regime</div>
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">Applied at Retirement Year 1</label>
              <select
                value={plan.stress_regime ?? "none"}
                onChange={(e) => {
                  const reg = e.target.value as EndgameStressRegime;
                  onChange({
                    ...plan,
                    stress_regime: reg,
                    stress_year1_crash_pct: reg === "year1_crash" ? -30.0 : 0.0,
                  });
                }}
                className={inputCls}
              >
                <option value="none">Normal (Randomized Monte Carlo)</option>
                <option value="year1_crash">Year-1 Market Crash (-30%)</option>
                <option value="stagflation_1966">1966–1980 Stagflation</option>
                <option value="dotcom_2000">2000–2009 Lost Decade</option>
                <option value="gfc_2008">2008–2012 GFC Shock</option>
              </select>
            </div>
          </div>
        </div>
      </section>

      {/* 2. Accounts & Tax Buckets (with Alpha Sync) */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Wallet className="w-4 h-4 text-emerald-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Retirement Accounts &amp; Tax Buckets ({plan.accounts.length})
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {alphaLive.total_value > 0 && (
              <button
                type="button"
                onClick={onNavigatePortfolio}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-[11px] text-emerald-300 hover:bg-emerald-500/20"
              >
                <RefreshCw className="w-3 h-3" />
                Alpha Portfolio Live: ${alphaLive.total_value.toLocaleString("en-US", { maximumFractionDigits: 0 })} ({alphaLive.portfolio_yield_pct.toFixed(2)}% yld
                {(alphaLive.annual_cash_interest ?? 0) > 0 && alphaLive.cash_apy_pct
                  ? ` · incl. ${alphaLive.cash_apy_pct.toFixed(2)}% cash`
                  : ""}
                )
              </button>
            )}
            <button
              type="button"
              onClick={addAccount}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-xs font-semibold text-cyan-200"
            >
              <Plus className="w-3.5 h-3.5" /> Add Account
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-2 px-2 text-left">Account Name</th>
                <th className="py-2 px-2 text-left">Bucket</th>
                <th className="py-2 px-2 text-left">Owner</th>
                <th className="py-2 px-2 text-right">Balance ($)</th>
                <th className="py-2 px-2 text-right">Contrib ($/yr)</th>
                <th className="py-2 px-2 text-right">Match ($/yr)</th>
                <th className="py-2 px-2 text-right">Div Yld %</th>
                <th className="py-2 px-2 text-right">Basis %</th>
                <th className="py-2 px-2 text-center">Alpha Sync</th>
                <th className="py-2 px-2 text-right"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {plan.accounts.map((acc, idx) => {
                const isLiveSynced =
                  acc.sync_with_alpha && (alphaLive.holding_count > 0 || alphaLive.total_value > 0);
                return (
                  <tr key={acc.id} className="hover:bg-slate-800/30">
                    <td className="py-2 px-2 min-w-[170px]">
                      <input
                        type="text"
                        value={acc.name}
                        onChange={(e) => updateAccount(idx, { name: e.target.value })}
                        className={inputCls}
                      />
                    </td>
                    <td className="py-2 px-2 min-w-[110px]">
                      <select
                        value={acc.account_type}
                        onChange={(e) =>
                          updateAccount(idx, { account_type: e.target.value as EndgameAccountType })
                        }
                        className={inputCls}
                      >
                        <option value="taxable">Taxable</option>
                        <option value="traditional">Traditional</option>
                        <option value="roth">Roth</option>
                        <option value="hsa">HSA</option>
                        <option value="cash">Cash / HYSA</option>
                      </select>
                    </td>
                    <td className="py-2 px-2 min-w-[96px]">
                      <select
                        value={acc.owner}
                        onChange={(e) =>
                          updateAccount(idx, { owner: e.target.value as EndgameAccountOwner })
                        }
                        className={inputCls}
                      >
                        <option value="primary">{plan.primary_name}</option>
                        <option value="spouse">{plan.spouse_name}</option>
                        <option value="joint">Joint</option>
                      </select>
                    </td>
                    <td className="py-2 px-2 w-28">
                      <input
                        type="number"
                        min={0}
                        step="1000"
                        disabled={isLiveSynced}
                        value={isLiveSynced ? Math.round(alphaLive.total_value) : acc.balance}
                        onChange={(e) => updateAccount(idx, { balance: Number(e.target.value) || 0 })}
                        className={`${inputCls} text-right ${isLiveSynced ? "opacity-60 border-emerald-500/40" : ""}`}
                        title={isLiveSynced ? "Live synced with Alpha Portfolio" : undefined}
                      />
                    </td>
                    <td className="py-2 px-2 w-24">
                      <input
                        type="number"
                        min={0}
                        step="500"
                        value={acc.annual_contribution}
                        onChange={(e) =>
                          updateAccount(idx, { annual_contribution: Number(e.target.value) || 0 })
                        }
                        className={`${inputCls} text-right`}
                      />
                    </td>
                    <td className="py-2 px-2 w-24">
                      <input
                        type="number"
                        min={0}
                        step="500"
                        value={acc.employer_match}
                        onChange={(e) =>
                          updateAccount(idx, { employer_match: Number(e.target.value) || 0 })
                        }
                        className={`${inputCls} text-right`}
                      />
                    </td>
                    <td className="py-2 px-2 w-20">
                      <input
                        type="number"
                        min={0}
                        max={20}
                        step="0.1"
                        disabled={isLiveSynced && alphaLive.portfolio_yield_pct > 0}
                        value={
                          isLiveSynced && alphaLive.portfolio_yield_pct > 0
                            ? Number(alphaLive.portfolio_yield_pct.toFixed(2))
                            : acc.dividend_yield_pct
                        }
                        onChange={(e) =>
                          updateAccount(idx, { dividend_yield_pct: Number(e.target.value) || 0 })
                        }
                        className={`${inputCls} text-right`}
                      />
                    </td>
                    <td className="py-2 px-2 w-20">
                      <input
                        type="number"
                        min={0}
                        max={100}
                        step="5"
                        disabled={acc.account_type !== "taxable"}
                        value={acc.cost_basis_pct}
                        onChange={(e) =>
                          updateAccount(idx, { cost_basis_pct: Number(e.target.value) || 0 })
                        }
                        className={`${inputCls} text-right ${acc.account_type !== "taxable" ? "opacity-40" : ""}`}
                      />
                    </td>
                    <td className="py-2 px-2 text-center">
                      <input
                        type="checkbox"
                        checked={acc.sync_with_alpha}
                        onChange={(e) =>
                          updateAccount(idx, { sync_with_alpha: e.target.checked })
                        }
                        className="rounded border-slate-600 bg-slate-950 text-emerald-500"
                        title="Sync live balance & dividend yield from Alpha Portfolio"
                      />
                    </td>
                    <td className="py-2 px-2 text-right">
                      <button
                        type="button"
                        onClick={() => removeAccount(idx)}
                        className="p-1 text-slate-500 hover:text-rose-400"
                        title="Remove account"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* 3. Dual Social Security Claiming Optimizer (62-70 Sliders) */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-indigo-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Dual Social Security Strategy (Married Filing Jointly)
            </h3>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="text-slate-400">Assumed SS COLA %:</span>
            <input
              type="number"
              step="0.1"
              min={0}
              max={10}
              value={plan.ss_cola_pct}
              onChange={(e) => updateField("ss_cola_pct", Number(e.target.value) || 0)}
              className="w-20 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100 text-right tabular-nums"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[
            {
              label: plan.primary_name,
              fraVal: plan.primary_ss_fra_monthly,
              claimAge: plan.primary_ss_claim_age,
              onFra: (v: number) => updateField("primary_ss_fra_monthly", v),
              onAge: (v: number) => updateField("primary_ss_claim_age", v),
            },
            {
              label: plan.spouse_name,
              fraVal: plan.spouse_ss_fra_monthly,
              claimAge: plan.spouse_ss_claim_age,
              onFra: (v: number) => updateField("spouse_ss_fra_monthly", v),
              onAge: (v: number) => updateField("spouse_ss_claim_age", v),
            },
          ].map((ss, idx) => {
            const atClaim = previewMonthlySs(ss.fraVal, ss.claimAge);
            return (
              <div
                key={idx}
                className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-2.5 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-200">{ss.label} Social Security</span>
                  <span className="text-indigo-300 font-semibold tabular-nums">
                    ${atClaim.toLocaleString("en-US", { maximumFractionDigits: 0 })}/mo at {ss.claimAge}
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-3 items-center">
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">Est. FRA (Age 67) $/mo</label>
                    <input
                      type="number"
                      min={0}
                      max={10000}
                      step="50"
                      value={ss.fraVal}
                      onChange={(e) => ss.onFra(Number(e.target.value) || 0)}
                      className={inputCls}
                    />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[10px] text-slate-400">
                      <span>Claim Age</span>
                      <span className="font-bold text-cyan-300">{ss.claimAge}</span>
                    </div>
                    <input
                      type="range"
                      min={62}
                      max={70}
                      step={1}
                      value={ss.claimAge}
                      onChange={(e) => ss.onAge(Number(e.target.value))}
                      className="w-full accent-cyan-400"
                    />
                  </div>
                </div>
                <div className="flex justify-between text-[10px] text-slate-500 tabular-nums pt-0.5">
                  <span>Age 62: ${previewMonthlySs(ss.fraVal, 62).toFixed(0)}/mo</span>
                  <span>Age 67: ${ss.fraVal.toFixed(0)}/mo</span>
                  <span>Age 70: ${previewMonthlySs(ss.fraVal, 70).toFixed(0)}/mo</span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* 3b. Dual Fixed-Benefit Pensions */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Landmark className="w-4 h-4 text-purple-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Dual Fixed-Benefit Pensions (Married Filing Jointly)
            </h3>
          </div>
          <span className="text-[11px] text-slate-400 tabular-nums">
            Combined Fixed:{" "}
            <strong className="text-purple-300">
              $
              {(
                (plan.primary_pension_monthly ?? 0) +
                (plan.spouse_pension_monthly ?? 0)
              ).toLocaleString("en-US", { maximumFractionDigits: 0 })}
              /mo
            </strong>{" "}
            ($
            {(
              ((plan.primary_pension_monthly ?? 0) +
                (plan.spouse_pension_monthly ?? 0)) *
              12
            ).toLocaleString("en-US", { maximumFractionDigits: 0 })}
            /yr)
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[
            {
              label: plan.primary_name,
              currentAge: plan.primary_age,
              monthly: plan.primary_pension_monthly ?? 0,
              startAge: plan.primary_pension_start_age ?? 62,
              cola: plan.primary_pension_cola_pct ?? 0,
              survivor: plan.primary_pension_survivor_pct ?? 50,
              onMonthly: (v: number) => updateField("primary_pension_monthly", v),
              onStartAge: (v: number) => updateField("primary_pension_start_age", v),
              onCola: (v: number) => updateField("primary_pension_cola_pct", v),
              onSurvivor: (v: number) => updateField("primary_pension_survivor_pct", v),
            },
            {
              label: plan.spouse_name,
              currentAge: plan.spouse_age,
              monthly: plan.spouse_pension_monthly ?? 0,
              startAge: plan.spouse_pension_start_age ?? 62,
              cola: plan.spouse_pension_cola_pct ?? 0,
              survivor: plan.spouse_pension_survivor_pct ?? 50,
              onMonthly: (v: number) => updateField("spouse_pension_monthly", v),
              onStartAge: (v: number) => updateField("spouse_pension_start_age", v),
              onCola: (v: number) => updateField("spouse_pension_cola_pct", v),
              onSurvivor: (v: number) => updateField("spouse_pension_survivor_pct", v),
            },
          ].map((pen, idx) => {
            const yrsWait = Math.max(0, pen.startAge - pen.currentAge);
            const infFactor = Math.pow(1 + (plan.inflation_pct || 0) / 100, yrsWait);
            const annualNom = pen.monthly * 12;
            const annualRealAtStart = infFactor > 0 ? annualNom / infFactor : annualNom;
            return (
              <div
                key={idx}
                className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-2.5 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-200">{pen.label} Pension</span>
                  <span className="text-purple-300 font-semibold tabular-nums">
                    ${annualNom.toLocaleString("en-US", { maximumFractionDigits: 0 })}/yr starting age{" "}
                    {pen.startAge}
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">Benefit ($/mo)</label>
                    <input
                      type="number"
                      min={0}
                      max={50000}
                      step="100"
                      value={pen.monthly}
                      onChange={(e) => pen.onMonthly(Number(e.target.value) || 0)}
                      className={inputCls}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">Start Age</label>
                    <input
                      type="number"
                      min={40}
                      max={80}
                      value={pen.startAge}
                      onChange={(e) => pen.onStartAge(Number(e.target.value) || 62)}
                      className={inputCls}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">COLA % (0=Fixed)</label>
                    <input
                      type="number"
                      min={0}
                      max={10}
                      step="0.25"
                      value={pen.cola}
                      onChange={(e) => pen.onCola(Number(e.target.value) || 0)}
                      className={inputCls}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-slate-400">Survivor %</label>
                    <select
                      value={pen.survivor}
                      onChange={(e) => pen.onSurvivor(Number(e.target.value))}
                      className={inputCls}
                    >
                      <option value={0}>0% Single Life</option>
                      <option value={50}>50% J&amp;S</option>
                      <option value={75}>75% J&amp;S</option>
                      <option value={100}>100% J&amp;S</option>
                    </select>
                  </div>
                </div>
                {pen.monthly > 0 && (
                  <div className="text-[10px] text-slate-400 tabular-nums">
                    Purchasing power at age {pen.startAge}: ~
                    <strong className="text-slate-200">
                      ${annualRealAtStart.toLocaleString("en-US", { maximumFractionDigits: 0 })}/yr
                    </strong>{" "}
                    in today&apos;s $
                    {pen.cola === 0 ? " (fixed nominal — erodes with inflation)" : ""}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* 3c. Primary Home & Buy/Sell Downsizing */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Home className="w-4 h-4 text-amber-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Primary Home &amp; Downsizing (Buy / Sell)
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-[11px] text-slate-400 tabular-nums">
              Current Equity:{" "}
              <strong className="text-amber-300">
                $
                {Math.max(
                  0,
                  (plan.home_current_value ?? 0) - (plan.home_mortgage_balance ?? 0)
                ).toLocaleString("en-US", { maximumFractionDigits: 0 })}
              </strong>
            </span>
            <label className="inline-flex items-center gap-1.5 text-slate-200 font-semibold cursor-pointer select-none">
              <input
                type="checkbox"
                checked={Boolean(plan.home_downsize_enabled)}
                onChange={(e) => updateField("home_downsize_enabled", e.target.checked)}
                className="rounded border-slate-600 bg-slate-950 text-amber-400"
              />
              Plan to Sell / Downsize Primary Home
            </label>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Current Home Value ($)</label>
            <input
              type="number"
              min={0}
              step="10000"
              value={plan.home_current_value ?? 0}
              onChange={(e) => updateField("home_current_value", Number(e.target.value) || 0)}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400" title="Used with MFJ $500k Sec. 121 capital gains exclusion">
              Purchase Cost Basis ($)
            </label>
            <input
              type="number"
              min={0}
              step="10000"
              value={plan.home_cost_basis ?? 0}
              onChange={(e) => updateField("home_cost_basis", Number(e.target.value) || 0)}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Mortgage Balance ($)</label>
            <input
              type="number"
              min={0}
              step="5000"
              value={plan.home_mortgage_balance ?? 0}
              onChange={(e) => updateField("home_mortgage_balance", Number(e.target.value) || 0)}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Mortgage Rate %</label>
            <input
              type="number"
              min={0}
              max={15}
              step="0.125"
              value={plan.home_mortgage_rate_pct ?? 4.5}
              onChange={(e) => updateField("home_mortgage_rate_pct", Number(e.target.value) || 0)}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Years Left</label>
            <input
              type="number"
              min={0}
              max={40}
              value={plan.home_mortgage_years_left ?? 15}
              onChange={(e) => updateField("home_mortgage_years_left", Number(e.target.value) || 0)}
              className={inputCls}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-slate-400">Home Apprec %/yr</label>
            <input
              type="number"
              min={-5}
              max={15}
              step="0.25"
              value={plan.home_appreciation_pct ?? 3.0}
              onChange={(e) => updateField("home_appreciation_pct", Number(e.target.value) || 0)}
              className={inputCls}
            />
          </div>
        </div>

        {plan.home_downsize_enabled && (() => {
          const yrsToMove = Math.max(0, (plan.home_downsize_age ?? 65) - plan.primary_age);
          const apprFactor = Math.pow(1 + (plan.home_appreciation_pct ?? 3) / 100, yrsToMove);
          const estSale = (plan.home_current_value ?? 0) * apprFactor;
          const estNetSale = estSale * (1 - (plan.home_selling_cost_pct ?? 6) / 100);
          const basis = plan.home_cost_basis ?? 0;
          const estTaxableGain =
            basis > 0 && estNetSale > basis ? Math.max(0, estNetSale - basis - 500000) : 0;
          const estReplOutlay =
            (plan.home_replacement_price_today ?? 0) *
            apprFactor *
            (1 + (plan.home_buy_closing_cost_pct ?? 2) / 100);

          return (
            <div className="pt-2 border-t border-slate-800/80 space-y-2.5">
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                <div className="space-y-1">
                  <label className="text-[10px] text-slate-400">Sell / Move Age ({plan.primary_name})</label>
                  <input
                    type="number"
                    min={25}
                    max={105}
                    value={plan.home_downsize_age ?? 65}
                    onChange={(e) => updateField("home_downsize_age", Number(e.target.value) || 65)}
                    className={inputCls}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-slate-400">Replacement Price (Today&apos;s $, 0=Rent)</label>
                  <input
                    type="number"
                    min={0}
                    step="10000"
                    value={plan.home_replacement_price_today ?? 0}
                    onChange={(e) =>
                      updateField("home_replacement_price_today", Number(e.target.value) || 0)
                    }
                    className={inputCls}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-slate-400">Selling Costs %</label>
                  <input
                    type="number"
                    min={0}
                    max={15}
                    step="0.5"
                    value={plan.home_selling_cost_pct ?? 6}
                    onChange={(e) => updateField("home_selling_cost_pct", Number(e.target.value) || 0)}
                    className={inputCls}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-slate-400">Buy Closing %</label>
                  <input
                    type="number"
                    min={0}
                    max={10}
                    step="0.25"
                    value={plan.home_buy_closing_cost_pct ?? 2}
                    onChange={(e) =>
                      updateField("home_buy_closing_cost_pct", Number(e.target.value) || 0)
                    }
                    className={inputCls}
                  />
                </div>
                <div className="space-y-1">
                  <label
                    className="text-[10px] text-slate-400"
                    title="Negative = annual tax/maint/utilities savings; positive = higher cost or rent"
                  >
                    Post-Move Expense Δ ($/yr)
                  </label>
                  <input
                    type="number"
                    step="1000"
                    value={plan.home_annual_expense_delta_today ?? 0}
                    onChange={(e) =>
                      updateField("home_annual_expense_delta_today", Number(e.target.value) || 0)
                    }
                    className={inputCls}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400 tabular-nums bg-slate-900/60 border border-slate-800 rounded-lg px-3 py-2">
                <span>
                  Est. Sale @ {plan.home_downsize_age}:{" "}
                  <strong className="text-slate-200">
                    ${estSale.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                  </strong>
                </span>
                <span>
                  Replacement Cash Outlay:{" "}
                  <strong className="text-slate-200">
                    ${estReplOutlay.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                  </strong>
                </span>
                <span>
                  Gain Above $500k MFJ Excl.:{" "}
                  <strong className={estTaxableGain > 0 ? "text-amber-300" : "text-emerald-300"}>
                    ${estTaxableGain.toLocaleString("en-US", { maximumFractionDigits: 0 })}
                  </strong>
                </span>
              </div>
            </div>
          );
        })()}
      </section>

      {/* 4. Spending Phases, Healthcare Bridge, Additional Income & Milestones */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Spending Phases &amp; Healthcare Bridge (Today&apos;s $)
          </h3>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">Base Living Spend ($/yr)</label>
              <input
                type="number"
                min={0}
                step="2000"
                value={plan.base_annual_spending}
                onChange={(e) => updateField("base_annual_spending", Number(e.target.value) || 0)}
                className={inputCls}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">Pre-65 Healthcare ($/person)</label>
              <input
                type="number"
                min={0}
                step="500"
                value={plan.pre65_healthcare_per_person}
                onChange={(e) =>
                  updateField("pre65_healthcare_per_person", Number(e.target.value) || 0)
                }
                className={inputCls}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">Medicare 65+ ($/person)</label>
              <input
                type="number"
                min={0}
                step="250"
                value={plan.medicare_per_person}
                onChange={(e) => updateField("medicare_per_person", Number(e.target.value) || 0)}
                className={inputCls}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">Go-Go Multiplier (Early)</label>
              <input
                type="number"
                step="0.02"
                min={0.5}
                max={1.6}
                value={plan.go_go_multiplier}
                onChange={(e) => updateField("go_go_multiplier", Number(e.target.value) || 1)}
                className={inputCls}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">
                Slow-Go Mult (Age {plan.slow_go_age}+)
              </label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.02"
                  min={0.4}
                  max={1.5}
                  value={plan.slow_go_multiplier}
                  onChange={(e) => updateField("slow_go_multiplier", Number(e.target.value) || 0.9)}
                  className={inputCls}
                />
                <input
                  type="number"
                  min={55}
                  max={95}
                  value={plan.slow_go_age}
                  onChange={(e) => updateField("slow_go_age", Number(e.target.value) || 75)}
                  className="w-16 px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 tabular-nums"
                  title="Slow-Go start age"
                />
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-[10px] text-slate-400">
                No-Go Mult (Age {plan.no_go_age}+)
              </label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.02"
                  min={0.4}
                  max={1.5}
                  value={plan.no_go_multiplier}
                  onChange={(e) => updateField("no_go_multiplier", Number(e.target.value) || 0.8)}
                  className={inputCls}
                />
                <input
                  type="number"
                  min={60}
                  max={105}
                  value={plan.no_go_age}
                  onChange={(e) => updateField("no_go_age", Number(e.target.value) || 85)}
                  className="w-16 px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 tabular-nums"
                  title="No-Go start age"
                />
              </div>
            </div>
          </div>
        </section>

        {/* Additional Income & One-Time Milestones */}
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Pensions, Rentals &amp; One-Time Milestones
            </h3>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={addIncomeStream}
                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200"
              >
                <Plus className="w-3 h-3" /> Income
              </button>
              <button
                type="button"
                onClick={addMilestone}
                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200"
              >
                <Plus className="w-3 h-3" /> Milestone
              </button>
            </div>
          </div>

          <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
            {plan.income_streams.map((inc, idx) => (
              <div
                key={inc.id}
                className="grid grid-cols-12 gap-1.5 items-center bg-slate-900/50 border border-slate-800 rounded-lg p-2"
              >
                <input
                  type="text"
                  value={inc.name}
                  onChange={(e) => updateIncomeStream(idx, { name: e.target.value })}
                  className={`${inputCls} col-span-4`}
                  placeholder="Income name"
                />
                <input
                  type="number"
                  min={0}
                  step="1000"
                  value={inc.annual_amount}
                  onChange={(e) =>
                    updateIncomeStream(idx, { annual_amount: Number(e.target.value) || 0 })
                  }
                  className={`${inputCls} col-span-3 text-right`}
                  title="Annual amount ($)"
                />
                <input
                  type="number"
                  min={18}
                  max={100}
                  value={inc.start_age}
                  onChange={(e) =>
                    updateIncomeStream(idx, { start_age: Number(e.target.value) || 60 })
                  }
                  className={`${inputCls} col-span-2 text-center`}
                  title="Start age"
                />
                <input
                  type="number"
                  min={18}
                  max={110}
                  value={inc.end_age}
                  onChange={(e) =>
                    updateIncomeStream(idx, { end_age: Number(e.target.value) || 90 })
                  }
                  className={`${inputCls} col-span-2 text-center`}
                  title="End age"
                />
                <button
                  type="button"
                  onClick={() => removeIncomeStream(idx)}
                  className="col-span-1 flex justify-end text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}

            {plan.milestones.map((ms, idx) => (
              <div
                key={ms.id}
                className="grid grid-cols-12 gap-1.5 items-center bg-slate-900/50 border border-slate-800 rounded-lg p-2"
              >
                <input
                  type="text"
                  value={ms.name}
                  onChange={(e) => updateMilestone(idx, { name: e.target.value })}
                  className={`${inputCls} col-span-5`}
                  placeholder="Expense (+) or Windfall (-)"
                />
                <input
                  type="number"
                  step="5000"
                  value={ms.amount}
                  onChange={(e) => updateMilestone(idx, { amount: Number(e.target.value) || 0 })}
                  className={`${inputCls} col-span-3 text-right`}
                  title="Positive = Expense, Negative = Windfall"
                />
                <input
                  type="number"
                  min={18}
                  max={110}
                  value={ms.primary_age}
                  onChange={(e) =>
                    updateMilestone(idx, { primary_age: Number(e.target.value) || 65 })
                  }
                  className={`${inputCls} col-span-3 text-center`}
                  title="Primary spouse age"
                />
                <button
                  type="button"
                  onClick={() => removeMilestone(idx)}
                  className="col-span-1 flex justify-end text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}

            {plan.income_streams.length === 0 && plan.milestones.length === 0 && (
              <div className="py-5 text-center text-slate-500">
                Add pensions, rental income, consulting, or one-time milestones (remodels, college, downsizing windfalls).
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
