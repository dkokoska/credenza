import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Upload, X } from "lucide-react";
import { api } from "../api";
import type { PortfolioCsvImportResponse } from "../types";

interface Props {
  open: boolean;
  existingCount: number;
  onClose: () => void;
  onImported: (res: PortfolioCsvImportResponse) => void;
}

interface PreviewRow {
  symbol: string;
  shares: string;
  avgCost: string;
  sleeve: string;
}

const SAMPLE_CSV = [
  "symbol,shares,avg_cost,sleeve,stop_loss,price_target,target_weight_pct,notes",
  "AAPL,25,185.50,core,165,245,8,Core compounder",
  "MSFT,12,380.00,core,340,490,10,Cloud & AI leader",
  "NVDA,30,110.25,swing,95,160,6,AI compute",
].join("\n");

function splitCsvLine(line: string): string[] {
  const out: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      out.push(cur.trim());
      cur = "";
    } else {
      cur += ch;
    }
  }
  out.push(cur.trim());
  return out;
}

function normHeader(raw: string): string {
  return raw.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
}

function buildClientPreview(csvText: string): { rows: PreviewRow[]; headerFound: boolean; totalRows: number } {
  const lines = csvText
    .replace(/^\uFEFF/, "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length === 0) return { rows: [], headerFound: false, totalRows: 0 };

  const symAliases = new Set(["symbol", "ticker", "stock", "security"]);
  let headerIdx = -1;
  let headers: string[] = [];
  for (let i = 0; i < Math.min(lines.length, 10); i += 1) {
    const cols = splitCsvLine(lines[i]).map(normHeader);
    if (cols.some((c) => symAliases.has(c))) {
      headerIdx = i;
      headers = cols;
      break;
    }
  }
  if (headerIdx < 0) return { rows: [], headerFound: false, totalRows: 0 };

  const idxOf = (aliases: string[]) => headers.findIndex((h) => aliases.includes(h));
  const symIdx = idxOf(["symbol", "ticker", "stock", "security"]);
  const shIdx = idxOf(["shares", "quantity", "qty", "units", "position"]);
  const costIdx = idxOf([
    "avg_cost",
    "average_cost",
    "average_cost_basis",
    "cost_basis_per_share",
    "cost_per_share",
    "avg_price",
    "unit_cost",
    "price",
    "last_price",
    "cost_basis",
    "cost_basis_total",
    "total_cost",
  ]);
  const sleeveIdx = idxOf(["sleeve", "bucket", "strategy"]);

  const dataLines = lines.slice(headerIdx + 1);
  const rows: PreviewRow[] = [];
  for (const line of dataLines) {
    const cols = splitCsvLine(line);
    const symbol = (cols[symIdx] || "").toUpperCase().replace(/\*/g, "").trim();
    if (!symbol) continue;
    rows.push({
      symbol,
      shares: shIdx >= 0 ? cols[shIdx] || "—" : "—",
      avgCost: costIdx >= 0 ? cols[costIdx] || "—" : "—",
      sleeve: sleeveIdx >= 0 && cols[sleeveIdx] ? cols[sleeveIdx] : "core",
    });
  }
  return { rows: rows.slice(0, 8), headerFound: true, totalRows: rows.length };
}

export const PortfolioCsvModal: React.FC<Props> = ({
  open,
  existingCount,
  onClose,
  onImported,
}) => {
  const [csvText, setCsvText] = useState("");
  const [mode, setMode] = useState<"upsert" | "replace">("upsert");
  const [adjustCash, setAdjustCash] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [fileName, setFileName] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [open, onClose]);

  const preview = useMemo(() => buildClientPreview(csvText), [csvText]);

  if (!open) return null;

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setWarnings([]);
    try {
      const text = await file.text();
      setCsvText(text);
      setFileName(file.name);
    } catch {
      setError("Could not read selected file.");
    }
  };

  const handleDownloadSample = () => {
    const blob = new Blob([SAMPLE_CSV + "\n"], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "alpha-portfolio-sample.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImport = async () => {
    if (!csvText.trim()) {
      setError("Upload a CSV file or paste CSV rows first.");
      return;
    }
    setBusy(true);
    setError(null);
    setWarnings([]);
    try {
      const res = await api.importPortfolioCsv({
        csv_text: csvText,
        mode,
        adjust_cash: adjustCash,
      });
      if (res.warnings?.length) {
        setWarnings(res.warnings);
      }
      onImported(res);
      if (!res.warnings?.length) {
        setCsvText("");
        setFileName(null);
        onClose();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-2xl bg-[#0d1424] border border-slate-700 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <FileSpreadsheet className="w-4 h-4 text-cyan-400 shrink-0" />
            <div className="min-w-0">
              <h2 className="text-sm font-bold text-slate-100 truncate">Import Portfolio CSV</h2>
              <p className="text-[11px] text-slate-400 truncate">
                Supports Fidelity, Schwab, Robinhood, or generic <code className="font-mono text-slate-300">symbol,shares,avg_cost</code> CSVs
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition"
            aria-label="Close CSV import modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.txt,text/csv"
                onChange={(e) => void handleFileChange(e)}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold transition"
              >
                <Upload className="w-3.5 h-3.5" />
                {fileName ? `Loaded: ${fileName}` : "Choose CSV File"}
              </button>
              <button
                type="button"
                onClick={handleDownloadSample}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 font-medium transition"
              >
                <Download className="w-3.5 h-3.5" />
                Sample CSV
              </button>
            </div>

            <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5">
              <button
                type="button"
                onClick={() => setMode("upsert")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition ${
                  mode === "upsert"
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/35"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Merge / Upsert
              </button>
              <button
                type="button"
                onClick={() => setMode("replace")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition ${
                  mode === "replace"
                    ? "bg-amber-500/20 text-amber-200 border border-amber-500/35"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Replace All ({existingCount})
              </button>
            </div>
          </div>

          {mode === "replace" && existingCount > 0 && (
            <div className="flex items-start gap-2 px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>
                Replace mode will clear your {existingCount} existing holding{existingCount === 1 ? "" : "s"} before importing (only if at least 1 valid row is found).
              </span>
            </div>
          )}

          <div>
            <label className="block text-[11px] font-medium text-slate-300 mb-1">
              Paste CSV Contents
            </label>
            <textarea
              value={csvText}
              onChange={(e) => {
                setCsvText(e.target.value);
                setError(null);
              }}
              rows={6}
              placeholder={SAMPLE_CSV}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-[11.5px] font-mono text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <label className="inline-flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={adjustCash}
              onChange={(e) => setAdjustCash(e.target.checked)}
              className="rounded border-slate-600 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
            />
            Deduct imported position cost basis from cash balance
          </label>

          {csvText.trim() && (
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 overflow-hidden">
              <div className="px-3 py-1.5 border-b border-slate-800 flex items-center justify-between text-[11px]">
                <span className="font-semibold text-slate-200">
                  Preview {preview.headerFound ? `(showing ${preview.rows.length} of ${preview.totalRows} rows)` : ""}
                </span>
                {preview.headerFound ? (
                  <span className="inline-flex items-center gap-1 text-emerald-300">
                    <CheckCircle2 className="w-3 h-3" />
                    Header detected
                  </span>
                ) : (
                  <span className="text-amber-300">No symbol/ticker column found yet</span>
                )}
              </div>
              {preview.rows.length > 0 && (
                <table className="w-full text-left text-[11px] tabular-nums">
                  <thead className="bg-slate-900/70 text-slate-400">
                    <tr>
                      <th className="px-3 py-1.5 font-medium">Symbol</th>
                      <th className="px-3 py-1.5 font-medium">Shares</th>
                      <th className="px-3 py-1.5 font-medium">Avg Cost</th>
                      <th className="px-3 py-1.5 font-medium">Sleeve</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 text-slate-200">
                    {preview.rows.map((r, i) => (
                      <tr key={`${r.symbol}-${i}`}>
                        <td className="px-3 py-1 font-bold text-slate-100">{r.symbol}</td>
                        <td className="px-3 py-1">{r.shares}</td>
                        <td className="px-3 py-1">{r.avgCost}</td>
                        <td className="px-3 py-1 uppercase text-[10px] text-slate-400">{r.sleeve}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {error && (
            <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300 text-[11.5px]">
              {error}
            </div>
          )}

          {warnings.length > 0 && (
            <div className="px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px] space-y-1">
              <div className="font-semibold">Import completed with {warnings.length} notice{warnings.length === 1 ? "" : "s"}:</div>
              <ul className="list-disc pl-4 space-y-0.5 max-h-28 overflow-y-auto">
                {warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="px-5 py-3 border-t border-slate-800 flex items-center justify-end gap-2 bg-slate-950/40">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium transition"
          >
            {warnings.length > 0 ? "Done" : "Cancel"}
          </button>
          <button
            type="button"
            disabled={busy || !csvText.trim() || !preview.headerFound}
            onClick={() => void handleImport()}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold disabled:opacity-50 transition"
          >
            <Upload className="w-3.5 h-3.5" />
            {busy ? "Importing..." : mode === "replace" ? "Replace & Import" : "Import Holdings"}
          </button>
        </div>
      </div>
    </div>
  );
};
