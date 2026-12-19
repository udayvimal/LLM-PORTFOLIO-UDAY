import { useEffect, useState } from "react";
import { api } from "../api";
import { ROLE_LABELS, dateTime } from "../format";
import type { User } from "../types";

interface Message { id: number; at: string; to: User; subject: string; body: string; channel: string; delivered: boolean }

export default function Notifications() {
  const [rows, setRows] = useState<Message[] | null>(null);
  useEffect(() => { api<Message[]>("/api/outbox").then(setRows); }, []);
  return (
    <div>
      <h1 className="text-xl font-semibold tracking-tight">Notifications</h1>
      <p className="mt-1 text-sm text-zinc-500">Each reviewer is told the moment it is their turn. Sent by email when SMTP is configured, otherwise kept here.</p>
      <div className="mt-6 card divide-y divide-zinc-100">
        {(rows ?? []).map((m) => (
          <div key={m.id} className="flex gap-4 px-4 py-3">
            <div className="w-40 shrink-0 text-xs text-zinc-500">{dateTime(m.at)}</div>
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium">{m.subject}</div>
              <div className="mt-0.5 whitespace-pre-line text-sm text-zinc-600">{m.body}</div>
            </div>
            <div className="w-48 shrink-0 text-right text-xs text-zinc-500">
              To {m.to.name} · {ROLE_LABELS[m.to.role]}
              <div className="mt-0.5">{m.channel === "email" ? (m.delivered ? "Emailed" : "Email failed") : "In-app"}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
