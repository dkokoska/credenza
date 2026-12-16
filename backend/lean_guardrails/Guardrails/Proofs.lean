import Guardrails.Types
import Guardrails.Rules

namespace Guardrails

/--
Worked Example:
If `cashSafe inp = true`, then `cashAfterBuy inp >= 0`.

How it works:
- `simp only [cashSafe, decide_eq_true_eq] at h` unfolds `cashSafe` and turns
  `decide (...) = true` in hypothesis `h` into a logical inequality we can reason with.
- `omega` solves linear integer & natural-number arithmetic goals automatically.
-/
theorem cashSafe_implies_nonneg (inp : PortfolioTradeInput) (h : cashSafe inp = true) :
    cashAfterBuy inp >= 0 := by
  simp only [cashSafe, decide_eq_true_eq] at h
  omega

/-!
## Lesson 1 Exercises
Open this file in VS Code (`Ctrl+Shift+Enter` for the Lean InfoView panel),
click inside each `sorry`, and replace it with a working proof!
-/

/-- Exercise 1: Prove that `cashSafe` keeps post-trade cash at or above `minCashBufferCents`. -/
theorem cashSafe_respects_buffer (inp : PortfolioTradeInput) (h : cashSafe inp = true) :
    cashAfterBuy inp >= inp.minCashBufferCents := by
  simp only [cashSafe, decide_eq_true_eq] at h
  omega

/-- Exercise 2: Prove that `positionWeightOk` enforces the cross-multiplied basis-point cap. -/
theorem positionWeightOk_respects_cap (inp : PortfolioTradeInput) (h : positionWeightOk inp = true) :
    (inp.existingPositionCents + inp.tradeAmountCents) * 10000 <=
      inp.portfolioTotalCents * inp.maxPositionBps := by
  simp only [positionWeightOk, decide_eq_true_eq] at h
  omega


/-- Exercise 3: Prove transitivity of `stop < entry < target` geometry. -/
theorem planGeometryOk_implies_stop_lt_target (p : TradePlanInput) (h : planGeometryOk p = true) :
    p.stopCents < p.targetCents := by
  simp only [planGeometryOk, decide_eq_true_eq] at h
  omega

/-- Exercise 4: Specialize `planRrOk` for a 2.0x (`20000` bps) reward-to-risk minimum. -/
theorem planRrOk_2x_implies_double_reward
    (p : TradePlanInput) (h : planRrOk p = true) (hrr : p.minRrBps = 20000) :
    p.targetCents - p.entryCents >= 2 * (p.entryCents - p.stopCents) := by
  simp only [planRrOk, decide_eq_true_eq] at h
  rw [hrr] at h
  omega

/-!
## Lesson 2: Composite Soundness & Endgame Guardrails
In Lesson 1 you proved properties about single `Bool` checks.
Now we prove **composite soundness** across full `checkTrade` / `checkTradePlan` / `checkEndgame`
functions, and reuse earlier theorems as building blocks!

New tactics used below:
- `unfold fn at h` expands a `def` like `checkTrade` without running arbitrary `simp` lemmas.
- `cases hX : expr` splits into the `false` and `true` branches while recording equation `hX`.
- `constructor` splits an `A ∧ B` goal into two subgoals (`·` focuses each bullet).
- `have h1 := someTheorem arg proof` invokes a theorem you already proved!
-/

/--
Worked Example 2:
If `checkTrade inp` returns `passed = true`, both individual checks must be `true`.
-/
theorem checkTrade_passed_implies_both_ok (inp : PortfolioTradeInput)
    (h : (checkTrade inp).passed = true) :
    cashSafe inp = true ∧ positionWeightOk inp = true := by
  unfold checkTrade at h
  cases hCash : cashSafe inp <;> cases hWeight : positionWeightOk inp
  · simp [hCash, hWeight] at h
  · simp [hCash, hWeight] at h
  · simp [hCash, hWeight] at h
  · constructor
    · rfl
    · rfl

