import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { catalogue, apiGet, details, recommend, type Movie } from "../api";
import { MovieActions } from "../account";
import { useSession } from "../account";
import { MovieGrid, Notice, Pending, Poster, useLoad } from "./ui";

const popular = (signal: AbortSignal) =>
  catalogue({ sort: "popular", limit: "6" }, signal);
const newest = (signal: AbortSignal) =>
  catalogue({ sort: "newest", limit: "6" }, signal);
const genres = (signal: AbortSignal) =>
  apiGet<string[]>("/movies/genres", signal);
const genreLabel = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
function Shelf({ title, load }: { title: string; load: typeof popular }) {
  const { data, error } = useLoad(load);
  return (
    <section className="block">
      <h2>{title}</h2>
      {data ? (
        <MovieGrid items={data.items} />
      ) : error ? (
        <Notice error>{error}</Notice>
      ) : (
        <Pending />
      )}
    </section>
  );
}
export function Home() {
  const featured = useLoad(popular);
  const tags = useLoad(genres);
  const movie = featured.data?.items[0];
  const { signedIn } = useSession();
  return (
    <>
      <section className="feature">
        {movie && <Poster movie={movie} backdrop />}
        <div className="feature-content">
          <p className="muted">
            {movie ? "Featured from the catalogue" : "CineMatch"}
          </p>
          <h1 className="feature-title">
            {movie?.title ?? "Find your next film"}
          </h1>
          <p>
            {movie?.overview?.slice(0, 220) ||
              "Explore the catalogue by title, genre and release year."}
          </p>
          <div className="layout-row">
            <Link
              className="btn primary"
              to={movie ? "/movies/" + movie.canonicalId : "/discover"}
            >
              {movie ? "View movie" : "Discover movies"}
            </Link>
            {movie && (
              <Link className="btn" to="/discover">
                Search catalogue
              </Link>
            )}
            {signedIn && (
              <Link className="btn" to="/recommendations">
                Your recommendations
              </Link>
            )}
          </div>
          {featured.error && <Notice error>{featured.error}</Notice>}
        </div>
      </section>
      {tags.data?.length ? (
        <section className="block">
          <h2>Browse by genre</h2>
          <div className="layout-row">
            {tags.data.slice(0, 12).map((tag) => (
              <Link
                className="btn"
                key={tag}
                to={"/discover?" + new URLSearchParams({ genre: tag })}
              >
                {genreLabel(tag)}
              </Link>
            ))}
          </div>
        </section>
      ) : null}
      <section className="block">
        <h2>Popular movies</h2>
        {featured.data ? (
          <MovieGrid items={featured.data.items} />
        ) : featured.error ? (
          <Notice error>Popular movies are unavailable.</Notice>
        ) : (
          <Pending />
        )}
      </section>
      <Shelf title="Recent releases" load={newest} />
    </>
  );
}
export function Discover() {
  const [params, setParams] = useSearchParams();
  const filterKey = params.toString();
  const query = params.get("q") ?? "";
  const [input, setInput] = useState(query);
  const [suggested, setSuggested] = useState<Movie[]>([]);
  const [retry, setRetry] = useState(0);
  const genreData = useLoad(genres);
  const load = useCallback(
    (signal: AbortSignal) => {
      const filter = Object.fromEntries(new URLSearchParams(filterKey));
      return catalogue({ ...filter, limit: "18" }, signal);
    },
    [filterKey],
  );
  const result = useLoad(load, retry);
  useEffect(() => {
    if (input.trim().length < 3 || input.trim() === query) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void apiGet<Movie[]>(
        "/movies/suggestions?" + new URLSearchParams({ q: input.trim() }),
        controller.signal,
      ).then(
        (rows) => {
          if (!controller.signal.aborted) setSuggested(rows);
        },
        () => {},
      );
    }, 280);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [input, query]);
  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const next = new URLSearchParams();
    for (const [key, value] of data)
      if (String(value).trim()) next.set(key, String(value).trim());
    setSuggested([]);
    setParams(next);
  }
  const currentPage = Number(params.get("page") ?? "1");
  const go = (page: number) => {
    const next = new URLSearchParams(params);
    next.set("page", String(page));
    setParams(next);
    window.scrollTo({ top: 0 });
  };
  return (
    <>
      <h1>Discover movies</h1>
      <form
        className="panel"
        onSubmit={search}
        key={filterKey.replace(/&?page=\d+/, "")}
      >
        <label className="searchbox">
          Movie title{" "}
          <input
            name="q"
            type="search"
            value={input}
            maxLength={100}
            onChange={(e) => {
              setInput(e.target.value);
              setSuggested([]);
            }}
            placeholder="Search the catalogue"
          />
        </label>
        {suggested.length > 0 && (
          <ul className="plain-list" aria-label="Title suggestions">
            {suggested.map((m) => (
              <li key={m.canonicalId}>
                <Link to={"/movies/" + m.canonicalId}>
                  {m.title} {m.year ?? ""}
                </Link>
              </li>
            ))}
          </ul>
        )}
        <div className="filters">
          <label>
            Genre{" "}
            <select name="genre" defaultValue={params.get("genre") ?? ""}>
              <option value="">All genres</option>
              {Array.from(
                new Set([
                  ...(params.get("genre") ? [params.get("genre")!] : []),
                  ...(genreData.data ?? []),
                ]),
              ).map((name) => (
                <option key={name} value={name}>
                  {genreLabel(name)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Year{" "}
            <input
              name="year"
              type="number"
              min={1}
              max={9999}
              defaultValue={params.get("year") ?? ""}
              placeholder="Any year"
            />
          </label>
          <label>
            Language code{" "}
            <input
              name="language"
              pattern="[a-z]{2,3}"
              maxLength={3}
              defaultValue={params.get("language") ?? ""}
              placeholder="e.g. en"
            />
          </label>
          <label>
            Catalogue rating{" "}
            <select
              name="ratingMin"
              defaultValue={params.get("ratingMin") ?? ""}
            >
              <option value="">Any rating</option>
              {[5, 6, 7, 8, 9].map((n) => (
                <option value={n} key={n}>
                  {n}+ / 10
                </option>
              ))}
            </select>
          </label>
          <label>
            Sort by{" "}
            <select name="sort" defaultValue={params.get("sort") ?? ""}>
              <option value="">Catalogue order</option>
              <option value="popular">Popularity</option>
              <option value="newest">Release year</option>
            </select>
          </label>
        </div>
        <div className="layout-row">
          <button className="primary">Apply filters</button>
          <button
            type="button"
            onClick={() => {
              setInput("");
              setSuggested([]);
              setParams({});
              setRetry((n) => n + 1);
            }}
          >
            Reset
          </button>
        </div>
      </form>
      <section className="block" aria-label="Search results">
        {result.error ? (
          <>
            <Notice error>{result.error}</Notice>
            <button onClick={() => setRetry((n) => n + 1)}>Retry</button>
          </>
        ) : result.data ? (
          <MovieGrid items={result.data.items} />
        ) : (
          <Pending label="Loading movies…" />
        )}
        {result.data && (currentPage > 1 || result.data.hasMore) && (
          <div className="layout-row block">
            <button
              onClick={() => go(currentPage - 1)}
              disabled={currentPage <= 1}
            >
              Previous page
            </button>
            <span aria-live="polite">Page {currentPage}</span>
            <button
              onClick={() => go(currentPage + 1)}
              disabled={!result.data.hasMore || currentPage >= 10000}
            >
              Next page
            </button>
          </div>
        )}
      </section>
    </>
  );
}
type Community = { count: number; average: number | null };
type Review = {
  content: string;
  user: { displayName: string };
  updatedAt: string;
};
export function MoviePage() {
  const { id } = useParams();
  const canonical = Number(id);
  if (!/^(0|[1-9]\d*)$/.test(id ?? "") || canonical > 2147483647)
    return <Notice error>Movie unavailable.</Notice>;
  return <MovieInfo canonical={canonical} key={canonical} />;
}
function MovieInfo({ canonical }: { canonical: number }) {
  const movieLoad = useCallback(
    (signal: AbortSignal) => details(canonical, signal),
    [canonical],
  );
  const also = useCallback(
    (signal: AbortSignal) => recommend(canonical, false, signal),
    [canonical],
  );
  const rating = useCallback(
    (signal: AbortSignal) =>
      apiGet<Community>("/movies/" + canonical + "/ratings", signal),
    [canonical],
  );
  const [page, setPage] = useState(1);
  const reviews = useCallback(
    (signal: AbortSignal) =>
      apiGet<Review[]>(
        `/movies/${canonical}/reviews?limit=6&page=${page}`,
        signal,
      ),
    [canonical, page],
  );
  const detail = useLoad(movieLoad);
  const [revision, setRevision] = useState(0);
  const community = useLoad(rating, revision);
  const comments = useLoad(reviews, revision);
  if (!detail.data)
    return detail.error ? (
      <>
        <Link to="/discover">Back to discover</Link>
        <Notice error>{detail.error}</Notice>
      </>
    ) : (
      <Pending label="Loading details…" />
    );
  const m = detail.data;
  return (
    <>
      <Link to="/discover">← Discover movies</Link>
      <section className="feature block">
        <Poster movie={m} backdrop />
        <div className="feature-content">
          <h1>{m.title}</h1>
          <p>
            {[
              m.releaseDate?.slice(0, 10) || m.year,
              m.runtimeMinutes ? `${m.runtimeMinutes} min` : null,
              m.language?.toUpperCase(),
            ]
              .filter(Boolean)
              .join(" · ") || "Release details unavailable"}
          </p>
        </div>
      </section>
      <div className="split block">
        <Poster movie={m} />
        <section>
          <h2>Overview</h2>
          <p>{m.overview || "Overview unavailable."}</p>
          {!!m.genres?.length && (
            <div className="layout-row">
              {m.genres.map((name) => (
                <Link
                  key={name}
                  className="pill"
                  to={"/discover?" + new URLSearchParams({ genre: name })}
                >
                  {genreLabel(name)}
                </Link>
              ))}
            </div>
          )}
          <div className="layout-row block">
            <span className="pill">
              Catalogue rating{" "}
              {m.ratingMean == null
                ? "unavailable"
                : m.ratingMean.toFixed(1) + " / 10"}
            </span>
            <span className="pill">
              CineMatch community{" "}
              {community.data?.average == null
                ? "—"
                : community.data.average.toFixed(1) +
                  " / 5 (" +
                  community.data.count +
                  ")"}
            </span>
          </div>
          <div className="block">
            <MovieActions
              id={canonical}
              onChange={() => setRevision((n) => n + 1)}
            />
          </div>
        </section>
      </div>
      <section className="block">
        <h2>Community reviews</h2>
        {comments.error ? (
          <Notice error>{comments.error}</Notice>
        ) : comments.data?.length ? (
          <ul className="plain-list">
            {comments.data.map((r, i) => (
              <li className="panel" key={i}>
                <strong>{r.user.displayName}</strong>
                <p className="review-text">{r.content}</p>
              </li>
            ))}
          </ul>
        ) : comments.data ? (
          <Notice>No reviews on this page.</Notice>
        ) : (
          <Pending />
        )}
        {(page > 1 || (comments.data?.length ?? 0) === 6) && (
          <div className="layout-row">
            <button disabled={page <= 1} onClick={() => setPage((n) => n - 1)}>
              Previous reviews
            </button>
            <button
              disabled={(comments.data?.length ?? 0) < 6 || page >= 1000}
              onClick={() => setPage((n) => n + 1)}
            >
              More reviews
            </button>
          </div>
        )}
      </section>
      <section className="block">
        <Similar load={also} />
      </section>
    </>
  );
}
function Similar({
  load,
}: {
  load: (signal: AbortSignal) => Promise<import("../api").Picked[]>;
}) {
  const [retry, setRetry] = useState(0);
  const result = useLoad(load, retry);
  return (
    <>
      <h2>Similar movies</h2>
      {result.error ? (
        <>
          <Notice error>Similar recommendations are unavailable.</Notice>
          <button onClick={() => setRetry((n) => n + 1)}>Try again</button>
        </>
      ) : result.data ? (
        <MovieGrid items={result.data} />
      ) : (
        <Pending label="Finding similar movies…" />
      )}
    </>
  );
}
