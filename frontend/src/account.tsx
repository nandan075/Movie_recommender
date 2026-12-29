import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { apiBase, type Picked } from "./api";

type Session = { accessToken: string };
type User = {
  displayName: string;
  profile: { bio: string; trackViews: boolean };
  genres: string[];
  languages: string[];
};
type List = { id: string; name: string; isPublic: boolean };
type Saved = { movie: { title: string; canonicalId: number }; value?: string };
const Auth = createContext<{
  signedIn: boolean;
  checking: boolean;
  forget: () => void;
  call: typeof send;
  login: (body: object) => Promise<void>;
  logout: () => Promise<void>;
  restore: () => Promise<void>;
} | null>(null);
let access = "";
let refreshRequest: Promise<void> | undefined;

async function request(path: string, init: RequestInit, token: string) {
  const response = await fetch(apiBase() + path, {
    ...init,
    credentials: "include",
    signal: init.signal
      ? AbortSignal.any([init.signal, AbortSignal.timeout(10000)])
      : AbortSignal.timeout(10000),
    headers: {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...init.headers,
    },
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw Object.assign(new Error(error.message ?? "Request unavailable"), {
      status: response.status,
    });
  }
  return response.status === 204 ? undefined : response.json();
}
function refresh() {
  refreshRequest ??= request(
    "/auth/refresh",
    { method: "POST", headers: { "X-CineMatch": "1" } },
    "",
  )
    .then((session: Session) => {
      access = session.accessToken;
    })
    .finally(() => {
      refreshRequest = undefined;
    });
  return refreshRequest;
}
async function send<T = void>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = access;
  try {
    return await request(path, init, token);
  } catch (error) {
    if ((error as { status?: number }).status !== 401 || !token) throw error;
    if (access === token)
      await refresh().catch((e) => {
        access = "";
        throw e;
      });
    return request(path, init, access);
  }
}
export const json = (method: string, body: object): RequestInit => ({
  method,
  body: JSON.stringify(body),
});
const marker = "cinematch-session";
export function Accounts({
  children,
  autoRestore = false,
}: {
  children: ReactNode;
  autoRestore?: boolean;
}) {
  const [signedIn, setSignedIn] = useState(Boolean(access));
  const [checking, setChecking] = useState(
    () => autoRestore && !access && sessionStorage.getItem(marker) === "1",
  );
  useEffect(() => {
    if (!checking) return;
    let active = true;
    void refresh()
      .then(
        () => {
          if (active) setSignedIn(Boolean(access));
        },
        (e) => {
          if ((e as { status?: number }).status === 401)
            sessionStorage.removeItem(marker);
        },
      )
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, [checking]);
  const forget = () => {
    access = "";
    sessionStorage.removeItem(marker);
    setSignedIn(false);
  };

  return (
    <Auth.Provider
      value={{
        signedIn,
        checking,
        forget,
        call: async (path, init) => {
          try {
            return await send(path, init);
          } finally {
            setSignedIn(Boolean(access));
            if (!access) sessionStorage.removeItem(marker);
          }
        },
        login: async (body) => {
          const s: Session = await request(
            "/auth/login",
            json("POST", body),
            "",
          );
          access = s.accessToken;
          sessionStorage.setItem(marker, "1");
          setSignedIn(true);
        },
        logout: async () => {
          await send("/auth/logout", { method: "POST" });
          forget();
        },
        restore: async () => {
          await refresh();
          sessionStorage.setItem(marker, "1");
          setSignedIn(true);
        },
      }}
    >
      {children}
    </Auth.Provider>
  );
}
export function useSession() {
  return useContext(Auth)!;
}
export function useAction() {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const run = async (fn: () => Promise<void>) => {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setMessage("");
    try {
      await fn();
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };
  return { message, setMessage, busy, run };
}
export function strings(value: FormDataEntryValue | null) {
  return String(value ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}
export function AccountPanel() {
  const auth = useSession();
  const [register, setRegister] = useState(false);
  const [user, setUser] = useState<User>();
  const [lists, setLists] = useState<List[]>([]);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [loadSaved, setLoadSaved] = useState(false);
  const [picks, setPicks] = useState<Picked[]>();
  const [list, setList] = useState<{ name: string; items: Saved[] }>();
  const { message, setMessage, busy, run } = useAction();
  async function sign(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget));
    await run(async () => {
      if (register) {
        await auth.call("/auth/register", json("POST", body));
        setRegister(false);
        setMessage("Registration submitted. Sign in to continue.");
      } else await auth.login(body);
    });
  }
  return (
    <section aria-label="Account" className="py-4">
      {!auth.signedIn ? (
        <details>
          <summary>Sign in or create an account</summary>
          <form onSubmit={sign} className="flex flex-wrap gap-3 mt-3">
            {register && (
              <input
                required
                maxLength={100}
                name="displayName"
                placeholder="Display name"
                aria-label="Display name"
              />
            )}
            <input
              type="email"
              required
              name="email"
              placeholder="Email"
              aria-label="Email"
            />
            <input
              type="password"
              minLength={12}
              maxLength={128}
              required
              name="password"
              placeholder="Password"
              aria-label="Password"
            />
            <button disabled={busy} type="submit">
              {register ? "Register" : "Sign in"}
            </button>
            <button
              disabled={busy}
              type="button"
              onClick={() => setRegister(!register)}
            >
              {register ? "Use sign in" : "Create an account"}
            </button>
            <button
              disabled={busy}
              type="button"
              onClick={() => void run(auth.restore)}
            >
              Resume session
            </button>
          </form>
        </details>
      ) : (
        <>
          <div className="flex flex-wrap gap-3">
            <button
              disabled={busy}
              onClick={() =>
                void run(async () =>
                  setUser(await auth.call<User>("/users/me")),
                )
              }
            >
              Profile and preferences
            </button>
            <button
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  setSaved(await auth.call<Saved[]>("/users/me/favorites"));
                  setLists(await auth.call<List[]>("/users/me/watchlists"));
                  setLoadSaved(true);
                })
              }
            >
              My collections
            </button>
            <button
              disabled={busy}
              onClick={() =>
                void run(async () =>
                  setPicks(
                    (
                      await auth.call<{ items: Picked[] }>(
                        "/recommendations/me",
                        json("POST", { limit: 10 }),
                      )
                    ).items,
                  ),
                )
              }
            >
              My recommendations
            </button>
            <button
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await auth.logout();
                  setUser(undefined);
                  setSaved([]);
                  setLists([]);
                  setLoadSaved(false);
                  setPicks(undefined);
                  setList(undefined);
                })
              }
            >
              Sign out
            </button>
          </div>
          {user && (
            <form
              key={JSON.stringify(user)}
              className="flex flex-wrap gap-3 my-3"
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void run(async () => {
                  await auth.call(
                    "/users/me",
                    json("PUT", {
                      displayName: f.get("displayName"),
                      bio: f.get("bio"),
                      trackViews: f.has("trackViews"),
                    }),
                  );
                  setUser(
                    await auth.call<User>(
                      "/users/me/preferences",
                      json("PUT", {
                        genres: strings(f.get("genres")),
                        languages: strings(f.get("languages")),
                      }),
                    ),
                  );
                  setMessage("Profile saved.");
                });
              }}
            >
              <label>
                Display name{" "}
                <input
                  required
                  name="displayName"
                  defaultValue={user.displayName}
                  maxLength={100}
                />
              </label>
              <label>
                Bio{" "}
                <input
                  name="bio"
                  defaultValue={user.profile.bio}
                  maxLength={400}
                />
              </label>
              <label>
                Genres{" "}
                <input name="genres" defaultValue={user.genres.join(", ")} />
              </label>
              <label>
                Languages{" "}
                <input
                  name="languages"
                  defaultValue={user.languages.join(", ")}
                  placeholder="en, hi"
                />
              </label>
              <label>
                <input
                  name="trackViews"
                  type="checkbox"
                  defaultChecked={user.profile.trackViews}
                />{" "}
                Allow view tracking
              </label>
              <button disabled={busy}>Save profile</button>
            </form>
          )}
          {loadSaved && (
            <div className="my-3">
              <h2>Watchlists</h2>
              {lists.map((l) => (
                <button
                  key={l.id}
                  onClick={() =>
                    void run(async () =>
                      setList(await auth.call("/users/me/watchlists/" + l.id)),
                    )
                  }
                >
                  {l.name}
                </button>
              ))}
              {list && (
                <p>
                  {list.name} ·{" "}
                  {list.items.map((x) => x.movie.title).join(", ") || "Empty"}
                </p>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const name = new FormData(form).get("name");
                  void run(async () => {
                    const l = await auth.call<List>(
                      "/users/me/watchlists",
                      json("POST", { name }),
                    );
                    setLists([...lists, l]);
                    form.reset();
                  });
                }}
              >
                <input
                  name="name"
                  required
                  maxLength={80}
                  placeholder="Watchlist name"
                  aria-label="Watchlist name"
                />{" "}
                <button disabled={busy}>Create watchlist</button>
              </form>
              <h2>Favorites</h2>
              <p>
                {saved.map((s) => s.movie.title).join(", ") ||
                  "No favorites yet."}
              </p>
            </div>
          )}
          {picks && (
            <div aria-label="Personal recommendations">
              {picks.length === 0 ? (
                <p>No matching recommendations.</p>
              ) : (
                <ol>
                  {picks.map((p) => (
                    <li key={p.canonicalId}>
                      {p.rank}. {p.title}
                    </li>
                  ))}
                </ol>
              )}
            </div>
          )}
        </>
      )}
      {busy && <p role="status">Working…</p>}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
