import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { CheckBadge, StatusBadge } from "../components/StatusBadge";
import { ROLE_LABELS, dateTime, duration } from "../format";
import type { Artwork, User } from "../types";

type Filter = "all" | "mine" | "in_review" | "rejected" | "ready_to_print";

export default function Dashboard({ user }: { user: User }) {
  const [artworks, setArtworks] = useState<Artwork[] | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<Filter>("all");

  useEffect(() => {
    api<Artwork[]>("/api/artworks").then(setArtworks).catch((e) => setError(e.message));
  }, []);

  const counts = useMemo(() => {
    const list = artworks ?? [];
    const by = (s: string) => list.filter((a) => a.latest?.status === s).length;
    return {
      all: list.length,
      mine: list.filter((a) => a.latest?.waiting_on === user.role).length,
      in_review: by("in_review"),
      rejected: by("rejected"),
      ready_to_print: list.filter((a) => a.ready_version).length,
    };
  }, [artworks, user.role]);

  const rows = (artworks ?? []).filter((a) => {
    if (filter === "all") return true;
    if (filter === "mine") return a.latest?.waiting_on === user.role;
    if (filter === "ready_to_print") return !!a.ready_version;
    return a.latest?.status === filter;
  });

  const tabs: { key: Filter; label: string }[] = [
    { key: "all", label: "All" },
    { key: "mine", label: `Waiting on ${ROLE_LABELS[user.role]}` },
    { key: "in_review", label: "In review" },
    { key: "rejected", label: "Rejected" },
    { key: "ready_to_print", label: "Ready to print" },
  ];

  return (
    <div>
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Artworks</h1>
          <p className="mt-1 text-sm text-zinc-500">Every pack artwork, its latest version, who it is waiting on and for how long.</p>
        </div>
        {(user.role === "designer" || user.role === "design_lead") && (
          <Link to="/upload" className="btn-primary">Upload artwork</Link>
        )}
      </div>

      <div className="mt-6 grid grid-cols-4 gap-3">
        <Stat label="Waiting on you" value={counts.mine} hint={ROLE_LABELS[user.role]} />
        <Stat label="In review" value={counts.in_review} />
        <Stat label="Rejected, back with design" value={counts.rejected} />
        <Stat label="Ready to print" value={counts.ready_to_print} />
      </div>

      <div className="mt-6 card overflow-hidden">
        <div className="flex gap-1 border-b border-zinc-200 px-3 pt-2">
          {tabs.map((t) => (
            <button
              key={t.key}
              onClick={() => setFilter(t.key)}
              className={`-mb-px border-b-2 px-3 pb-2 pt-1 text-sm ${
                filter === t.key ? "border-zinc-900 font-medium text-zinc-900" : "border-transparent text-zinc-500 hover:text-zinc-800"
              }`}
            >
              {t.label}
              <span className="ml-1.5 rounded bg-zinc-100 px-1.5 text-xs text-zinc-500">{counts[t.key]}</span>
            </button>
          ))}
        </div>
        {error && <p className="p-4 text-sm text-red-700">{error}</p>}
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-zinc-100 text-left text-xs text-zinc-500">
              <th className="px-4 py-2.5 font-medium">Artwork</th>
              <th className="px-4 py-2.5 font-medium">Product</th>
              <th className="px-4 py-2.5 font-medium">Version</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 font-medium">Waiting on</th>
              <th className="px-4 py-2.5 font-medium">Time in step</th>
              <th className="px-4 py-2.5 font-medium">Automated check</th>
              <th className="px-4 py-2.5 font-medium">Uploaded</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => {
              const v = a.latest!;
              const mine = v.waiting_on === user.role;
              return (
                <tr key={a.id} className="border-b border-zinc-100 last:border-0 hover:bg-zinc-50">
                  <td className="px-4 py-3">
                    <Link to={`/artworks/${a.id}`} className="font-mono text-sm font-semibold text-zinc-900 hover:underline">{a.code}</Link>
                  </td>
                  <td className="px-4 py-3 text-zinc-700">{a.product_name ?? "Unknown product"}</td>
                  <td className="px-4 py-3 text-zinc-600">
                    v{v.number}
                    {a.ready_version && a.ready_version !== v.number && <span className="ml-1 text-xs text-accent-700">(v{a.ready_version} ready)</span>}
                  </td>
                  <td className="px-4 py-3"><StatusBadge status={v.status} /></td>
                  <td className="px-4 py-3">
                    {v.waiting_on_label ? (
                      <span className={mine ? "font-medium text-zinc-900" : "text-zinc-600"}>
                        {v.waiting_on_label}{mine && <span className="ml-1.5 rounded bg-zinc-900 px-1.5 py-0.5 text-[10px] font-semibold text-white">YOU</span>}
                      </span>
                    ) : v.status === "rejected" ? (
                      <span className="text-zinc-600">Design team</span>
                    ) : (
                      <span className="text-zinc-400">None</span>
                    )}
                  </td>
                  <td className="px-4 py-3 tabular-nums text-zinc-600">{v.in_step_seconds != null ? duration(v.in_step_seconds) : ""}</td>
                  <td className="px-4 py-3"><CheckBadge errors={v.error_count} warnings={v.warning_count} /></td>
                  <td className="px-4 py-3 text-zinc-500">{dateTime(v.uploaded_at)}</td>
                </tr>
              );
            })}
            {artworks && rows.length === 0 && (
              <tr><td colSpan={8} className="px-4 py-10 text-center text-sm text-zinc-500">Nothing here.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: number; hint?: string }) {
  return (
    <div className="card px-4 py-3">
      <div className="text-xs text-zinc-500">{label}</div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className="text-2xl font-semibold tabular-nums">{value}</span>
        {hint && <span className="text-xs text-zinc-400">{hint}</span>}
      </div>
    </div>
  );
}
