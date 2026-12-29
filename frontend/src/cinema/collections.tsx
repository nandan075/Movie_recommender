import { useCallback, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { json, useAction, useSession } from "../account";
import { apiGet } from "../api";
import { CollectionLinks, Notice, Pending, useLoad } from "./ui";
type MovieRef = { canonicalId: number; title: string; year?: number };
export type Saved = { movie: MovieRef; value?: string; content?: string };
type Watchlist = {
  id: string;
  name: string;
  isPublic: boolean;
  items?: Saved[];
};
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
export function PageBar({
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
