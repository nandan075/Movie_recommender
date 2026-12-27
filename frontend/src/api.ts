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
async function get<T>(
  path: string,
  signal: AbortSignal,
  body?: object,
): Promise<T> {
  const response = await fetch(apiBase() + path, {
    ...(body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
  });
  if (!response.ok) throw new Error("Service unavailable");
  return response.json();
}
export interface Page {
  items: Movie[];
  hasMore: boolean;
}
export interface Picked extends Movie {
  rank: number;
  strategy: string;
  score: number;
}

export async function preview(signal: AbortSignal, q = "", after?: number) {
  const health = await get<{ status: string }>("/health/ready", signal);
  if (health.status !== "ready") throw new Error("Not ready");
  const params = new URLSearchParams({ limit: "6" });
  if (q) params.set("q", q);
  if (after !== undefined) params.set("after", String(after));
  return get<Page>("/movies?" + params, signal);
}
export const details = (id: number, signal: AbortSignal) =>
  get<Movie>("/movies/" + id, signal);
export async function recommend(
  id: number,
  personal: boolean,
  signal: AbortSignal,
) {
  const path = personal ? "personal" : "similar";
  const input = personal
    ? {
        history: [
          {
            canonicalId: id,
            rating: 5,
            timestamp: Math.floor(Date.now() / 1000),
          },
        ],
      }
    : { canonicalId: id };
  return (
    await get<{ items: Picked[] }>("/recommendations/" + path, signal, {
      ...input,
      limit: 6,
    })
  ).items;
}
