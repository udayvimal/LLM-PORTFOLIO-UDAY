import type { Version } from "../types";

export function StepTracker({ version, steps }: { version: Version; steps: { key: string; label: string }[] }) {
  const rejectedAt = version.status === "rejected" ? version.actions?.find((a) => a.decision === "reject")?.step : null;
  return (
    <ol className="grid" style={{ gridTemplateColumns: `repeat(${steps.length}, minmax(0, 1fr))` }}>
      {steps.map((s, i) => {
        const done = version.status === "ready_to_print" || i < version.step_index;
        const current = version.status === "in_review" && i === version.step_index;
        const rejected = rejectedAt === s.key;
        const action = version.actions?.find((a) => a.step === s.key);
        const dot = rejected
          ? "border-red-500 bg-red-500 text-white"
          : done
            ? "border-accent-600 bg-accent-600 text-white"
            : current
              ? "border-zinc-900 bg-white text-zinc-900"
              : "border-zinc-200 bg-white text-zinc-400";
        return (
          <li key={s.key} className="relative flex flex-col items-center gap-1.5 text-center">
            {i > 0 && (
              <span className={`absolute right-1/2 top-3.5 h-0.5 w-full -translate-y-1/2 ${done || current || rejected ? "bg-accent-600" : "bg-zinc-200"}`} />
            )}
            <span className={`relative z-10 flex h-7 w-7 items-center justify-center rounded-full border-2 text-xs font-semibold ${dot}`}>
              {rejected ? "✕" : done ? "✓" : i + 1}
            </span>
            <span className={`text-xs leading-tight ${current ? "font-semibold text-zinc-900" : "text-zinc-500"}`}>{s.label}</span>
            <span className="h-4 text-[11px] text-zinc-400">{action ? action.user.name.split(" ")[0] : current ? "Waiting" : ""}</span>
          </li>
        );
      })}
    </ol>
  );
}
