import { test, expect, vi, afterEach } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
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
