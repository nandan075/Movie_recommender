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
