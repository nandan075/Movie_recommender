import { Accounts, AccountPanel, MovieActions } from "./account";
import { useState, useEffect } from "react";
import {
  preview,
  details,
  recommend,
  type Movie,
  type Picked,
  type Page,
} from "./api";

function Projector() {
  return (
    <svg className="projector" viewBox="0 0 500 320" aria-hidden="true">
      <defs>
        <linearGradient id="beam">
          <stop stopColor="#f8dd9b" stopOpacity="0" />
          <stop offset="1" stopColor="#fff0b2" />
        </linearGradient>
        <g id="reel">
          <circle r="63" fill="#ffb64e" stroke="#142824" strokeWidth="5" />
          <circle r="54" fill="none" stroke="#173833" strokeWidth="2" />
          {Array.from({ length: 6 }, (_, i) => (
            <circle
              key={i}
              cy="-35"
              r="14"
              transform={"rotate(" + i * 60 + ")"}
              fill="#12332e"
            />
          ))}
          <circle r="9" fill="#153833" />
          <circle r="3" fill="#ffde97" />
        </g>
        <path
          id="star"
          d="M0-18Q2-2 15 0Q2 2 0 18Q-2 2-15 0Q-2-2 0-18"
          fill="#faeaba"
        />
      </defs>
      <path d="M0 50L230 166V209L0 313Z" fill="url(#beam)" />
      <g transform="translate(315 150) rotate(-6)">
        <path
          d="M-17 94L-39 159M54 94L91 160"
          stroke="#91bbae"
          strokeWidth="13"
        />
        <rect
          x="-66"
          y="-30"
          width="190"
          height="134"
          rx="18"
          fill="#fb6e4e"
          stroke="#132c28"
          strokeWidth="5"
        />
        <path
          d="M-66 20h-47v39h47M-107 9l-21-8v78l21-9Z"
          fill="#fee3a4"
          stroke="#142824"
          strokeWidth="5"
        />
        <rect x="-47" y="0" width="118" height="81" rx="10" fill="#b94131" />
        <path d="M0 17L34 40L0 63Z" fill="#fff1cf" />
        {[0, 1, 2, 3, 4].map((i) => (
          <path
            key={i}
            d={"M84 " + (18 + i * 9) + "h23"}
            stroke="#1a3630"
            strokeWidth="4"
          />
        ))}
        <use href="#reel" x="-31" y="-61" />
        <use href="#reel" x="101" y="-61" />
      </g>
      <use href="#star" x="122" y="60" />
      <use
        href="#star"
        x="163"
        y="93"
        transform="translate(65 36) scale(.55)"
      />
      <use href="#star" x="468" y="178" />
    </svg>
  );
}
function MovieDetails({
  id,
  open,
  close,
}: {
  id: number;
  open: (id: number) => void;
  close: () => void;
}) {
  const [movie, setMovie] = useState<Movie | null>(null);
  const [failed, setFailed] = useState(false);
  const [personal, setPersonal] = useState(false);
  const [items, setItems] = useState<Picked[] | null>(null);
  const [offline, setOffline] = useState(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    details(id, c.signal)
      .then((x) => {
        if (!c.signal.aborted) setMovie(x);
      })
      .catch(() => {
        if (!c.signal.aborted) setFailed(true);
      });
    return () => c.abort();
  }, [id]);
  useEffect(() => {
    if (!movie) return;
    const c = new AbortController();
    recommend(id, personal, c.signal)
      .then((x) => {
        if (!c.signal.aborted) setItems(x);
      })
      .catch(() => {
        if (!c.signal.aborted) setOffline(true);
      });
    return () => c.abort();
  }, [id, movie, personal, retry]);
  const change = (mode: boolean) => {
    setPersonal(mode);
    setItems(null);
    setOffline(false);
    setRetry((n) => n + 1);
  };
  return (
    <section className="py-8" aria-label="Movie details">
      <button onClick={close}>← Back to catalog</button>
      {failed ? (
        <p role="alert" className="notice mt-4">
          Movie unavailable.
        </p>
      ) : !movie ? (
        <p role="status">Loading details…</p>
      ) : (
        <>
          <h2 className="mt-5">{movie.title}</h2>
          <p className="text-sm">
            #{movie.canonicalId} · {movie.year ?? "Year unknown"} ·{" "}
            {movie.language?.toUpperCase() ?? "Language unknown"}
          </p>
          <p className="my-4 max-w-3xl">
            {movie.overview || "Overview unavailable."}
          </p>
          <MovieActions id={id} />
          <div className="flex flex-wrap gap-3 mb-4">
            <button aria-pressed={!personal} onClick={() => change(false)}>
              Similar movies
            </button>
            <button aria-pressed={personal} onClick={() => change(true)}>
              Use as a 5-star favorite
            </button>
          </div>
          {personal && (
            <p className="mb-3 text-sm">
              Based on this favorite for this preview only. No rating is saved.
            </p>
          )}
          {offline ? (
            <div role="alert" className="notice">
              Recommendations unavailable.{" "}
              <button onClick={() => change(personal)}>Try again</button>
            </div>
          ) : !items ? (
            <p role="status">Finding recommendations…</p>
          ) : !items.length ? (
            <p className="notice">No matching recommendations.</p>
          ) : (
            <ol
              className="grid md:grid-cols-2 gap-3"
              aria-label="Recommendations"
            >
              {items.map((x) => (
                <li key={x.canonicalId} className="rounded-xl">
                  <button
                    className="movie-row"
                    onClick={() => open(x.canonicalId)}
                  >
                    <span className="ticket">#{x.rank}</span>
                    <span>
                      {x.title} {x.year && "(" + x.year + ")"}
                    </span>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}

export function App() {
  return (
    <Accounts>
      <Catalogue />
    </Accounts>
  );
}
function Catalogue() {
  const [data, setData] = useState<Page | null>(null);
  const [query, setQuery] = useState("");
  const [term, setTerm] = useState("");
  const [pages, setPages] = useState<number[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    preview(c.signal, query, pages.at(-1))
      .then((rows) => {
        if (!c.signal.aborted) setData(rows);
      })
      .catch(() => {
        if (!c.signal.aborted) setError(true);
      });
    return () => c.abort();
  }, [attempt, query, pages]);
  const refresh = () => {
    setError(false);
    setData(null);
    setAttempt((n) => n + 1);
  };
  return (
    <main className="mx-auto max-w-6xl px-5 md:px-10">
      <header className="flex items-center justify-between py-7">
        <div className="flex items-center gap-2 font-bold text-2xl tracking-tight">
          <span className="logo">▶</span>CineMatch
        </div>
        <span role="status" className="status">
          <i
            style={{
              background: error ? "#cc4a31" : data ? "#22805b" : "#cb9232",
            }}
          />
          {error ? "API offline" : data ? "API connected" : "Connecting…"}
        </span>
      </header>
      <AccountPanel />
      <section className="hero">
        <div className="relative z-10">
          <small>DEVELOPMENT PREVIEW</small>
          <h1>
            Movie catalog<span>.</span>
          </h1>
          <p>Find a title and explore recommendations from CineMatch.</p>
        </div>
        <Projector />
      </section>
      {selected !== null ? (
        <MovieDetails
          key={selected}
          id={selected}
          open={setSelected}
          close={() => setSelected(null)}
        />
      ) : (
        <section className="py-9">
          <div className="flex items-center justify-between mb-5">
            <h2>Catalog preview</h2>
            <button onClick={refresh} disabled={!data && !error}>
              <span aria-hidden="true">↻</span> Refresh
            </button>
          </div>
          <form
            className="flex gap-2 mb-4"
            onSubmit={(e) => {
              e.preventDefault();
              setQuery(term.trim());
              setPages([]);
              refresh();
            }}
          >
            <input
              type="search"
              aria-label="Search movies"
              maxLength={100}
              className="min-w-0 flex-1 rounded-full bg-white border border-neutral-300 px-4 py-2"
              value={term}
              placeholder="Search by title"
              onChange={(e) => setTerm(e.target.value)}
            />
            <button type="submit">Search</button>
          </form>
          {error ? (
            <div role="alert" className="notice">
              Unable to load the catalog. Check the API and database, then
              refresh.
            </div>
          ) : !data ? (
            <div className="notice">Loading movies…</div>
          ) : !data.items.length ? (
            <div className="notice">
              {query
                ? "No movies match this title."
                : "No movies have been imported yet."}
            </div>
          ) : (
            <ul className="grid md:grid-cols-2 gap-3">
              {data.items.map((movie) => (
                <li className="rounded-xl" key={movie.canonicalId}>
                  <button
                    className="movie-row"
                    onClick={() => setSelected(movie.canonicalId)}
                  >
                    <span className="ticket">#{movie.canonicalId}</span>
                    <span className="min-w-0">
                      <span className="font-semibold break-words">
                        {movie.title}
                      </span>
                      <span className="block text-sm mt-1 text-neutral-600">
                        {[movie.year, movie.language?.toUpperCase()]
                          .filter(Boolean)
                          .join(" · ") || "Metadata unavailable"}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <nav aria-label="Catalog pages" className="flex gap-3 mt-5">
            {pages.length > 0 && (
              <button
                onClick={() => {
                  setPages(pages.slice(0, -1));
                  refresh();
                }}
              >
                Previous
              </button>
            )}
            {data?.hasMore && (
              <button
                onClick={() => {
                  const last = data.items.at(-1);
                  if (last) {
                    setPages([...pages, last.canonicalId]);
                    refresh();
                  }
                }}
              >
                Next
              </button>
            )}
          </nav>
        </section>
      )}
    </main>
  );
}
