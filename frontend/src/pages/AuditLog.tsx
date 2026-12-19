import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ROLE_LABELS, dateTime } from "../format";
import type { AuditEvent, Verification } from "../types";

const ACTION_LABELS: Record<string, string> = {
  version_uploaded: "Version uploaded",
  automated_check: "Automated check",
  approved: "Approved",
  rejected: "Rejected",
  ready_to_print: "Ready to print",
};

export default function AuditLog() {
  const [data, setData] = useState<{ verification: Verification; events: AuditEvent[] } | null>(null);
  useEffect(() => { api<{ verification: Verification; events: AuditEvent[] }>("/api/audit").then(setData); }, []);
  if (!data) return <p className="text-sm text-zinc-500">Loading…</p>;
  const v = data.verification;

  return (
    <div>
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Audit log</h1>
          <p className="mt-1 text-sm text-zinc-500">Append-only. Each event stores the hash of the one before it, so a changed or deleted approval breaks the chain.</p>
        </div>
        <div className={`flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium ring-1 ring-inset ${v.valid ? "bg-accent-50 text-accent-700 ring-accent-100" : "bg-red-50 text-red-700 ring-red-200"}`}>
          <span className={`h-2 w-2 rounded-full ${v.valid ? "bg-accent-500" : "bg-red-500"}`} />
          {v.valid ? `Chain verified · ${v.events} events` : `Chain broken at event #${v.broken_at}`}
        </div>
      </div>
      <div className="mt-6 card overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-zinc-100 text-left text-xs text-zinc-500">
              <th className="px-4 py-2.5 font-medium">#</th>
              <th className="px-4 py-2.5 font-medium">When</th>
              <th className="px-4 py-2.5 font-medium">Event</th>
              <th className="px-4 py-2.5 font-medium">Artwork</th>
              <th className="px-4 py-2.5 font-medium">By</th>
              <th className="px-4 py-2.5 font-medium">Detail</th>
              <th className="px-4 py-2.5 font-medium">Hash</th>
            </tr>
          </thead>
          <tbody>
            {data.events.map((e) => (
              <tr key={e.id} className="border-b border-zinc-100 last:border-0">
                <td className="px-4 py-2.5 tabular-nums text-zinc-400">{e.id}</td>
                <td className="px-4 py-2.5 whitespace-nowrap text-zinc-600">{dateTime(e.at)}</td>
                <td className="px-4 py-2.5 font-medium">{ACTION_LABELS[e.action] ?? e.action}</td>
                <td className="px-4 py-2.5">{e.artwork_id ? <Link className="font-mono hover:underline" to={`/artworks/${e.artwork_id}`}>{e.artwork}</Link> : ""}</td>
                <td className="px-4 py-2.5 text-zinc-600">{e.actor ? `${e.actor.name} (${ROLE_LABELS[e.actor.role]})` : "System"}</td>
                <td className="max-w-xs truncate px-4 py-2.5 text-zinc-500">{describe(e)}</td>
                <td className="px-4 py-2.5 font-mono text-xs text-zinc-400">{e.hash.slice(0, 10)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function describe(e: AuditEvent): string {
  const p = e.payload as Record<string, unknown>;
  if (e.action === "automated_check") return p.passed ? "Passed" : `Problems: ${(p.errors as string[]).join(", ")}`;
  if (e.action === "version_uploaded") return `v${p.version}`;
  if (e.action === "approved" || e.action === "rejected") return `${ROLE_LABELS[p.step as string] ?? p.step}${p.comment ? `: ${p.comment}` : ""}`;
  if (e.action === "ready_to_print") return `v${p.version} is final`;
  return "";
}
