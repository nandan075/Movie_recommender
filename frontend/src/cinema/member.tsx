import { useCallback, useState, type FormEvent, type ReactNode } from "react";
import {
  Link,
  Navigate,
  useLocation,
  useNavigate,
  useParams,
} from "react-router-dom";
import { json, strings, useAction, useSession } from "../account";
import { apiGet, type Picked } from "../api";
import { CollectionLinks, MovieGrid, Notice, Pending, useLoad } from "./ui";

type Profile = {
  displayName: string;
  email: string;
  profile: { bio: string; trackViews: boolean };
  genres: string[];
  languages: string[];
};
type MovieRef = { canonicalId: number; title: string; year?: number };
type Saved = { movie: MovieRef; value?: string; content?: string };
type Watchlist = {
  id: string;
  name: string;
  isPublic: boolean;
  items?: Saved[];
};
type SessionRow = {
  id: string;
  current: boolean;
  createdAt: string;
  expiresAt: string;
};
type Suggestions = { version: string; items: Picked[] };
export function MemberOnly({ children }: { children: ReactNode }) {
  const auth = useSession();
  const location = useLocation();
  return auth.checking ? (
    <Pending label="Restoring session…" />
  ) : auth.signedIn ? (
    children
  ) : (
    <Navigate to="/login" state={{ from: location.pathname }} replace />
  );
}
export function Login({ register = false }: { register?: boolean }) {
  const auth = useSession(),
    navigate = useNavigate(),
    location = useLocation();
  const { busy, run, message } = useAction();
  const requested = (location.state as { from?: string } | null)?.from;
  const next =
    requested?.startsWith("/") && !requested.startsWith("//")
      ? requested
      : "/account";
  if (auth.signedIn) return <Navigate to={next} replace />;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget));
    void run(async () => {
      if (register) {
        await auth.call("/auth/register", json("POST", body));
        navigate("/login", { state: { registered: true, from: requested } });
      } else {
        await auth.login(body);
        navigate(next, { replace: true });
      }
    });
  }
  return (
    <section className="auth-form panel">
      <h1>{register ? "Create account" : "Sign in"}</h1>
      {(location.state as { registered?: boolean } | null)?.registered && (
        <Notice>
          Registration submitted. Sign in to set your preferences or start
          browsing.
        </Notice>
      )}
      {auth.checking && <Pending label="Restoring session…" />}
      {message && <Notice error>{message}</Notice>}
      <form onSubmit={submit}>
        {register && (
          <label>
            Display name{" "}
            <input
              required
              name="displayName"
              maxLength={100}
              autoComplete="nickname"
            />
          </label>
        )}
        <label>
          Email{" "}
          <input
            required
            name="email"
            type="email"
            autoComplete="email"
            maxLength={320}
          />
        </label>
        <label>
          Password{" "}
          <input
            required
            name="password"
            type="password"
            minLength={12}
            maxLength={128}
            autoComplete={register ? "new-password" : "current-password"}
          />
        </label>
        <button className="primary" disabled={busy || auth.checking}>
          {busy ? "Submitting…" : register ? "Register" : "Sign in"}
        </button>
      </form>
      <p>
        <Link to={register ? "/login" : "/register"}>
          {register ? "Already registered? Sign in" : "Create an account"}
        </Link>
      </p>
      {!register && (
        <div className="layout-row">
          <Link to="/reset">Forgot password</Link>
          <button
            disabled={busy || auth.checking}
            onClick={() => void run(auth.restore)}
          >
            Resume session
          </button>
        </div>
      )}
    </section>
  );
}
const resetSupport = (signal: AbortSignal) =>
  apiGet<{ enabled: boolean }>("/auth/reset-availability", signal);
