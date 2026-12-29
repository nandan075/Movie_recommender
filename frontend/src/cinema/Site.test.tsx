import { afterEach, expect, test, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Site } from "./Site";
import { posterUrl } from "./ui";
import { apiBase } from "../api";

const movie = {
  canonicalId: 15,
  title: "Example Film",
  year: 2006,
  overview: "Film description.",
  language: "en",
  isIndian: false,
  genres: ["drama"],
  ratingMean: 7.4,
  runtimeMinutes: 102,
};
function show(at: string) {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Site />
    </MemoryRouter>,
  );
}
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
});
function mockServer() {
  const calls = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input),
      p = url.pathname.replace("/api/v1", "");
    if (p === "/movies")
      return Response.json({ items: [movie], hasMore: false });
    if (p === "/movies/genres") return Response.json(["drama"]);
    if (p === "/movies/15") return Response.json(movie);
    if (p === "/movies/15/ratings")
      return Response.json({ count: 2, average: 4 });
    if (p === "/movies/15/reviews") return Response.json([]);
    if (p === "/recommendations/similar")
      return Response.json({ items: [], version: "fixture" });
    if (p === "/auth/reset-availability")
      return Response.json({ enabled: false });
    if (p === "/auth/register")
      return Response.json({ accepted: true }, { status: 202 });
    if (p === "/auth/login" || p === "/auth/refresh")
      return Response.json({ accessToken: "test-access" });
    if (p === "/auth/logout") return new Response(null, { status: 204 });
    if (p === "/users/me/favorites") return Response.json([{ movie }]);
    if (p === "/recommendations/me" && init?.method === "POST")
      return Response.json({
        items: [{ ...movie, rank: 1, strategy: "popular" }],
        version: "fixture",
      });
    return Response.json({ message: "Unavailable" }, { status: 503 });
  });
  vi.stubGlobal("fetch", calls);
  return calls;
}
test("homepage uses the catalogue and navigation reaches discovery", async () => {
  mockServer();
  show("/");
  expect(
    await screen.findByRole("heading", { name: "Example Film" }),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Discover" }));
  expect(
    await screen.findByRole("heading", { name: "Discover movies" }),
  ).toBeTruthy();
});
test("search submits validated filters and renders actual movie rows", async () => {
  const call = mockServer();
  show("/discover");
  await screen.findByRole("link", { name: /Example Film/ });
  fireEvent.change(screen.getByLabelText("Movie title"), {
    target: { value: "Example" },
  });
  fireEvent.change(screen.getByLabelText("Year"), {
    target: { value: "2006" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() =>
    expect(
      call.mock.calls.some(
        ([url]) => url.includes("q=Example") && url.includes("year=2006"),
      ),
    ).toBe(true),
  );
});
test("details expose real metadata and distinct rating scales", async () => {
  mockServer();
  show("/movies/15");
  expect(
    await screen.findByRole("heading", { name: "Example Film" }),
  ).toBeTruthy();
  expect(await screen.findByText("Catalogue rating 7.4 / 10")).toBeTruthy();
  expect(
    await screen.findByText("CineMatch community 4.0 / 5 (2)"),
  ).toBeTruthy();
  expect(await screen.findByText("No reviews on this page.")).toBeTruthy();
});
test("guest protected route redirects and registration uses API", async () => {
  const call = mockServer();
  show("/watchlists");
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Register" }));
  fireEvent.change(screen.getByLabelText("Display name"), {
    target: { value: "Reader" },
  });
  fireEvent.change(screen.getByLabelText("Email"), {
    target: { value: "reader@example.invalid" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "fixture-password" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  expect(await screen.findByText(/Registration submitted/)).toBeTruthy();
  expect(call.mock.calls.some(([url]) => url.endsWith("/auth/register"))).toBe(
    true,
  );
});
test("session restore attaches a bearer token to favorites and logout clears the marker", async () => {
  sessionStorage.setItem("cinematch-session", "1");
  const call = mockServer();
  show("/favorites");
  expect(
    await screen.findByRole("link", { name: "Example Film" }),
  ).toBeTruthy();
  const favorites = call.mock.calls.find(([url]) =>
    url.endsWith("/users/me/favorites?page=1"),
  );
  expect(favorites?.[1]?.headers).toMatchObject({
    Authorization: "Bearer test-access",
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByRole("navigation");
  await waitFor(() =>
    expect(sessionStorage.getItem("cinematch-session")).toBeNull(),
  );
});
test("member recommendations label popularity fallback", async () => {
  sessionStorage.setItem("cinematch-session", "1");
  mockServer();
  show("/recommendations");
  expect(await screen.findByText(/Popularity fallback/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await waitFor(() =>
    expect(sessionStorage.getItem("cinematch-session")).toBeNull(),
  );
});
test("disabled password reset gives clear instructions without a reset form", async () => {
  mockServer();
  show("/reset");
  expect(
    await screen.findByText(
      "Password reset is unavailable on this deployment.",
    ),
  ).toBeTruthy();
  expect(screen.queryByText("Request reset")).toBeNull();
});
test("catalogue URLs stay on the poster CDN and same-origin gateway is supported", () => {
  expect(posterUrl("/valid_key.jpg")).toBe(
    "https://image.tmdb.org/t/p/w342/valid_key.jpg",
  );
  expect(posterUrl("https://invalid.example/image.jpg")).toBeUndefined();
  expect(posterUrl("/../secret")).toBeUndefined();
  expect(apiBase("/api/v1")).toBe(window.location.origin + "/api/v1");
});
test("unmapped addresses show a way back home", () => {
  mockServer();
  show("/unknown");
  expect(
    screen.getByRole("heading", { name: "Page unavailable" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "Go to CineMatch" }).getAttribute("href"),
  ).toBe("/");
});
