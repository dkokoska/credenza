import Lean.Data.Json
import Guardrails

open Lean (Json)
open Guardrails

private def parseIntField (obj : Json) (key : String) (default : Int := 0) : Int :=
  match obj.getObjVal? key with
  | Except.ok v =>
    match v.getInt? with
    | Except.ok n => n
    | Except.error _ => default
  | Except.error _ => default

private def parseNatField (obj : Json) (key : String) (default : Nat := 0) : Nat :=
  let v := parseIntField obj key (default : Int)
  if v >= 0 then v.toNat else default

private def parseStrField (obj : Json) (key : String) (default : String := "") : String :=
  match obj.getObjVal? key with
  | Except.ok v =>
    match v.getStr? with
    | Except.ok s => s
    | Except.error _ => default
  | Except.error _ => default

private def violationToJson (v : GuardrailViolation) : Json :=
  Json.mkObj [
    ("rule", Json.str v.rule),
    ("message", Json.str v.message),
    ("theorem_ref", Json.str v.theoremRef)
  ]

private def resultToJson (r : GuardrailResult) : Json :=
  Json.mkObj [
    ("passed", Json.bool r.passed),
    ("violations", Json.arr (r.violations.map violationToJson).toArray)
  ]

private partial def readAllStdin : IO String := do
  let stdin ← IO.getStdin
  let rec loop (acc : String) : IO String := do
    let line ← stdin.getLine
    if line.isEmpty then
      return acc
    else
      loop (acc ++ line)
  loop ""

def main : IO UInt32 := do
  let raw ← readAllStdin
  if raw.toList.all Char.isWhitespace then
    IO.println (Json.mkObj [("error", Json.str "Empty JSON input")]).compress
    return 1
  match Json.parse raw with
  | Except.error err =>
    IO.println (Json.mkObj [("error", Json.str s!"Invalid JSON: {err}")]).compress
    return 1
  | Except.ok obj =>
    let tradeInp : PortfolioTradeInput := {
      symbol := parseStrField obj "symbol" "UNKNOWN"
      cashCents := parseIntField obj "cash_cents" 0
      portfolioTotalCents := parseNatField obj "portfolio_total_cents" 0
      existingPositionCents := parseNatField obj "existing_position_cents" 0
      tradeAmountCents := parseNatField obj "trade_amount_cents" 0
      maxPositionBps := parseNatField obj "max_position_bps" 1500
      minCashBufferCents := parseIntField obj "min_cash_buffer_cents" 0
    }
    let tradeRes := checkTrade tradeInp
    let planViolations :=
      match obj.getObjVal? "plan" with
      | Except.ok planObj =>
        let p : TradePlanInput := {
          entryCents := parseNatField planObj "entry_cents" 0
          stopCents := parseNatField planObj "stop_cents" 0
          targetCents := parseNatField planObj "target_cents" 0
          minRrBps := parseNatField planObj "min_rr_bps" 15000
        }
        (checkTradePlan p).violations
      | Except.error _ => []
    let endgameViolations :=
      match obj.getObjVal? "endgame" with
      | Except.ok egObj =>
        let e : EndgameWithdrawalInput := {
          cashReserveCents := parseIntField egObj "cash_reserve_cents" 0
          annualSpendCents := parseNatField egObj "annual_spend_cents" 0
          minCashMonths := parseNatField egObj "min_cash_months" 24
          projectedMagiCents := parseIntField egObj "projected_magi_cents" 0 |>.toNat
          rothConversionCents := parseNatField egObj "roth_conversion_cents" 0
          irmaaCliffCents := parseNatField egObj "irmaa_cliff_cents" 0
        }
        (checkEndgame e).violations
      | Except.error _ => []
    let allViolations := tradeRes.violations ++ planViolations ++ endgameViolations
    let finalRes : GuardrailResult := {
      passed := allViolations.isEmpty
      violations := allViolations
    }
    IO.println (resultToJson finalRes).compress
    return 0
