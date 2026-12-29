import { INestApplication } from "@nestjs/common";
import { Test } from "@nestjs/testing";
import request from "supertest";
import { configure } from "../src/common/http";
import { InferenceClient } from "../src/recommendations/recommendations.module";
import { ConfigService } from "@nestjs/config";
import { validate } from "../src/config/environment";

let app: INestApplication;
beforeAll(async () => {
  const url = process.env.TEST_DATABASE_URL;
  if (!url || !new URL(url).pathname.endsWith("_test"))
    throw Error("Use an isolated test database");
  process.env.DATABASE_URL = url;
  delete process.env.DEV_MAIL_DIR;
  const { AppModule } = await import("../src/app.module");
  const mod = await Test.createTestingModule({
    imports: [AppModule],
  }).compile();
  app = mod.createNestApplication();
  configure(app);
  await app.init();
});
afterEach(() => {
  jest.restoreAllMocks();
});
afterAll(async () => await app?.close());

test("catalogue adds genres, optional metadata and bounded imported rating filters", async () => {
  const api = request(app.getHttpServer());
  const tags = await api.get("/api/v1/movies/genres").expect(200);
  expect(tags.body.every((tag: unknown) => typeof tag === "string")).toBe(true);
  const detail = (await api.get("/api/v1/movies/0").expect(200)).body;
  expect(detail).toMatchObject({ canonicalId: 0, genres: expect.any(Array) });
  expect(detail).not.toHaveProperty("id");
  const page = (await api.get("/api/v1/movies?ratingMin=9&limit=2").expect(200))
    .body;
  expect(page.items.length).toBeLessThanOrEqual(2);
  await api.get("/api/v1/movies?ratingMin=11").expect(400);
});
test("reset availability is safe and private reviews require auth", async () => {
  const api = request(app.getHttpServer());
  await api
    .get("/api/v1/auth/reset-availability")
    .expect(200, { enabled: false });
  await api.get("/api/v1/users/me/reviews").expect(401);
});
test("production refuses insecure origin, cookie, development mail and example secret", () => {
  const valid = {
    NODE_ENV: "production",
    ALLOWED_ORIGINS: "https://cinematch.example.invalid",
    DATABASE_URL: process.env.TEST_DATABASE_URL,
    REDIS_URL: process.env.REDIS_URL,
    JWT_SECRET: process.env.JWT_SECRET,
  };
  expect(() => validate(valid)).not.toThrow();
  for (const setting of [
    { ALLOWED_ORIGINS: "http://localhost" },
    { COOKIE_SECURE: "false" },
    { DEV_MAIL_DIR: "test" },
    { JWT_SECRET: "fixture-ci-documentation-only-key-not-for-deployment" },
  ]) {
    expect(() => validate({ ...valid, ...setting })).toThrow();
  }
});
function isolatedClient() {
  return new InferenceClient(
    new ConfigService({
      ML_SERVICE_URL: "http://localhost:8000",
      ML_TIMEOUT_MS: 3000,
      ML_INFLIGHT_MAX: 1,
    }),
  );
}
test("inference concurrency is capped and the slot is recovered after failure", async () => {
  let release!: (r: Response) => void;
  const client = isolatedClient();
  const fetcher = jest.spyOn(global, "fetch").mockImplementationOnce(
    () =>
      new Promise((r) => {
        release = r;
      }),
  );
  const first = client.predict("similar", {}, "test-one");
  await expect(client.predict("similar", {}, "test-two")).rejects.toMatchObject(
    { status: 503 },
  );
  release(new Response("", { status: 503 }));
  await expect(first).rejects.toMatchObject({ status: 503 });
  fetcher.mockResolvedValueOnce(new Response("", { status: 504 }));
  await expect(
    client.predict("similar", {}, "test-three"),
  ).rejects.toMatchObject({ status: 504 });
  expect(fetcher).toHaveBeenCalledTimes(2);
});
test("oversized inference response is rejected", async () => {
  jest
    .spyOn(global, "fetch")
    .mockResolvedValueOnce(new Response("x".repeat(256 * 1024 + 1)));
  await expect(
    isolatedClient().predict("personal", {}, "test-size"),
  ).rejects.toMatchObject({ status: 502 });
});
