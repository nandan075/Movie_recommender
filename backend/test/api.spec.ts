import { Test } from "@nestjs/testing";
import { INestApplication } from "@nestjs/common";
import request from "supertest";
import { configure } from "../src/common/http";
import { validate } from "../src/config/environment";
import { Database } from "../src/database/database.module";
const url = process.env.TEST_DATABASE_URL;
if (!url || !new URL(url).pathname.endsWith("_test"))
  throw new Error("Provide a dedicated TEST_DATABASE_URL ending in _test");
process.env.DATABASE_URL = url;
let app: INestApplication, db: Database;
beforeAll(async () => {
  const { AppModule } = await import("../src/app.module");
  const module = await Test.createTestingModule({
    imports: [AppModule],
  }).compile();
  app = module.createNestApplication();
  configure(app);
  await app.init();
  db = app.get(Database);
});
afterAll(async () => {
  await app?.close();
});
const get = (path: string) =>
  request(app.getHttpServer()).get("/api/v1" + path);
test("invalid environment fails before startup", () => {
  expect(() => validate({ DATABASE_URL: "file:bad" })).toThrow();
  expect(() => validate({ DATABASE_URL: url, PORT: "zero" })).toThrow();
  expect(() => validate({ DATABASE_URL: url, ALLOWED_ORIGINS: "*" })).toThrow();
});
test("live echoes the correlation ID", async () => {
  await get("/health/live")
    .set("X-Request-ID", "smoke-1")
    .expect("x-request-id", "smoke-1")
    .expect(200, { status: "live" });
});
test("readiness queries the migrated database", async () => {
  await get("/health/ready").expect(200, { status: "ready" });
  jest.spyOn(db, "available").mockResolvedValueOnce(false);
  const res = await get("/health/ready").expect(503);
  expect(res.body.requestId).toBe(res.headers["x-request-id"]);
});
test("list is bounded and stable across pages", async () => {
  const first = await get("/movies?limit=2").expect(200);
  expect(
    first.body.items.map((x: { canonicalId: number }) => x.canonicalId),
  ).toEqual([0, 1]);
  expect(first.body.hasMore).toBe(true);
  const second = await get("/movies?page=2&limit=2").expect(200);
  expect(second.body.items[0].canonicalId).toBe(2);
});
test("canonical zero resolves and does not expose internal ID", async () => {
  const { body } = await get("/movies/0").expect(200);
  expect(body.canonicalId).toBe(0);
  expect(body.id).toBeUndefined();
});
test.each([
  "/movies/-1",
  "/movies/3.2",
  "/movies/foo",
  "/movies/2147483648",
  "/movies?page=0",
  "/movies?limit=51",
  "/movies?limit=0",
  "/movies?sort=title",
])("rejects %s", async (path) => {
  const { body } = await get(path).expect(400);
  expect(body).toMatchObject({
    statusCode: 400,
    requestId: expect.any(String),
    message: expect.any(String),
  });
});
test("missing movies yield 404", async () => {
  await get("/movies/2147483647").expect(404);
});
test("docs describe canonical IDs", async () => {
  const { body } = await request(app.getHttpServer())
    .get("/docs-json")
    .expect(200);
  expect(body.paths["/api/v1/movies/{id}"]).toBeTruthy();
});

const post = (mode = "similar") =>
  request(app.getHttpServer()).post("/api/v1/recommendations/" + mode);
afterEach(() => {
  jest.restoreAllMocks();
});

