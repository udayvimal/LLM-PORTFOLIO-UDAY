import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, getUser, setUser } from "./api";
import { ROLE_LABELS, initials } from "./format";
import type { User } from "./types";
import Dashboard from "./pages/Dashboard";
import ArtworkDetail from "./pages/ArtworkDetail";
import Upload from "./pages/Upload";
import AuditLog from "./pages/AuditLog";
import Notifications from "./pages/Notifications";
import Login from "./pages/Login";

const NAV = [
  { to: "/", label: "Artworks", end: true },
  { to: "/upload", label: "Upload" },
  { to: "/audit", label: "Audit log" },
  { to: "/notifications", label: "Notifications" },
];

export default function App() {
  const [user, setCurrent] = useState<User | null>(getUser());
  const [users, setUsers] = useState<User[]>([]);

  useEffect(() => {
    api<User[]>("/api/users").then(setUsers).catch(() => setUsers([]));
  }, []);

  const choose = (u: User | null) => {
    setUser(u);
    setCurrent(u);
  };

  if (!user) return <Login users={users} onLogin={choose} />;

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-zinc-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-8 px-6">
          <div className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-zinc-900 text-xs font-bold text-white">AC</span>
            <span className="text-sm font-semibold">Artwork Checker</span>
          </div>
          <nav className="flex items-center gap-1">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.end}
                className={({ isActive }) =>
                  `rounded-md px-3 py-1.5 text-sm ${isActive ? "bg-zinc-100 font-medium text-zinc-900" : "text-zinc-500 hover:text-zinc-900"}`
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <select
              className="rounded-md border border-zinc-200 bg-white py-1.5 pl-2 pr-7 text-sm"
              value={user.id}
              onChange={(e) => choose(users.find((u) => u.id === Number(e.target.value)) ?? null)}
              aria-label="Switch user"
            >
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} · {ROLE_LABELS[u.role]}
                </option>
              ))}
            </select>
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-zinc-200 text-xs font-semibold text-zinc-700">
              {initials(user.name)}
            </span>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-6 py-8">
        <Routes>
          <Route path="/" element={<Dashboard user={user} />} />
          <Route path="/artworks/:id" element={<ArtworkDetail user={user} />} />
          <Route path="/upload" element={<Upload user={user} />} />
          <Route path="/audit" element={<AuditLog />} />
          <Route path="/notifications" element={<Notifications />} />
        </Routes>
      </main>
    </div>
  );
}
