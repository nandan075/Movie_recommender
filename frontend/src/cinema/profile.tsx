import { useState, useCallback, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { json, strings, useAction, useSession } from "../account";
import { Notice, Pending, useLoad } from "./ui";
import { PageBar, type Saved } from "./collections";
type Profile = {
  displayName: string;
  email: string;
  profile: { bio: string; trackViews: boolean };
  genres: string[];
  languages: string[];
};
type SessionRow = {
  id: string;
  current: boolean;
  createdAt: string;
  expiresAt: string;
};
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
