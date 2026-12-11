import React, { useState } from "react";
import { CalendarClock, Clock, FolderSearch, MapPin, X } from "lucide-react";
import { photosApi } from "../api";

interface Props {
  photoIds: number[];
  onClose: () => void;
  onRepaired: (summary: string) => void;
}

export const PhotoDateRepairModal: React.FC<Props> = ({ photoIds, onClose, onRepaired }) => {
  const [mode, setMode] = useState<"infer_from_path" | "set_date" | "shift_hours">("infer_from_path");
  const [dateInput, setDateInput] = useState(() => new Date().toISOString().slice(0, 16));
  const [shiftHours, setShiftHours] = useState("1");
  const [locationLabel, setLocationLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleApply = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErr(null);
    try {
      const res = await photosApi.repairDates({
        photo_ids: photoIds,
        mode,
        captured_at: mode === "set_date" ? dateInput : undefined,
        shift_hours: mode === "shift_hours" ? Number(shiftHours || 0) : undefined,
        location_label: locationLabel.trim() || undefined,
      });
      onRepaired(
        `Date/Metadata repair complete (${res.mode}): ${res.updated} updated, ${res.skipped} unchanged.`
      );
      onClose();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Failed to repair dates");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/85 backdrop-blur-sm flex items-center justify-center p-4">
      <form
        onSubmit={handleApply}
        className="w-full max-w-md rounded-2xl border border-slate-700 bg-[#0d1424] p-5 space-y-4 text-xs shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 font-bold text-sm text-slate-100">
            <CalendarClock className="w-4 h-4 text-amber-400" />
            <span>Fix Dates &amp; Location ({photoIds.length} item{photoIds.length === 1 ? "" : "s"})</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-400 hover:text-white"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {err && (
          <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200">
            {err}
          </div>
        )}

        <div className="space-y-2">
          <label className="flex items-start gap-2.5 p-2.5 rounded-xl border border-slate-800 bg-slate-950/70 cursor-pointer">
            <input
              type="radio"
              name="repair_mode"
              checked={mode === "infer_from_path"}
              onChange={() => setMode("infer_from_path")}
              className="mt-0.5 accent-amber-400"
            />
            <div>
              <div className="font-semibold text-slate-100 flex items-center gap-1.5">
                <FolderSearch className="w-3.5 h-3.5 text-amber-400" />
                Infer Date from Filename / Folder
              </div>
              <p className="text-[11px] text-slate-400">
                Parses patterns like <code className="text-slate-200">IMG_20210704_153000</code>,{" "}
                <code className="text-slate-200">2019-08-14</code>, or <code className="text-slate-200">2018/2018-06</code>.
              </p>
            </div>
          </label>

          <label className="flex items-start gap-2.5 p-2.5 rounded-xl border border-slate-800 bg-slate-950/70 cursor-pointer">
            <input
              type="radio"
              name="repair_mode"
              checked={mode === "set_date"}
              onChange={() => setMode("set_date")}
              className="mt-0.5 accent-amber-400"
            />
            <div className="flex-1 space-y-1.5">
              <div className="font-semibold text-slate-100">Set Specific Capture Date / Time</div>
              {mode === "set_date" && (
                <input
                  type="datetime-local"
                  value={dateInput}
                  onChange={(e) => setDateInput(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              )}
            </div>
          </label>

          <label className="flex items-start gap-2.5 p-2.5 rounded-xl border border-slate-800 bg-slate-950/70 cursor-pointer">
            <input
              type="radio"
              name="repair_mode"
              checked={mode === "shift_hours"}
              onChange={() => setMode("shift_hours")}
              className="mt-0.5 accent-amber-400"
            />
            <div className="flex-1 space-y-1.5">
              <div className="font-semibold text-slate-100 flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-sky-400" />
                Shift Existing Camera Time (± Hours)
              </div>
              {mode === "shift_hours" && (
                <input
                  type="number"
                  step="0.5"
                  value={shiftHours}
                  onChange={(e) => setShiftHours(e.target.value)}
                  placeholder="e.g. -5 or 3"
                  className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              )}
            </div>
          </label>
        </div>

        <div className="space-y-1">
          <label className="text-[11px] font-semibold text-slate-300 flex items-center gap-1">
            <MapPin className="w-3.5 h-3.5 text-amber-400" />
            Optional Location Label Override
          </label>
          <input
            type="text"
            value={locationLabel}
            onChange={(e) => setLocationLabel(e.target.value)}
            placeholder="Leave blank to keep existing location (e.g. Chicago, IL)"
            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
          />
        </div>

        <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 font-semibold"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="px-4 py-1.5 rounded-lg bg-gradient-to-r from-amber-400 to-rose-400 text-slate-950 font-bold disabled:opacity-50"
          >
            {saving ? "Applying..." : "Apply Repair"}
          </button>
        </div>
      </form>
    </div>
  );
};
