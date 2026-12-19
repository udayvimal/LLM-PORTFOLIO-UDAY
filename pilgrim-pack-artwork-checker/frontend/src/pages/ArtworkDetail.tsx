import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { ArtworkCanvas } from "../components/ArtworkCanvas";
import { StatusBadge } from "../components/StatusBadge";
import { StepTracker } from "../components/StepTracker";
import { ROLE_LABELS, dateTime, duration } from "../format";
import type { Artwork, User, Version } from "../types";

export default function ArtworkDetail({ user }: { user: User }) {
  const { id } = useParams();
  const [art, setArt] = useState<Artwork | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Artwork>(`/api/artworks/${id}`)
      .then((a) => {
        setArt(a);
        setSelected((cur) => cur ?? a.versions?.[0]?.id ?? null);
      })
      .catch((e) => setError(e.message));
  }, [id]);

  useEffect(load, [load]);

  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!art) return <p className="text-sm text-zinc-500">Loading…</p>;

  const version = art.versions!.find((v) => v.id === selected) ?? art.versions![0];
  const findings = version.check?.findings ?? [];
  const errors = findings.filter((f) => f.severity === "error");
  const warnings = findings.filter((f) => f.severity === "warning");

  return (
    <div>
      <div className="flex items-center gap-2 text-sm text-zinc-500">
        <Link to="/" className="hover:text-zinc-900">Artworks</Link>
        <span>/</span>
        <span className="font-mono text-zinc-900">{art.code}</span>
      </div>

      <div className="mt-3 flex items-start justify-between gap-6">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">
            {art.code} <span className="font-normal text-zinc-500">· {art.product_name ?? "Unknown product"}</span>
          </h1>
          <p className="mt-1 text-sm text-zinc-500">
            {art.version_count} {art.version_count === 1 ? "version" : "versions"}
            {art.ready_version ? ` · version ${art.ready_version} is the final, ready to print` : " · no version is ready to print yet"}
          </p>
        </div>
        <div className="flex gap-2">
          {art.versions!.map((v) => (
            <button
              key={v.id}
              onClick={() => { setSelected(v.id); setActive(null); }}
              className={`rounded-md border px-3 py-1.5 text-sm ${v.id === version.id ? "border-zinc-900 bg-zinc-900 text-white" : "border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50"}`}
            >
              v{v.number}
              {v.status === "ready_to_print" && <span className="ml-1.5 text-xs opacity-80">final</span>}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-6 grid grid-cols-12 gap-6">
        <section className="col-span-7 space-y-4">
          <div className="card p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <span className="text-sm font-medium">Version {version.number}</span>
                <StatusBadge status={version.status} />
              </div>
              <span className="text-xs text-zinc-500">
                Uploaded by {version.uploaded_by.name} · {dateTime(version.uploaded_at)}
              </span>
            </div>
            <ArtworkCanvas src={`/api/versions/${version.id}/image`} findings={findings} active={active} onSelect={setActive} />
            <p className="mt-2 font-mono text-[11px] text-zinc-400">sha256 {version.file_sha256.slice(0, 24)}…</p>
          </div>
        </section>

        <section className="col-span-5 space-y-4">
          <div className="card p-4">
            <div className="label mb-4">Approval</div>
            <StepTracker version={version} steps={art.steps!} />
            <ReviewPanel version={version} user={user} onDone={load} />
          </div>

          <div className="card">
            <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-3">
              <div>
                <div className="text-sm font-medium">Automated check</div>
                <div className="text-xs text-zinc-500">
                  {errors.length === 0 ? "Safe to print once every reviewer approves" : `${errors.length} ${errors.length === 1 ? "problem" : "problems"} to fix before print`}
                  {version.check && ` · OCR confidence ${version.check.ocr_confidence}%`}
                </div>
              </div>
              <div className="flex gap-1.5">
                <a className="btn-secondary px-2 py-1 text-xs" href={`/api/versions/${version.id}/report.csv`}>CSV</a>
                <a className="btn-secondary px-2 py-1 text-xs" href={`/api/versions/${version.id}/report.json`} target="_blank" rel="noreferrer">JSON</a>
              </div>
            </div>
            <ul className="divide-y divide-zinc-100">
              {findings.map((f, i) => (
                <li key={i}>
                  <button
                    onClick={() => setActive(active === i ? null : i)}
                    className={`flex w-full gap-3 px-4 py-3 text-left hover:bg-zinc-50 ${active === i ? "bg-zinc-50" : ""}`}
                  >
                    <span className={`mt-0.5 h-fit shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold ${f.severity === "error" ? "bg-red-50 text-red-700" : "bg-amber-50 text-amber-800"}`}>
                      {f.rule_id}
                    </span>
                    <span className="min-w-0">
                      <span className="block font-mono text-xs font-medium text-zinc-900">{f.error_type}</span>
                      <span className="mt-0.5 block text-sm text-zinc-600">{f.detail}</span>
                      {f.panel && <span className="mt-1 block text-xs text-zinc-400">{f.panel} panel{f.box ? " · highlighted on the artwork" : ""}</span>}
                    </span>
                  </button>
                </li>
              ))}
              {findings.length === 0 && (
                <li className="px-4 py-6 text-sm text-zinc-600">
                  All mandatory declarations present, product details match the master, no banned claims.
                </li>
              )}
            </ul>
            {warnings.length > 0 && <p className="border-t border-zinc-100 px-4 py-2 text-xs text-amber-800">Amber items are low-confidence reads for a human to verify, not errors.</p>}
          </div>

          {(user.role === "designer" || user.role === "design_lead") && <NewVersion artworkId={art.id} onDone={(a) => { setArt(a); setSelected(a.versions![0].id); }} />}
        </section>
      </div>

      <History art={art} />
    </div>
  );
}

function ReviewPanel({ version, user, onDone }: { version: Version; user: User; onDone: () => void }) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (version.status !== "in_review") {
    const note =
      version.status === "ready_to_print" ? "Approved by every step. This version is final."
        : version.status === "rejected" ? "Rejected and sent back to design. A new version restarts approval from step 1."
          : "A newer version replaced this one.";
    return <p className="mt-4 rounded-md bg-zinc-50 px-3 py-2 text-sm text-zinc-600">{note}</p>;
  }

  const myTurn = user.role === version.waiting_on;
  const ownUpload = user.id === version.uploaded_by.id;
  const blocked = !myTurn ? `Waiting on ${version.waiting_on_label} for ${duration(version.in_step_seconds)}. You are signed in as ${ROLE_LABELS[user.role]}.`
    : ownUpload ? "You uploaded this version, so you cannot review it." : "";

  const submit = async (decision: "approve" | "reject") => {
    setBusy(true);
    setError("");
    try {
      await api(`/api/versions/${version.id}/decision`, { method: "POST", body: JSON.stringify({ decision, comment }) });
      setComment("");
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (blocked) return <p className="mt-4 rounded-md bg-zinc-50 px-3 py-2 text-sm text-zinc-600">{blocked}</p>;

  return (
    <div className="mt-4 space-y-2">
      <textarea
        className="input min-h-[72px]"
        placeholder={version.check_passed ? "Comment (required to reject)" : "The automated check found problems. A comment is required to approve or reject."}
        value={comment}
        onChange={(e) => setComment(e.target.value)}
      />
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="flex justify-end gap-2">
        <button className="btn-danger" disabled={busy} onClick={() => submit("reject")}>Reject</button>
        <button className="btn-approve" disabled={busy} onClick={() => submit("approve")}>Approve as {version.waiting_on_label}</button>
      </div>
    </div>
  );
}

function NewVersion({ artworkId, onDone }: { artworkId: number; onDone: (a: Artwork) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const upload = async (file: File) => {
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      onDone(await api<Artwork>(`/api/artworks/${artworkId}/versions`, { method: "POST", body: form }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="card flex items-center justify-between px-4 py-3">
      <div>
        <div className="text-sm font-medium">Upload a new version</div>
        <div className="text-xs text-zinc-500">Checked in seconds. Approval restarts from the design lead.</div>
        {error && <div className="mt-1 text-xs text-red-700">{error}</div>}
      </div>
      <input ref={input} type="file" accept="image/*" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      <button className="btn-secondary" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Checking…" : "Choose file"}</button>
    </div>
  );
}

function History({ art }: { art: Artwork }) {
  const items = [...art.versions!].reverse().flatMap((v) => [
    { key: `u${v.id}`, at: v.uploaded_at, title: `Version ${v.number} uploaded`, who: v.uploaded_by.name, note: v.check_passed ? "Automated check passed" : `Automated check: ${v.error_count} ${v.error_count === 1 ? "problem" : "problems"}`, tone: "neutral", waited: null as number | null },
    ...(v.actions ?? []).map((a, i) => ({
      key: `a${v.id}-${i}`, at: a.at, title: `${a.step_label} ${a.decision === "approve" ? "approved" : "rejected"} v${v.number}`, who: a.user.name, note: a.comment, tone: a.decision === "approve" ? "good" : "bad", waited: a.waited_seconds,
    })),
    ...(v.status === "ready_to_print" ? [{ key: `r${v.id}`, at: v.actions?.[v.actions.length - 1]?.at ?? v.uploaded_at, title: `Version ${v.number} ready to print`, who: "", note: "All five approvals recorded", tone: "good", waited: null }] : []),
  ]);
  return (
    <div className="mt-6 card p-4">
      <div className="label mb-4">Version history</div>
      <ol className="relative ml-2 border-l border-zinc-200">
        {items.map((it) => (
          <li key={it.key} className="mb-4 ml-5 last:mb-0">
            <span className={`absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-white ${it.tone === "good" ? "bg-accent-600" : it.tone === "bad" ? "bg-red-500" : "bg-zinc-400"}`} />
            <div className="flex items-baseline justify-between gap-4">
              <span className="text-sm font-medium">{it.title}{it.who && <span className="font-normal text-zinc-500"> · {it.who}</span>}</span>
              <span className="shrink-0 text-xs tabular-nums text-zinc-400">{dateTime(it.at)}{it.waited != null && ` · took ${duration(it.waited)}`}</span>
            </div>
            {it.note && <p className="mt-0.5 text-sm text-zinc-600">{it.note}</p>}
          </li>
        ))}
      </ol>
    </div>
  );
}
