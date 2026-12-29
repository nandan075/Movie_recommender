import { Component, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Movie, Picked } from "../api";

export function useLoad<T>(
  load: (signal: AbortSignal) => Promise<T>,
  version = 0,
) {
  const [state, setState] = useState<{ data?: T; error?: string }>({});
  useEffect(() => {
    const controller = new AbortController();
    setState({});
    void load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data });
      },
      (error) => {
        if (!controller.signal.aborted) setState({ error: message(error) });
      },
    );
    return () => controller.abort();
  }, [load, version]);
  return state;
}
export function message(error: unknown) {
  return error instanceof Error ? error.message : "Request unavailable.";
}
export function Pending({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" aria-label={label}>
      <span className="sr-only">{label}</span>
      <div className="skeleton" aria-hidden="true" />
    </div>
  );
}
export function Notice({
  children,
  error = false,
}: {
  children: ReactNode;
  error?: boolean;
}) {
  return (
    <p className="status-card" role={error ? "alert" : "status"}>
      {children}
    </p>
  );
}
export function posterUrl(path: string | null | undefined, backdrop = false) {
  if (!path || !/^\/[a-z\d_-]+\.(jpg|jpeg|png|webp)$/i.test(path))
    return undefined;
  return "https://image.tmdb.org/t/p/" + (backdrop ? "w1280" : "w342") + path;
}
export function Poster({
  movie,
  backdrop = false,
}: {
  movie: Movie;
  backdrop?: boolean;
}) {
  const url = posterUrl(
    backdrop ? movie.backdropPath : movie.posterPath,
    backdrop,
  );
  const [failed, setFailed] = useState<string>();
  const image = url && failed !== url && (
    <img
      src={url}
      alt=""
      loading={backdrop ? "eager" : "lazy"}
      decoding="async"
      onError={() => setFailed(url)}
    />
  );
  return backdrop ? (
    image || null
  ) : (
    <span className="poster">
      {image || (
        <span className="poster-copy" aria-hidden="true">
          {movie.title}
        </span>
      )}
    </span>
  );
}
export function MovieGrid({ items }: { items: (Movie | Picked)[] }) {
  if (!items.length) return <Notice>No films to show.</Notice>;
  return (
    <ul className="movie-grid">
      {items.map((movie) => (
        <li key={movie.canonicalId}>
          <Link to={"/movies/" + movie.canonicalId} className="movie-card">
            <Poster movie={movie} />
            <span className="movie-title">{movie.title}</span>
            <span className="muted">
              {"rank" in movie ? "#" + movie.rank + " · " : ""}
              {movie.year ?? "Year unknown"}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
export function CollectionLinks({
  items,
}: {
  items: { movie: { title: string; canonicalId: number } }[];
}) {
  if (!items.length) return <Notice>This collection is empty.</Notice>;
  return (
    <ul className="plain-list">
      {items.map(({ movie }) => (
        <li key={movie.canonicalId}>
          <Link to={"/movies/" + movie.canonicalId}>{movie.title}</Link>
        </li>
      ))}
    </ul>
  );
}
export class SiteBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <main className="wrap">
        <h1>Something went wrong</h1>
        <a className="btn" href="/">
          Reload CineMatch
        </a>
      </main>
    ) : (
      this.props.children
    );
  }
}
