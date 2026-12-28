import type { DebateMode, DebatePrefill } from "./types";

/**
 * Parse `#/metis?tab=debate&mode=...&symbol=...&theater=...&name=...&topic=...&foil=...`
 * into a structured DebatePrefill payload (without `seq`).
 */
export function parseDebatePrefillFromHash(rawHash: string): Omit<DebatePrefill, "seq"> | null {
  const qIdx = (rawHash || "").indexOf("?");
  if (qIdx < 0) return null;
  const params = new URLSearchParams(rawHash.slice(qIdx + 1));

  const rawMode = (params.get("mode") || "").trim().toLowerCase();
  const symbol = (params.get("symbol") || "").trim().toUpperCase();
  const theater = (params.get("theater") || "").trim();
  const name = (params.get("name") || "").trim();
  const topicParam = (params.get("topic") || "").trim();
  const foil = (params.get("foil") || "").trim().toLowerCase();

  if (
    rawMode !== "stock" &&
    rawMode !== "briefcase" &&
    rawMode !== "open" &&
    !symbol &&
    !theater &&
    !topicParam
  ) {
    return null;
  }

  const mode: DebateMode =
    rawMode === "stock" || rawMode === "briefcase" || rawMode === "open"
      ? rawMode
      : symbol
      ? "stock"
      : theater
      ? "briefcase"
      : "open";

  const topic =
    topicParam ||
    (mode === "stock" && symbol
      ? `Bull vs. Bear case on ${symbol}${name && name !== symbol ? ` (${name})` : ""}`
      : mode === "briefcase" && theater
      ? `${name || theater.replace(/_/g, " ")}: Outlook & key risks`
      : "");

  return {
    mode,
    topic: topic || undefined,
    symbol: symbol || undefined,
    theater: theater || undefined,
    foil_id: foil || undefined,
  };
}