test("search by title and cursor support canonical zero", async () => {
  const first = await get("/movies/0").expect(200);
  const match = await get(
    "/movies?q=" + encodeURIComponent(first.body.title.toLowerCase()),
  ).expect(200);
  expect(match.body.items[0].canonicalId).toBe(0);
  const page = await get("/movies?after=0&limit=2").expect(200);
  expect(page.body.items[0].canonicalId).toBe(1);
});
test.each([
  ["similar", {}],
  ["similar", { canonicalId: "1" }],
  ["similar", { canonicalId: 0, limit: 51 }],
  ["personal", {}],
  ["personal", { history: [{}] }],
  ["personal", { history: [], userId: 2 }],
  ["personal", { history: [{ canonicalId: 1, rating: 0, timestamp: 0 }] }],
])("invalid %s payload", async (mode, input) => {
  const call = jest.spyOn(global, "fetch");
  await post(String(mode))
    .send(input as object)
    .expect(400);
  expect(call).not.toHaveBeenCalled();
});
async function responseData() {
  const snapshot = await db.catalogSnapshot.findUniqueOrThrow({
    where: { id: 1 },
  });
  return {
    version: "fixture",
    catalogue_sha256: snapshot.catalogueSha256,
    preprocessing_sha256: snapshot.preprocessingSha256,
    items: [3, 1, 2].map((movie_id, i) => ({
      movie_id,
      rank: i + 1,
      score: -i - 0.5,
      strategy: "test",
      model_version: "fixture",
    })),
  };
}
test("one metadata query restores ranking and forwards request ID", async () => {
  const result = await responseData();
  const fetcher = jest
    .spyOn(global, "fetch")
    .mockResolvedValueOnce(
      Response.json(result, {
        headers: { "server-timing": "inference;dur=12.34" },
      }),
    );
  const query = jest.spyOn(db.movie, "findMany");
  const r = await post()
    .set("X-Request-ID", "rec-0")
    .send({ canonicalId: 0, limit: 3 })
    .expect(200);
  expect(
    r.body.items.map((x: { canonicalId: number }) => x.canonicalId),
  ).toEqual([3, 1, 2]);
  expect(r.body.items[1]).toMatchObject({
    rank: 2,
    score: -1.5,
    title: expect.any(String),
  });
  expect(query).toHaveBeenCalledTimes(1);
  expect(r.headers["server-timing"]).toContain("inference;dur=12.34");
  expect(fetcher.mock.calls[0]?.[1]?.headers).toMatchObject({
    "X-Request-ID": "rec-0",
  });
  expect(fetcher.mock.calls[0]?.[1]?.body).toBe(
    JSON.stringify({ limit: 3, movie_id: 0 }),
  );
});
test("personal history contract and empty results", async () => {
  const fetcher = jest
    .spyOn(global, "fetch")
    .mockResolvedValueOnce(
      Response.json({ ...(await responseData()), items: [] }),
    );
  await post("personal")
    .send({ history: [{ canonicalId: 0, rating: 4, timestamp: 1 }] })
    .expect(200, { items: [], version: "fixture" });
  expect(fetcher.mock.calls[0]?.[1]?.body).toContain('"movie_id":0');
});
test("rejects mismatched catalogue, duplicates and invalid ID", async () => {
  const result = await responseData();
  const fetcher = jest
    .spyOn(global, "fetch")
    .mockResolvedValueOnce(
      Response.json({ ...result, catalogue_sha256: "1".repeat(64) }),
    )
    .mockResolvedValueOnce(
      Response.json({ ...result, items: [result.items[0], result.items[0]] }),
    );
  await post().send({ canonicalId: 0 }).expect(503);
  await post().send({ canonicalId: 0 }).expect(502);
  await post().send({ canonicalId: 999999 }).expect(404);
  expect(fetcher).toHaveBeenCalledTimes(2);
});
test("safe network retry, timeout and unavailable ML", async () => {
  const fetcher = jest
    .spyOn(global, "fetch")
    .mockRejectedValueOnce(new TypeError("network"))
    .mockResolvedValueOnce(Response.json(await responseData()))
    .mockResolvedValueOnce(new Response("", { status: 503 }))
    .mockRejectedValueOnce(new TypeError("network"))
    .mockRejectedValueOnce(new TypeError("network"));
  await post().send({ canonicalId: 0 }).expect(200);
  await post().send({ canonicalId: 0 }).expect(503);
  await post().send({ canonicalId: 0 }).expect(503);
  expect(fetcher).toHaveBeenCalledTimes(5);
  fetcher.mockImplementationOnce(
    async (_url, opts) =>
      new Promise((_resolve, reject) =>
        opts?.signal?.addEventListener("abort", () =>
          reject(new Error("Timeout")),
        ),
      ),
  );
  await post().send({ canonicalId: 0 }).expect(504);
  expect(fetcher).toHaveBeenCalledTimes(6);
}, 10000);
