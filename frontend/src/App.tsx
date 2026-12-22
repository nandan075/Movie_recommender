import { useState, useEffect } from "react";
import { preview, type Movie } from "./api";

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
export function App() {
  const [data, setData] = useState<Movie[] | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    preview(c.signal)
      .then((rows) => {
        if (!c.signal.aborted) setData(rows);
      })
      .catch(() => {
        if (!c.signal.aborted) setError(true);
      });
    return () => c.abort();
  }, [attempt]);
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
      <section className="hero">
        <div className="relative z-10">
          <small>DEVELOPMENT PREVIEW</small>
          <h1>
            Movie catalog<span>.</span>
          </h1>
          <p>Browse the first six titles in the CineMatch database.</p>
        </div>
        <Projector />
      </section>
      <section className="py-9">
        <div className="flex items-center justify-between mb-5">
          <h2>Catalog preview</h2>
          <button onClick={refresh} disabled={!data && !error}>
            <span aria-hidden="true">↻</span> Refresh
          </button>
        </div>
        {error ? (
          <div role="alert" className="notice">
            Unable to load the catalog. Check the API and database, then
            refresh.
          </div>
        ) : !data ? (
          <div className="notice">Loading movies…</div>
        ) : !data.length ? (
          <div className="notice">No movies have been imported yet.</div>
        ) : (
          <ul className="grid md:grid-cols-2 gap-3">
            {data.map((movie) => (
              <li
                className="flex items-center gap-4 rounded-xl p-5"
                key={movie.canonicalId}
              >
                <div className="ticket">#{movie.canonicalId}</div>
                <div className="min-w-0">
                  <h3 className="font-semibold break-words">{movie.title}</h3>
                  <p className="text-sm mt-1 text-neutral-600">
                    {[movie.year, movie.language?.toUpperCase()]
                      .filter(Boolean)
                      .join(" · ") || "Metadata unavailable"}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
