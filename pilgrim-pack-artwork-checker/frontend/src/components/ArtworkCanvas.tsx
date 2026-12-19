import { useState } from "react";
import type { Finding } from "../types";

interface Props {
  src: string;
  findings: Finding[];
  active: number | null;
  onSelect: (i: number | null) => void;
}

export function ArtworkCanvas({ src, findings, active, onSelect }: Props) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  return (
    <div className="relative overflow-hidden rounded-md border border-zinc-200 bg-zinc-100">
      <img
        src={src}
        alt="Artwork"
        className="block w-full"
        onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
      />
      {size &&
        findings.map((f, i) =>
          f.box ? (
            <button
              key={i}
              type="button"
              title={`${f.rule_id} ${f.error_type}`}
              onClick={() => onSelect(active === i ? null : i)}
              className={`absolute rounded-sm border-2 transition ${
                f.severity === "error" ? "border-red-500" : "border-amber-500"
              } ${active === i ? "bg-red-500/15 ring-4 ring-red-500/20" : "bg-transparent hover:bg-red-500/10"}`}
              style={{
                left: `${((f.box.x - 4) / size.w) * 100}%`,
                top: `${((f.box.y - 3) / size.h) * 100}%`,
                width: `${((f.box.w + 8) / size.w) * 100}%`,
                height: `${((f.box.h + 6) / size.h) * 100}%`,
              }}
            >
              <span
                className={`absolute -top-5 left-0 rounded px-1 text-[10px] font-semibold text-white ${
                  f.severity === "error" ? "bg-red-500" : "bg-amber-500"
                }`}
              >
                {f.rule_id}
              </span>
            </button>
          ) : null,
        )}
    </div>
  );
}
