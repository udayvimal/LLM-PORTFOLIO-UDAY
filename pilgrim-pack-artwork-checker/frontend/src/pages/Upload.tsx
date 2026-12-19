import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Artwork, User } from "../types";

interface Product { code: string; name: string; net_quantity: string; mrp: number }

export default function Upload({ user }: { user: User }) {
  const nav = useNavigate();
  const [products, setProducts] = useState<Product[]>([]);
  const [code, setCode] = useState("");
  const [product, setProduct] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const allowed = user.role === "designer" || user.role === "design_lead";

  useEffect(() => { api<Product[]>("/api/products").then(setProducts).catch(() => {}); }, []);
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !code) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("code", code);
    if (product) form.append("product_code", product);
    form.append("file", file);
    try {
      const art = await api<Artwork>("/api/artworks", { method: "POST", body: form });
      nav(`/artworks/${art.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-xl font-semibold tracking-tight">Upload a new artwork</h1>
      <p className="mt-1 text-sm text-zinc-500">The file is checked against the labelling rules as soon as it is uploaded, then sent to the design lead.</p>
      {!allowed && <p className="mt-4 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">Only the design team can upload artworks. Switch to a designer in the top bar.</p>}
      <form onSubmit={submit} className="mt-6 card space-y-5 p-6">
        <div className="grid grid-cols-2 gap-4">
          <label className="block">
            <span className="label">Artwork code</span>
            <input className="input mt-1.5" placeholder="e.g. A13" value={code} onChange={(e) => setCode(e.target.value)} required />
          </label>
          <label className="block">
            <span className="label">Product</span>
            <select className="input mt-1.5" value={product} onChange={(e) => setProduct(e.target.value)}>
              <option value="">Detect from the artwork</option>
              {products.map((p) => <option key={p.code} value={p.code}>{p.name} · {p.net_quantity} · Rs {p.mrp}</option>)}
            </select>
          </label>
        </div>
        <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-zinc-300 bg-zinc-50 px-6 py-10 text-center hover:bg-zinc-100">
          <input type="file" accept="image/*" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          {preview ? <img src={preview} alt="Preview" className="max-h-64 rounded border border-zinc-200" /> : (
            <>
              <span className="text-sm font-medium">Choose the flat artwork (front and back panels)</span>
              <span className="mt-1 text-xs text-zinc-500">PNG or JPG, the same flat design that goes to print</span>
            </>
          )}
        </label>
        {error && <p className="text-sm text-red-700">{error}</p>}
        <div className="flex justify-end">
          <button className="btn-primary" disabled={!allowed || !file || !code || busy}>{busy ? "Checking artwork…" : "Upload and check"}</button>
        </div>
      </form>
    </div>
  );
}
