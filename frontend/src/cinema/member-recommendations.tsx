import { useCallback, useState } from "react";
import { json, useSession } from "../account";
import { type Picked } from "../api";
import { MovieGrid, Notice, Pending, useLoad } from "./ui";
type Suggestions = { version: string; items: Picked[] };
export function MemberRecommendations({
  compact = false,
}: {
  compact?: boolean;
}) {
  const { call } = useSession();
  const [version, setVersion] = useState(0);
  const load = useCallback(
    (signal: AbortSignal) =>
      call<Suggestions>("/recommendations/me", {
        ...json("POST", { limit: compact ? 6 : 18 }),
        signal,
      }),
    [call, compact],
  );
  const { data, error } = useLoad(load, version);
  const strategies = new Set(data?.items.map((row) => row.strategy));
  const popular =
    strategies.size > 0 &&
    [...strategies].every((s) => s === "popular" || s === "filtered_popular");
  return (
    <section className={compact ? "block" : undefined}>
      <div className="layout-row spread">
        {compact ? <h2>Your recommendations</h2> : <h1>For you</h1>}
        <button
          disabled={!error && !data}
          onClick={() => setVersion((n) => n + 1)}
        >
          Refresh recommendations
        </button>
      </div>
      {error ? (
        <Notice error>
          Recommendations are unavailable. Try again shortly.
        </Notice>
      ) : data ? (
        <>
          <p className="muted">
            {popular
              ? "Popularity fallback" +
                (strategies.has("filtered_popular")
                  ? " · filtered by your preferences"
                  : "")
              : "Ranked for your profile"}{" "}
            · {data.version}
          </p>
          <MovieGrid items={data.items} />
        </>
      ) : (
        <Pending label="Finding recommendations…" />
      )}
    </section>
  );
}
