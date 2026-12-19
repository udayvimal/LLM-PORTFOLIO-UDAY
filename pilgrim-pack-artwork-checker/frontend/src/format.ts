export const ROLE_LABELS: Record<string, string> = {
  designer: "Designer",
  design_lead: "Design lead",
  brand_manager: "Brand manager",
  regulatory: "Regulatory",
  quality: "Quality",
  print_vendor: "Print vendor",
};

export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return "";
  const m = Math.round(seconds / 60);
  if (m < 1) return "under a minute";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ${m % 60 ? `${m % 60}m` : ""}`.trim();
  const d = Math.floor(h / 24);
  return `${d}d ${h % 24 ? `${h % 24}h` : ""}`.trim();
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function initials(name: string): string {
  return name.split(" ").map((p) => p[0]).join("").slice(0, 2).toUpperCase();
}
