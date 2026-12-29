import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { json, useAction, useSession } from "../account";
import { apiGet } from "../api";
import { Notice, Pending, useLoad } from "./ui";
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
