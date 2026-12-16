import React, { useEffect, useMemo, useState } from "react";
import { Gamepad2 } from "lucide-react";

interface Props {
  sources: (string | null | undefined)[];
  alt: string;
  className?: string;
  imgClassName?: string;
  iconClassName?: string;
  fallbackLabel?: string;
}

export const SidequestGameArt: React.FC<Props> = ({
  sources,
  alt,
  className = "",
  imgClassName = "w-full h-full object-cover",
  iconClassName = "w-7 h-7 text-slate-600",
  fallbackLabel,
}) => {
  const candidates = useMemo(() => {
    const out: string[] = [];
    const seen = new Set<string>();
    for (const raw of sources) {
      const clean = (raw || "").trim();
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        out.push(clean);
      }
    }
    return out;
  }, [sources]);

  const sourceKey = candidates.join("|");
  const [idx, setIdx] = useState(0);

  useEffect(() => {
    setIdx(0);
  }, [sourceKey]);

  const activeSrc = idx < candidates.length ? candidates[idx] : "";

  if (!activeSrc) {
    return (
      <div
        className={`relative overflow-hidden bg-gradient-to-br from-slate-900 via-[#0d1424] to-slate-950 flex flex-col items-center justify-center gap-1 select-none ${className}`}
      >
        <Gamepad2 className={iconClassName} />
        {fallbackLabel && (
          <span className="px-2 text-center text-[10px] font-semibold text-slate-400 line-clamp-2">
            {fallbackLabel}
          </span>
        )}
      </div>
    );
  }

  return (
    <div className={`relative overflow-hidden bg-slate-900 ${className}`}>
      <img
        src={activeSrc}
        alt={alt}
        className={imgClassName}
        loading="lazy"
        onError={() => setIdx((prev) => prev + 1)}
      />
    </div>
  );
};
