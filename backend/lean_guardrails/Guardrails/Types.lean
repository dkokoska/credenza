namespace Guardrails

/-- Exact integer/cent representation of a proposed buy trade against portfolio limits. -/
structure PortfolioTradeInput where
  symbol : String
  cashCents : Int
  portfolioTotalCents : Nat
  existingPositionCents : Nat
  tradeAmountCents : Nat
  maxPositionBps : Nat
  minCashBufferCents : Int
  deriving Repr, BEq

/-- Exact integer/cent representation of a trade entry/stop/target plan. -/
structure TradePlanInput where
  entryCents : Nat
  stopCents : Nat
  targetCents : Nat
  minRrBps : Nat
  deriving Repr, BEq

/-- Exact integer/cent representation of an Endgame cash-buffer & IRMAA cliff check. -/
structure EndgameWithdrawalInput where
  cashReserveCents : Int
  annualSpendCents : Nat
  minCashMonths : Nat
  projectedMagiCents : Nat
  rothConversionCents : Nat
  irmaaCliffCents : Nat
  deriving Repr, BEq

/-- Structured failure explaining which rule & formally proved theorem were violated. -/
structure GuardrailViolation where
  rule : String
  message : String
  theoremRef : String
  deriving Repr, BEq

/-- Top-level guardrail verdict returned to Credenza. -/
structure GuardrailResult where
  passed : Bool
  violations : List GuardrailViolation
  deriving Repr, BEq

end Guardrails
