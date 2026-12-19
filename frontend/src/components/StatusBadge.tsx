import type { Version } from "../types";

const STYLES: Record<Version["status"], string> = {
  in_review: "bg-amber-50 text-amber-800 ring-amber-200",
  rejected: "bg-red-50 text-red-700 ring-red-200",
  ready_to_print: "bg-accent-50 text-accent-700 ring-accent-100",
  superseded: "bg-zinc-100 text-zinc-500 ring-zinc-200",
};

const LABELS: Record<Version["status"], string> = {
  in_review: "In review",
  rejected: "Rejected",
  ready_to_print: "Ready to print",
  superseded: "Superseded",
};

export function StatusBadge({ status }: { status: Version["status"] }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${STYLES[status]}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {LABELS[status]}
    </span>
  );
}

export function CheckBadge({ errors, warnings }: { errors: number; warnings: number }) {
  if (errors === 0)
    return (
      <span className="inline-flex items-center gap-1 text-xs font-medium text-accent-700">
        <Dot className="bg-accent-500" /> Passed{warnings ? `, ${warnings} to verify` : ""}
      </span>
    );
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-red-700">
      <Dot className="bg-red-500" /> {errors} {errors === 1 ? "problem" : "problems"}
    </span>
  );
}

function Dot({ className }: { className: string }) {
  return <span className={`h-1.5 w-1.5 rounded-full ${className}`} />;
}
