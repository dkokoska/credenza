import Guardrails.Types

namespace Guardrails

/-- Remaining cash after executing the proposed buy. -/
def cashAfterBuy (inp : PortfolioTradeInput) : Int :=
  inp.cashCents - (inp.tradeAmountCents : Int)

/-- True iff post-trade cash remains >= the non-negative cash buffer floor. -/
def cashSafe (inp : PortfolioTradeInput) : Bool :=
  decide (cashAfterBuy inp >= inp.minCashBufferCents ∧ inp.minCashBufferCents >= 0)

/--
True iff post-trade position value stays within `maxPositionBps` of total portfolio value.
Uses exact cross-multiplication (`* 10000`) to avoid integer-division truncation bugs.
-/
def positionWeightOk (inp : PortfolioTradeInput) : Bool :=
  decide ((inp.existingPositionCents + inp.tradeAmountCents) * 10000 <=
    inp.portfolioTotalCents * inp.maxPositionBps)

/-- True iff a long trade plan satisfies strictly positive `stop < entry < target`. -/
def planGeometryOk (p : TradePlanInput) : Bool :=
  decide (0 < p.stopCents ∧ p.stopCents < p.entryCents ∧ p.entryCents < p.targetCents)

/--
True iff reward-to-risk satisfies `(target - entry) / (entry - stop) >= minRrBps / 10000`,
checked via exact cross-multiplication.
-/
def planRrOk (p : TradePlanInput) : Bool :=
  decide (p.entryCents > p.stopCents ∧
    (p.targetCents - p.entryCents) * 10000 >= (p.entryCents - p.stopCents) * p.minRrBps)

/-- Evaluate all portfolio trade guardrails on exact integer inputs. -/
def checkTrade (inp : PortfolioTradeInput) : GuardrailResult :=
  let vCash :=
    if cashSafe inp then []
    else [{
      rule := "cash_buffer"
      message := s!"Post-trade cash ({cashAfterBuy inp}c) breaches minimum cash buffer ({inp.minCashBufferCents}c)."
      theoremRef := "cashSafe_respects_buffer"
    }]
  let vWeight :=
    if positionWeightOk inp then []
    else [{
      rule := "max_position_weight"
      message := s!"{inp.symbol} post-trade size ({inp.existingPositionCents + inp.tradeAmountCents}c) exceeds {inp.maxPositionBps} bps cap of {inp.portfolioTotalCents}c."
      theoremRef := "positionWeightOk_respects_cap"
    }]
  let all := vCash ++ vWeight
  { passed := all.isEmpty, violations := all }

/-- Evaluate stop/target geometry and minimum reward-to-risk guardrails. -/
def checkTradePlan (p : TradePlanInput) : GuardrailResult :=
  let vGeom :=
    if planGeometryOk p then []
    else [{
      rule := "plan_geometry"
      message := s!"Trade plan must satisfy 0 < stop ({p.stopCents}c) < entry ({p.entryCents}c) < target ({p.targetCents}c)."
      theoremRef := "planGeometryOk_implies_stop_lt_target"
    }]
  let vRr :=
    if planRrOk p then []
    else [{
      rule := "min_reward_risk"
      message := s!"Trade plan reward/risk falls below {p.minRrBps} bps minimum."
      theoremRef := "planRrOk_2x_implies_double_reward"
    }]
  let all := vGeom ++ vRr
  { passed := all.isEmpty, violations := all }

/-- True iff Endgame cash reserve is non-negative and covers at least `minCashMonths` of spend. -/
def endgameCashBufferOk (e : EndgameWithdrawalInput) : Bool :=
  decide (e.cashReserveCents * 12 >= (e.annualSpendCents : Int) * (e.minCashMonths : Int) ∧
    e.cashReserveCents >= 0)

/-- True iff projected MAGI plus Roth conversion stays at or below the IRMAA cliff. -/
def irmaaSafe (e : EndgameWithdrawalInput) : Bool :=
  decide (e.projectedMagiCents + e.rothConversionCents <= e.irmaaCliffCents)

/-- Evaluate Endgame retirement cash-buffer and IRMAA cliff guardrails. -/
def checkEndgame (e : EndgameWithdrawalInput) : GuardrailResult :=
  let vBuf :=
    if endgameCashBufferOk e then []
    else [{
      rule := "endgame_cash_buffer"
      message := s!"Cash reserve ({e.cashReserveCents}c) falls below {e.minCashMonths} months of spend ({e.annualSpendCents}c/yr)."
      theoremRef := "endgameCashBufferOk_24m_implies_two_years"
    }]
  let vIrmaa :=
    if irmaaSafe e then []
    else [{
      rule := "irmaa_cliff"
      message := s!"MAGI + Roth conversion ({e.projectedMagiCents + e.rothConversionCents}c) exceeds IRMAA cliff ({e.irmaaCliffCents}c)."
      theoremRef := "checkEndgame_sound"
    }]
  let all := vBuf ++ vIrmaa
  { passed := all.isEmpty, violations := all }

end Guardrails
