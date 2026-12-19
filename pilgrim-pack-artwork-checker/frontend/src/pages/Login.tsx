import { ROLE_LABELS, initials } from "../format";
import type { User } from "../types";

const ROLE_NOTES: Record<string, string> = {
  designer: "Uploads artworks and new versions",
  design_lead: "Step 1 of approval",
  brand_manager: "Step 2 of approval",
  regulatory: "Step 3 of approval",
  quality: "Step 4 of approval",
  print_vendor: "Step 5, confirms it is printable",
};

export default function Login({ users, onLogin }: { users: User[]; onLogin: (u: User) => void }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-6">
      <div className="w-full max-w-lg">
        <div className="mb-8">
          <span className="flex h-9 w-9 items-center justify-center rounded-md bg-zinc-900 text-sm font-bold text-white">AC</span>
          <h1 className="mt-5 text-2xl font-semibold tracking-tight">Pack artwork checker</h1>
          <p className="mt-1 text-sm text-zinc-500">Choose a demo user. Each role sees and can do only what its step allows.</p>
        </div>
        <div className="card divide-y divide-zinc-100">
          {users.map((u) => (
            <button key={u.id} onClick={() => onLogin(u)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-zinc-50">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-zinc-100 text-xs font-semibold text-zinc-700">
                {initials(u.name)}
              </span>
              <span className="flex-1">
                <span className="block text-sm font-medium">{u.name}</span>
                <span className="block text-xs text-zinc-500">{ROLE_NOTES[u.role]}</span>
              </span>
              <span className="text-xs font-medium text-zinc-500">{ROLE_LABELS[u.role]}</span>
            </button>
          ))}
          {users.length === 0 && <p className="px-4 py-6 text-sm text-zinc-500">Loading users… is the API running?</p>}
        </div>
      </div>
    </div>
  );
}