export function Reset() {
  const { call } = useSession();
  const { data, error } = useLoad(resetSupport);
  const { busy, run, message, setMessage } = useAction();
  const [code, setCode] = useState(false),
    [notice, setNotice] = useState("");
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const body = Object.fromEntries(new FormData(form));
    void run(async () => {
      await call(
        code ? "/auth/reset-password" : "/auth/forgot-password",
        json("POST", body),
      );
      form.reset();
      setNotice(
        code
          ? "Password set. You can sign in."
          : "If eligible, the account will receive reset instructions.",
      );
    });
  }
  return (
    <section className="panel auth-form">
      <h1>Password reset</h1>
      {error ? (
        <Notice error>{error}</Notice>
      ) : !data ? (
        <Pending />
      ) : !data.enabled ? (
        <Notice>Password reset is unavailable on this deployment.</Notice>
      ) : (
        <>
          <form onSubmit={submit} key={String(code)}>
            {code ? (
              <>
                <label>
                  Reset code{" "}
                  <input
                    name="token"
                    required
                    maxLength={43}
                    autoComplete="one-time-code"
                  />
                </label>
                <label>
                  New password{" "}
                  <input
                    type="password"
                    name="newPassword"
                    minLength={12}
                    maxLength={128}
                    required
                    autoComplete="new-password"
                  />
                </label>
              </>
            ) : (
              <label>
                Email{" "}
                <input
                  name="email"
                  type="email"
                  required
                  autoComplete="email"
                />
              </label>
            )}
            <button disabled={busy} className="primary">
              {code ? "Set password" : "Request reset"}
            </button>
            <button
              disabled={busy}
              type="button"
              onClick={() => {
                setCode((n) => !n);
                setNotice("");
                setMessage("");
              }}
            >
              {code ? "Request a code" : "I have a code"}
            </button>
          </form>
        </>
      )}
      {message && <Notice error>{message}</Notice>}
      {notice && <Notice>{notice}</Notice>}
      <p>
        <Link to="/login">Back to sign in</Link>
      </p>
    </section>
  );
}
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
export function Favorites() {
  const { call } = useSession();
  const [page, setPage] = useState(1),
    [revision, setRevision] = useState(0);
  const load = useCallback(
    (signal: AbortSignal) =>
      call<Saved[]>("/users/me/favorites?page=" + page, { signal }),
    [call, page],
  );
  const { data, error } = useLoad(load, revision);
  const action = useAction();
  return (
    <>
      <h1>Favorites</h1>
      {error ? (
        <Notice error>{error}</Notice>
      ) : !data ? (
        <Pending />
      ) : data.length ? (
        <ul className="plain-list">
          {data.map(({ movie }) => (
            <li className="panel layout-row spread" key={movie.canonicalId}>
              <Link to={"/movies/" + movie.canonicalId}>{movie.title}</Link>
              <button
                disabled={action.busy}
                onClick={() =>
                  void action.run(async () => {
                    await call("/users/me/favorites/" + movie.canonicalId, {
                      method: "DELETE",
                    });
                    setRevision((n) => n + 1);
                  })
                }
              >
                Remove favorite
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <Notice>No favorites here yet.</Notice>
      )}
      {action.message && <Notice error>{action.message}</Notice>}
      <PageBar page={page} setPage={setPage} more={data?.length === 20} />
    </>
  );
}
function PageBar({
  page,
  setPage,
  more,
}: {
  page: number;
  setPage: (n: number) => void;
  more: boolean;
}) {
  return page > 1 || more ? (
    <div className="layout-row block">
      <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
        Previous
      </button>
      <span>Page {page}</span>
      <button
        disabled={!more || page >= 1000}
        onClick={() => setPage(page + 1)}
      >
        Next
      </button>
    </div>
  ) : null;
}
export function Watchlists() {
  const { call } = useSession(),
    navigate = useNavigate();
  const [page, setPage] = useState(1);
  const load = useCallback(
    (signal: AbortSignal) =>
      call<Watchlist[]>("/users/me/watchlists?page=" + page, { signal }),
    [call, page],
  );
  const { data, error } = useLoad(load);
  const { busy, run, message } = useAction();
  return (
    <>
      <h1>Watchlists</h1>
      <form
        className="panel"
        onSubmit={(e) => {
          e.preventDefault();
          const input = new FormData(e.currentTarget);
          void run(async () => {
            const list = await call<Watchlist>(
              "/users/me/watchlists",
              json("POST", {
                name: input.get("name"),
                isPublic: input.has("isPublic"),
              }),
            );
            navigate("/watchlists/" + list.id);
          });
        }}
      >
        <label>
          Watchlist name <input required name="name" maxLength={80} />
        </label>
        <label className="checkbox">
          <input name="isPublic" type="checkbox" /> Shared via link
        </label>
        <button className="primary" disabled={busy}>
          Create watchlist
        </button>
        {message && <Notice error>{message}</Notice>}
      </form>
      <section className="block">
        {error ? (
          <Notice error>{error}</Notice>
        ) : data?.length ? (
          <ul className="plain-list">
            {data.map((l) => (
              <li className="panel layout-row spread" key={l.id}>
                <Link to={"/watchlists/" + l.id}>{l.name}</Link>
                <span className="pill">
                  {l.isPublic ? "Shared" : "Private"}
                </span>
              </li>
            ))}
          </ul>
        ) : data ? (
          <Notice>No watchlists yet.</Notice>
        ) : (
          <Pending />
        )}
        <PageBar page={page} setPage={setPage} more={data?.length === 20} />
      </section>
    </>
  );
}
export function ListDetail({ shared = false }: { shared?: boolean }) {
  const { id } = useParams();
  const { call } = useSession(),
    navigate = useNavigate();
  const [page, setPage] = useState(1),
    [revision, setRevision] = useState(0),
    [confirm, setConfirm] = useState(false),
    [status, setStatus] = useState("");
  const path = (shared ? "/watchlists/" : "/users/me/watchlists/") + id;
  const load = useCallback(
    (signal: AbortSignal) => {
      const url = path + "?page=" + page;
      return shared
        ? apiGet<Watchlist>(url, signal)
        : call<Watchlist>(url, { signal });
    },
    [call, page, path, shared],
  );
  const { data, error } = useLoad(load, revision);
  const { busy, run, message } = useAction();
  if (!data) return error ? <Notice error>{error}</Notice> : <Pending />;
  return (
    <>
      <h1>{data.name}</h1>
      {!shared && (
        <form
          className="panel"
          key={data.id + data.name + data.isPublic}
          onSubmit={(e) => {
            e.preventDefault();
            const fd = new FormData(e.currentTarget);
            void run(async () => {
              await call(
                path,
                json("PUT", {
                  name: fd.get("name"),
                  isPublic: fd.has("isPublic"),
                }),
              );
              setStatus("Watchlist updated.");
              setRevision((r) => r + 1);
            });
          }}
        >
          <label>
            Watchlist name{" "}
            <input
              required
              name="name"
              defaultValue={data.name}
              maxLength={80}
            />
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              name="isPublic"
              defaultChecked={data.isPublic}
            />{" "}
            Shared via link
          </label>
          <div className="layout-row">
            <button className="primary" disabled={busy}>
              Save watchlist
            </button>
            {data.isPublic && (
              <Link to={"/shared/" + id}>Open shared link</Link>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirm(true)}
            >
              Delete watchlist
            </button>
          </div>
        </form>
      )}
      {confirm && (
        <div className="panel block">
          <p>Delete this watchlist and remove its memberships?</p>
          <div className="layout-row">
            <button
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await call(path, { method: "DELETE" });
                  navigate("/watchlists");
                })
              }
            >
              Confirm deletion
            </button>
            <button onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </div>
      )}
      <section className="block">
        <h2>Movies</h2>
        {shared || !data.items?.length ? (
          <CollectionLinks items={data.items ?? []} />
        ) : (
          <ul className="plain-list">
            {data.items.map(({ movie }) => (
              <li className="panel layout-row spread" key={movie.canonicalId}>
                <Link to={"/movies/" + movie.canonicalId}>{movie.title}</Link>
                <button
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      await call(path + "/items/" + movie.canonicalId, {
                        method: "DELETE",
                      });
                      setStatus("Movie removed.");
                      setRevision((r) => r + 1);
                    })
                  }
                >
                  Remove movie
                </button>
              </li>
            ))}
          </ul>
        )}
        <PageBar
          page={page}
          setPage={setPage}
          more={data.items?.length === 20}
        />
      </section>
      {message && <Notice error>{message}</Notice>}
      {status && <Notice>{status}</Notice>}
    </>
  );
}
export function ProfilePage() {
  const { call, forget } = useSession(),
    navigate = useNavigate();
  const [revision, setRevision] = useState(0),
    [confirm, setConfirm] = useState(false),
    [status, setStatus] = useState("");
  const load = useCallback(
    (signal: AbortSignal) => call<Profile>("/users/me", { signal }),
    [call],
  );
  const profile = useLoad(load, revision);
  const sessions = useCallback(
    (signal: AbortSignal) =>
      call<SessionRow[]>("/users/me/sessions", { signal }),
    [call],
  );
  const active = useLoad(sessions, revision);
  const { busy, run, message } = useAction();
  function submit(
    e: FormEvent<HTMLFormElement>,
    path: string,
    map: (f: FormData) => object,
    method = "PUT",
  ) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    void run(async () => {
      await call(path, json(method, map(fd)));
      if (path === "/auth/password") {
        forget();
        navigate("/login");
        return;
      }
      setStatus("Changes saved.");
      setRevision((r) => r + 1);
    });
  }
  if (!profile.data)
    return profile.error ? <Notice error>{profile.error}</Notice> : <Pending />;
  const u = profile.data;
  return (
    <>
      <h1>Account</h1>
      <p className="muted">{u.email}</p>
      <div className="settings">
        <form
          className="panel"
          onSubmit={(e) =>
            submit(e, "/users/me", (f) => ({
              displayName: f.get("displayName"),
              bio: f.get("bio"),
              trackViews: f.has("trackViews"),
            }))
          }
        >
          <h2>Profile</h2>
          <label>
            Display name{" "}
            <input
              required
              maxLength={100}
              name="displayName"
              defaultValue={u.displayName}
            />
          </label>
          <label>
            Bio{" "}
            <textarea name="bio" maxLength={400} defaultValue={u.profile.bio} />
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              name="trackViews"
              defaultChecked={u.profile.trackViews}
            />{" "}
            Allow view and click tracking
          </label>
          <button disabled={busy} className="primary">
            Save profile
          </button>
        </form>
        <form
          className="panel"
          onSubmit={(e) =>
            submit(e, "/users/me/preferences", (f) => ({
              genres: strings(f.get("genres")),
              languages: strings(f.get("languages")),
            }))
          }
        >
          <h2>Preferences</h2>
          <label>
            Preferred genres{" "}
            <input
              name="genres"
              placeholder="action, drama"
              defaultValue={u.genres.join(", ")}
            />
          </label>
          <label>
            Preferred language codes{" "}
            <input
              name="languages"
              placeholder="en, hi"
              defaultValue={u.languages.join(", ")}
            />
          </label>
          <p className="muted">
            Separate up to 12 choices with commas. You can leave these fields
            blank.
          </p>
          <button disabled={busy} className="primary">
            Save preferences
          </button>
        </form>
        <form
          className="panel"
          onSubmit={(e) =>
            submit(
              e,
              "/auth/password",
              (f) => ({
                currentPassword: f.get("currentPassword"),
                newPassword: f.get("newPassword"),
              }),
              "POST",
            )
          }
        >
          <h2>Change password</h2>
          <label>
            Current password{" "}
            <input
              name="currentPassword"
              type="password"
              required
              maxLength={128}
              autoComplete="current-password"
            />
          </label>
          <label>
            New password{" "}
            <input
              name="newPassword"
              type="password"
              minLength={12}
              maxLength={128}
              required
              autoComplete="new-password"
            />
          </label>
          <button disabled={busy}>Change password</button>
        </form>
        <section className="panel">
          <h2>Active sessions</h2>
          {active.error ? (
            <Notice error>{active.error}</Notice>
          ) : !active.data ? (
            <Pending />
          ) : (
            <ul className="plain-list">
              {active.data.map((s) => (
                <li key={s.id} className="layout-row spread">
                  <span>
                    {s.current
                      ? "Current session"
                      : "Signed in " + s.createdAt.slice(0, 10)}
                  </span>
                  {!s.current && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          await call("/users/me/sessions/" + s.id, {
                            method: "DELETE",
                          });
                          setRevision((r) => r + 1);
                        })
                      }
                    >
                      Revoke session
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <button
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await call("/auth/logout-all", { method: "POST" });
                forget();
                navigate("/login");
              })
            }
          >
            Sign out everywhere
          </button>
        </section>
      </div>
      {message && <Notice error>{message}</Notice>}
      {status && <Notice>{status}</Notice>}
      <section className="block">
        <h2>Your activity</h2>
        <div className="settings">
          <History mode="ratings" />
          <History mode="reviews" />
        </div>
      </section>
      <section className="panel block">
        <h2>Deactivate account</h2>
        <p>
          Deactivation revokes access and hides shared lists. Your stored
          records are retained.
        </p>
        {confirm ? (
          <div className="layout-row">
            <button
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await call("/users/me", { method: "DELETE" });
                  forget();
                  navigate("/");
                })
              }
            >
              Confirm deactivation
            </button>
            <button type="button" onClick={() => setConfirm(false)}>
              Cancel
            </button>
          </div>
        ) : (
          <button onClick={() => setConfirm(true)}>Deactivate account</button>
        )}
      </section>
    </>
  );
}
function History({ mode }: { mode: "ratings" | "reviews" }) {
  const { call } = useSession();
  const [page, setPage] = useState(1);
  const load = useCallback(
    (signal: AbortSignal) =>
      call<Saved[]>(`/users/me/${mode}?page=${page}`, { signal }),
    [call, mode, page],
  );
  const { data, error } = useLoad(load);
  return (
    <div className="panel">
      <h3>{mode === "ratings" ? "Ratings" : "Reviews"}</h3>
      {error ? (
        <Notice error>{error}</Notice>
      ) : data?.length ? (
        <ul className="plain-list">
          {data.map((r) => (
            <li key={r.movie.canonicalId}>
              <Link to={"/movies/" + r.movie.canonicalId}>{r.movie.title}</Link>
              <p className="review-text">{r.content ?? r.value + " / 5"}</p>
            </li>
          ))}
        </ul>
      ) : data ? (
        <Notice>Nothing here yet.</Notice>
      ) : (
        <Pending />
      )}
      <PageBar page={page} setPage={setPage} more={data?.length === 20} />
    </div>
  );
}
