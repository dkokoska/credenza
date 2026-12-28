import React, { useEffect } from "react";
import { Keyboard, X } from "lucide-react";

interface Props {
  open: boolean;
  onClose: () => void;
}

const GROUPS = [
  {
    title: "Navigation Chords",
    rows: [
      { keys: ["g", "m"], desc: "Command Map" },
      { keys: ["g", "d"], desc: "Situation Desk" },
      { keys: ["g", "c"], desc: "Investigation Dossiers" },
      { keys: ["g", "t"], desc: "Active Theaters" },
      { keys: ["g", "h"], desc: "Homeland Watch" },
      { keys: ["g", "n"], desc: "OSINT Wire" },
      { keys: ["g", "v"], desc: "Video Briefings" },
      { keys: ["g", "w"], desc: "Whisper Agent" },
      { keys: ["g", "s"], desc: "System Settings" },
    ],
  },
  {
    title: "Terminal Tools",
    rows: [
      { keys: ["/"], desc: "Quick Jump (views, theaters, dossiers, dispatches)" },
      { keys: ["Ctrl", "J"], desc: "Quick Jump (alternate)" },
      { keys: ["Ctrl", "Shift", "K"], desc: "Toggle Metis Assistant" },
      { keys: ["?"], desc: "Keyboard Shortcuts sheet" },
      { keys: ["Esc"], desc: "Close modal / exit System Settings" },
    ],
  },
];

export const BriefcaseShortcutsModal: React.FC<Props> = ({ open, onClose }) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Keyboard Shortcuts"
        className="w-full max-w-lg rounded-2xl bg-[#0d1424] border border-slate-700/90 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Keyboard className="w-4 h-4 text-rose-400" />
            <h2 className="text-sm font-bold text-slate-100">Briefcase Keyboard Shortcuts</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            aria-label="Close shortcuts"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          {GROUPS.map((g) => (
            <div key={g.title} className="space-y-2">
              <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                {g.title}
              </div>
              <div className="space-y-1.5">
                {g.rows.map((r) => (
                  <div key={r.desc} className="flex items-center justify-between gap-2">
                    <span className="text-slate-300 text-[11px]">{r.desc}</span>
                    <div className="flex items-center gap-1 shrink-0">
                      {r.keys.map((k) => (
                        <kbd
                          key={k}
                          className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 font-mono text-[10px] text-slate-200"
                        >
                          {k}
                        </kbd>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