/-- Exercise 5: End-to-end soundness of `checkTrade` by composing Worked Example 2 + Lesson 1 theorems. -/
theorem checkTrade_sound (inp : PortfolioTradeInput) (h : (checkTrade inp).passed = true) :
    cashAfterBuy inp >= inp.minCashBufferCents ∧
      (inp.existingPositionCents + inp.tradeAmountCents) * 10000 <=
        inp.portfolioTotalCents * inp.maxPositionBps := by
        have ⟨hCash, hWeight⟩    := checkTrade_passed_implies_both_ok inp h
        constructor
        exact cashSafe_respects_buffer inp hCash
        exact positionWeightOk_respects_cap inp hWeight
  -- Hint:
  -- 1. `have ⟨hCash, hWeight⟩ := checkTrade_passed_implies_both_ok inp h`
  -- 2. `constructor`
  -- 3. Reuse `cashSafe_respects_buffer inp hCash` and `positionWeightOk_respects_cap inp hWeight` (`exact ...`)


/-- Exercise 6: If `checkTradePlan p` passes, prove `p.stopCents < p.targetCents`. -/
theorem checkTradePlan_passed_implies_stop_lt_target (p : TradePlanInput)
    (h : (checkTradePlan p).passed = true) :
    p.stopCents < p.targetCents := by
    unfold checkTradePlan at h
    cases hGeom : planGeometryOk p
    simp [hGeom] at h
    exact planGeometryOk_implies_stop_lt_target p hGeom
  -- Hint:
  -- 1. `unfold checkTradePlan at h`
  -- 2. `cases hGeom : planGeometryOk p`
  -- 3. In `false` branch: `simp [hGeom] at h` closes the contradiction!
  -- 4. In `true` branch: reuse `exact planGeometryOk_implies_stop_lt_target p hGeom`


/-- Exercise 7: Prove a 24-month Endgame cash buffer guarantees at least 2x annual spend in reserve. -/
theorem endgameCashBufferOk_24m_implies_two_years (e : EndgameWithdrawalInput)
    (h : endgameCashBufferOk e = true) (hm : e.minCashMonths = 24) :
    e.cashReserveCents >= 2 * (e.annualSpendCents : Int) := by
    simp only [endgameCashBufferOk, decide_eq_true_eq] at h
    rw [hm] at h
    omega
  -- Hint: Same pattern as Exercise 4: `simp only [endgameCashBufferOk, decide_eq_true_eq] at h`, `rw [hm] at h`, `omega`

/-- Exercise 8: End-to-end soundness of `checkEndgame` (cash reserve >= 0 AND Roth + MAGI <= IRMAA cliff). -/
theorem checkEndgame_sound (e : EndgameWithdrawalInput) (h : (checkEndgame e).passed = true) :
    e.cashReserveCents >= 0 ∧ e.projectedMagiCents + e.rothConversionCents <= e.irmaaCliffCents := by
    unfold checkEndgame at h
    cases hBuf : endgameCashBufferOk e <;> cases hIrmaa : irmaaSafe e
    · simp [hBuf, hIrmaa] at h
    · simp [hBuf, hIrmaa] at h
    · simp [hBuf, hIrmaa] at h
    · constructor
      · simp only [endgameCashBufferOk, irmaaSafe, decide_eq_true_eq] at hBuf hIrmaa
        omega
      · simp only [endgameCashBufferOk, irmaaSafe, decide_eq_true_eq] at hBuf hIrmaa
        omega
  -- Hint:
  -- 1. `unfold checkEndgame at h`
  -- 2. `cases hBuf : endgameCashBufferOk e <;> cases hIrmaa : irmaaSafe e`
  -- 3. Close the 3 failing branches with `· simp [hBuf, hIrmaa] at h`
  -- 4. In the `true/true` branch: unfold both checks in `hBuf` & `hIrmaa` with
  --    `simp only [endgameCashBufferOk, irmaaSafe, decide_eq_true_eq] at hBuf hIrmaa`
  --    then `omega` (or `constructor <;> omega`)!

end Guardrails