export function MovieActions({
  id,
  onChange,
}: {
  id: number;
  onChange?: () => void;
}) {
  const auth = useSession();
  if (!auth.signedIn) return null;
  return <EditMovie id={id} onChange={onChange} />;
}
function EditMovie({ id, onChange }: { id: number; onChange?: () => void }) {
  const auth = useSession(),
    { busy, message, setMessage, run } = useAction();
  const [lists, setLists] = useState<List[]>([]);
  const [reviews, setReviews] =
    useState<{ content: string; user: { displayName: string } }[]>();
  function save(path: string, init: RequestInit, note: string) {
    void run(async () => {
      await auth.call(path, init);
      setMessage(note);
      onChange?.();
    });
  }
  return (
    <details className="mb-4">
      <summary>Rate, review or save this movie</summary>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save(
            "/movies/" + id + "/rating",
            json("PUT", {
              value: Number(new FormData(e.currentTarget).get("rating")),
            }),
            "Rating saved.",
          );
        }}
      >
        <label>
          Rating{" "}
          <input
            name="rating"
            type="number"
            required
            min=".5"
            max="5"
            step=".5"
          />
        </label>{" "}
        <button disabled={busy}>Save rating</button>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            save(
              "/movies/" + id + "/rating",
              { method: "DELETE" },
              "Rating removed.",
            )
          }
        >
          Remove rating
        </button>
      </form>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save(
            "/movies/" + id + "/review",
            json("PUT", {
              content: new FormData(e.currentTarget).get("review"),
            }),
            "Review saved.",
          );
        }}
      >
        <label>
          Review <textarea name="review" required maxLength={2000} />
        </label>{" "}
        <button disabled={busy}>Save review</button>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            save(
              "/movies/" + id + "/review",
              { method: "DELETE" },
              "Review removed.",
            )
          }
        >
          Remove review
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void run(async () =>
              setReviews(await auth.call("/movies/" + id + "/reviews")),
            )
          }
        >
          Read reviews
        </button>
      </form>
      {reviews && (
        <p>
          {reviews.length
            ? reviews
                .map((r) => r.user.displayName + " — " + r.content)
                .join(" · ")
            : "No reviews yet."}
        </p>
      )}
      <button
        disabled={busy}
        onClick={() =>
          save(
            "/users/me/favorites/" + id,
            { method: "PUT" },
            "Favorite saved.",
          )
        }
      >
        Add favorite
      </button>
      <button
        disabled={busy}
        onClick={() =>
          save(
            "/users/me/favorites/" + id,
            { method: "DELETE" },
            "Favorite removed.",
          )
        }
      >
        Remove favorite
      </button>
      <button
        disabled={busy}
        onClick={() =>
          void run(async () =>
            setLists(await auth.call("/users/me/watchlists")),
          )
        }
      >
        Choose watchlist
      </button>
      {lists.map((l) => (
        <span key={l.id}>
          <button
            disabled={busy}
            onClick={() =>
              save(
                "/users/me/watchlists/" + l.id + "/items/" + id,
                { method: "PUT" },
                "Added to watchlist.",
              )
            }
          >
            Add to {l.name}
          </button>
          <button
            disabled={busy}
            onClick={() =>
              save(
                "/users/me/watchlists/" + l.id + "/items/" + id,
                { method: "DELETE" },
                "Removed from watchlist.",
              )
            }
          >
            Remove from {l.name}
          </button>
        </span>
      ))}
      {message && <p role="status">{message}</p>}
    </details>
  );
}
