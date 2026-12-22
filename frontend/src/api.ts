export interface Movie {
  canonicalId: number;
  title: string;
  language: string | null;
  year: number | null;
  overview: string | null;
  isIndian: boolean;
}
export function apiBase(
  raw = import.meta.env.VITE_API_BASE_URL || "http://localhost:3000/api/v1",
) {
  const url = new URL(raw);
  if (!["https:", "http:"].includes(url.protocol) || url.search || url.hash)
    throw new Error("Invalid API URL");
  return url.href.replace(/\/$/, "");
}
async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(apiBase() + path, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
  });
  if (!response.ok) throw new Error("Service unavailable");
  return response.json();
}
export async function preview(signal: AbortSignal) {
  const health = await get<{ status: string }>("/health/ready", signal);
  if (health.status !== "ready") throw new Error("Not ready");
  return (await get<{ items: Movie[] }>("/movies?limit=6", signal)).items;
}
