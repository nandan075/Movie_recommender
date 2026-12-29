import { Link, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { Accounts, useAction, useSession } from "../account";
import { Discover, Home, MoviePage } from "./catalogue";
import {
  Favorites,
  ListDetail,
  Login,
  MemberOnly,
  MemberRecommendations,
  ProfilePage,
  Reset,
  Watchlists,
} from "./member";
import { Notice, SiteBoundary } from "./ui";
import "./cinema.css";

function Navigation() {
  const auth = useSession(),
    navigate = useNavigate(),
    action = useAction();
  return (
    <header>
      <div className="topbar">
        <Link className="brand" to="/" aria-label="CineMatch home">
          Cine<span>Match</span>
        </Link>
        <nav aria-label="Main navigation">
          <NavLink to="/" end>
            Home
          </NavLink>
          <NavLink to="/discover">Discover</NavLink>
          {auth.signedIn ? (
            <>
              <NavLink to="/recommendations">For you</NavLink>
              <NavLink to="/watchlists">Watchlists</NavLink>
              <NavLink to="/favorites">Favorites</NavLink>
              <NavLink to="/account">Account</NavLink>
              <button
                disabled={action.busy}
                onClick={() =>
                  void action.run(async () => {
                    await auth.logout();
                    navigate("/");
                  })
                }
              >
                Sign out
              </button>
            </>
          ) : (
            <>
              <NavLink to="/login">Sign in</NavLink>
              <NavLink to="/register">Register</NavLink>
            </>
          )}
        </nav>
      </div>
      {action.message && <Notice error>{action.message}</Notice>}
    </header>
  );
}
function Landing() {
  const { signedIn } = useSession();
  return (
    <>
      <Home />
      {signedIn && <MemberRecommendations compact />}
    </>
  );
}
export function Site() {
  return (
    <div className="cinema">
      <a href="#content" className="skip">
        Skip to main content
      </a>
      <SiteBoundary>
        <Accounts autoRestore>
          <Navigation />
          <main className="wrap" id="content">
            <Routes>
              <Route path="/" element={<Landing />} />
              <Route path="/discover" element={<Discover />} />
              <Route path="/movies/:id" element={<MoviePage />} />
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Login register />} />
              <Route path="/reset" element={<Reset />} />
              <Route
                path="/recommendations"
                element={
                  <MemberOnly>
                    <MemberRecommendations />
                  </MemberOnly>
                }
              />
              <Route
                path="/favorites"
                element={
                  <MemberOnly>
                    <Favorites />
                  </MemberOnly>
                }
              />
              <Route
                path="/watchlists"
                element={
                  <MemberOnly>
                    <Watchlists />
                  </MemberOnly>
                }
              />
              <Route
                path="/watchlists/:id"
                element={
                  <MemberOnly>
                    <ListDetail />
                  </MemberOnly>
                }
              />
              <Route path="/shared/:id" element={<ListDetail shared />} />
              <Route
                path="/account"
                element={
                  <MemberOnly>
                    <ProfilePage />
                  </MemberOnly>
                }
              />
              <Route
                path="*"
                element={
                  <>
                    <h1>Page unavailable</h1>
                    <p>That address is no longer available.</p>
                    <Link className="btn" to="/">
                      Go to CineMatch
                    </Link>
                  </>
                }
              />
            </Routes>
          </main>
          <footer>CineMatch · Movie discovery and recommendations</footer>
        </Accounts>
      </SiteBoundary>
    </div>
  );
}
