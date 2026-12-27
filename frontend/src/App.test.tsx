import { test, expect, vi, afterEach } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { App } from "./App";
import { apiBase } from "./api";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
test("base URL must be HTTP", () => {
  expect(apiBase("http://localhost:3000/api/v1/")).toBe(
    "http://localhost:3000/api/v1",
  );
  expect(() => apiBase("file:///example")).toThrow();
});
test("loading then connected and rendering the API response", async () => {
  const call = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ status: "ready" }))
    .mockResolvedValueOnce(
      Response.json({
        items: [{ canonicalId: 0, title: "Example", year: 2001 }],
      }),
    );
  vi.stubGlobal("fetch", call);
  render(<App />);
  expect(screen.getByText("Loading movies…")).toBeTruthy();
  expect(await screen.findByText("Example")).toBeTruthy();
  expect(screen.getByText("API connected")).toBeTruthy();
  expect(call.mock.calls[1]?.[0]).toContain("/movies?limit=6");
});
test("shows errors without substituting data", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error()));
  render(<App />);
  expect(await screen.findByRole("alert")).toBeTruthy();
});

test("details, similar results and an ephemeral favorite use the application API", async () => {
  const movie = { canonicalId: 0, title: "Zero", overview: "An overview" };
  const call = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ status: "ready" }))
    .mockResolvedValueOnce(Response.json({ items: [movie] }))
    .mockResolvedValueOnce(Response.json(movie))
    .mockResolvedValueOnce(
      Response.json({
        items: [{ canonicalId: 4, rank: 1, title: "Recommended" }],
      }),
    )
    .mockResolvedValueOnce(Response.json({ items: [] }));
  vi.stubGlobal("fetch", call);
  render(<App />);
  fireEvent.click(await screen.findByText("Zero"));
  expect(await screen.findByText("An overview")).toBeTruthy();
  expect(await screen.findByText("Recommended")).toBeTruthy();
  fireEvent.click(screen.getByText("Use as a 5-star favorite"));
  expect(await screen.findByText("No matching recommendations.")).toBeTruthy();
  expect(call.mock.calls[3]?.[0]).toContain("/api/v1/recommendations/similar");
  expect(call.mock.calls[4]?.[0]).toContain("/api/v1/recommendations/personal");
});
test("inference failure leaves movie details available", async () => {
  const movie = { canonicalId: 0, title: "Zero", overview: "An overview" };
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(Response.json({ status: "ready" }))
      .mockResolvedValueOnce(Response.json({ items: [movie] }))
      .mockResolvedValueOnce(Response.json(movie))
      .mockResolvedValueOnce(new Response("", { status: 503 })),
  );
  render(<App />);
  fireEvent.click(await screen.findByText("Zero"));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.getByText("An overview")).toBeTruthy();
});
