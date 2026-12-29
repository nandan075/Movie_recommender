import { Cache } from "../src/cache/cache.module";
import { Maintenance } from "../src/jobs/jobs.module";
import { Queue } from "bullmq";
import { Test } from "@nestjs/testing";
import { INestApplication } from "@nestjs/common";
import { JwtService } from "@nestjs/jwt";
import { randomUUID } from "node:crypto";
import request from "supertest";
import { Database } from "../src/database/database.module";
import { configure } from "../src/common/http";
import { DevelopmentMail } from "../src/auth/auth.service";

let app: INestApplication, db: Database;
const send = jest.fn();
const origin = "http://localhost:5173";
const api = () => request(app.getHttpServer());
const post = (path: string) => api().post("/api/v1/" + path);
const get = (path: string) => api().get("/api/v1/" + path);
const auth = (token: string) => ({ Authorization: "Bearer " + token });
const creds = () => ({
  email: randomUUID() + "@example.invalid",
  password: randomUUID(),
  displayName: "Tester",
});
const login = async (user: ReturnType<typeof creds>) => {
  const res = await post("auth/login")
    .send({ email: user.email, password: user.password })
    .expect(200);
  return {
    jwt: res.body.accessToken as string,
    cookie: String(res.headers["set-cookie"]![0]).split(";")[0]!,
  };
};
const register = async () => {
  const user = creds();
  await post("auth/register").send(user).expect(202);
  return { ...user, ...(await login(user)) };
};
const refresh = (cookie: string) =>
  post("auth/refresh").set({
    "X-CineMatch": "1",
    Origin: origin,
    Cookie: cookie,
  });
beforeAll(async () => {
  const url = process.env.TEST_DATABASE_URL!;
  if (!new URL(url).pathname.endsWith("_test"))
    throw Error("Use isolated fixtures");
  process.env.DATABASE_URL = url;
  process.env.NODE_ENV = "test";
  process.env.AUTH_LIMIT = "200";
  process.env.DEV_MAIL_DIR = "unused";
  const { AppModule } = await import("../src/app.module");
  const mod = await Test.createTestingModule({ imports: [AppModule] })
    .overrideProvider(DevelopmentMail)
    .useValue({ send })
    .compile();
  app = mod.createNestApplication();
  configure(app);
  await app.init();
  db = app.get(Database);
});
afterAll(async () => {
  await app?.close();
});
afterEach(() => {
  jest.restoreAllMocks();
});
test("registration cannot elevate, enumerate or expose secrets", async () => {
  const user = creds();
  await post("auth/register")
    .send({ ...user, role: "ADMIN" })
    .expect(400);
  for (let i = 0; i < 2; i++)
    await post("auth/register").send(user).expect(202, { accepted: true });
  await post("auth/login")
    .send({ email: user.email, password: randomUUID() })
    .expect(401);
  const { jwt } = await login(user);
  const me = await get("auth/me").set(auth(jwt)).expect(200);
  expect(me.body.role).toBe("USER");
  expect(me.body.passwordHash).toBeUndefined();
  const stored = await db.user.findUniqueOrThrow({
    where: { email: user.email },
  });
  expect(stored.passwordHash).toMatch(/^\$argon2id/);
});
test("rejects expired tokens and unauthenticated requests", async () => {
  const { jwt } = await register();
  const signer = app.get(JwtService);
  const { sid, sub } = signer.decode(jwt);
  const old = signer.sign(
    { sid, sub },
    { expiresIn: -10, issuer: "cinematch", audience: "cinematch-api" },
  );
  await get("auth/me").set(auth(old)).expect(401);
  await get("auth/me").expect(401);
});
test("refresh needs origin and header, rotates, detects reuse and revokes family", async () => {
  const { cookie } = await register();
  await post("auth/refresh")
    .set("Cookie", cookie)
    .set("Origin", origin)
    .expect(403);
  await refresh(cookie).set("Origin", "https://other.invalid").expect(403);
  const r = await refresh(cookie).expect(200);
  expect(r.headers["set-cookie"]![0]).toMatch(
    /HttpOnly.*Secure.*SameSite=Strict/,
  );
  await refresh(cookie).expect(401);
  await get("auth/me").set(auth(r.body.accessToken)).expect(401);
});
test("concurrent refresh allows a single winner", async () => {
  const { cookie } = await register();
  const results = await Promise.all([refresh(cookie), refresh(cookie)]);
  expect(results.map((r) => r.status).sort()).toEqual([200, 401]);
  await refresh(cookie).expect(401);
});
test("logout revokes only one device until logout-all", async () => {
  const user = await register(),
    next = await login(user);
  await post("auth/logout").set(auth(user.jwt)).expect(204);
  await refresh(user.cookie).expect(401);
  await post("auth/logout-all").set(auth(next.jwt)).expect(204);
  await get("auth/me").set(auth(next.jwt)).expect(401);
});
test("reset is single use and password changes invalidate sessions", async () => {
  const a = await register();
  await post("auth/forgot-password").send({ email: a.email }).expect(202);
  const token = send.mock.calls.at(-1)![1];
  const b = { token, newPassword: randomUUID() };
  await post("auth/reset-password").send(b).expect(204);
  await post("auth/reset-password").send(b).expect(401);
  await refresh(a.cookie).expect(401);
  const next = await login({ ...a, password: b.newPassword });
  await post("auth/password")
    .set(auth(next.jwt))
    .send({ currentPassword: b.newPassword, newPassword: randomUUID() })
    .expect(204);
  await get("auth/me").set(auth(next.jwt)).expect(401);
});
test("private profile, preferences, session listing and deactivation", async () => {
  const a = await register(),
    h = auth(a.jwt);
  const genre = await db.genre.findFirstOrThrow();
  await api()
    .put("/api/v1/users/me")
    .set(h)
    .send({ displayName: "Reader", bio: "Movies", trackViews: true })
    .expect(200);
  const result = await api()
    .put("/api/v1/users/me/preferences")
    .set(h)
    .send({ genres: [genre.name], languages: ["en"] })
    .expect(200);
  expect(result.body).toMatchObject({
    displayName: "Reader",
    genres: [genre.name],
    languages: ["en"],
  });
  const rows = await get("users/me/sessions").set(h).expect(200);
  expect(rows.body[0].current).toBe(true);
  expect(rows.body[0].tokenHash).toBeUndefined();
  await api().delete("/api/v1/users/me").set(h).expect(204);
  await refresh(a.cookie).expect(401);
  await get("users/me").set(h).expect(401);
});
test("catalogue combines bounded filters with stable sorts and literal suggestions", async () => {
  const movie = await db.movie.findFirstOrThrow({
    where: {
      genres: { some: {} },
      year: { not: null },
      language: { not: null },
    },
    include: { genres: { include: { genre: true } } },
  });
  const r = await get("movies")
    .query({
      year: movie.year,
      language: movie.language,
      genre: movie.genres[0]!.genre.name,
      sort: "popular",
    })
    .expect(200);
  expect(r.body.items.length).toBeGreaterThan(0);
  expect(r.body.items[0].year).toBe(movie.year);
  await get("movies?sort=newest&after=0").expect(400);
  await get("movies?year=10000").expect(400);
  await get("movies/suggestions?q=ab").expect(400);
  await get("movies/suggestions?q=Movie").expect(200);
});
const put = (path: string) => api().put("/api/v1/" + path);
const del = (path: string) => api().delete("/api/v1/" + path);
test("ratings are atomic, use half stars and remain separate from the catalogue", async () => {
  const a = await register(),
    h = auth(a.jwt);
  const rate = (value: number) => put("movies/1/rating").set(h).send({ value });
  await rate(4.2).expect(400);
  await Promise.all([rate(4).expect(204), rate(4).expect(204)]);
  const u = await db.user.findUniqueOrThrow({ where: { email: a.email } });
  expect(u.historyVersion).toBe(1);
  await rate(4.5).expect(204);
  const result = await get("users/me/ratings").set(h).expect(200);
  expect(result.body).toHaveLength(1);
  expect(+result.body[0].value).toBe(4.5);
  expect((await get("movies/1/ratings")).body.count).toBeGreaterThan(0);
  await del("movies/1/rating").set(h).expect(204);
  await put("movies/2147483647/rating").set(h).send({ value: 1 }).expect(404);
});
test("reviews can only be edited and deleted by their authors", async () => {
  const a = await register(),
    b = await register(),
    path = "movies/2/review";
  const content = randomUUID();
  await put(path).set(auth(a.jwt)).send({ content: "first" }).expect(204);
  await put(path).set(auth(a.jwt)).send({ content }).expect(204);
  await del(path).set(auth(b.jwt)).expect(204);
  expect((await get(path + "s")).body[0].content).toBe(content);
  await del(path).set(auth(a.jwt)).expect(204);
  expect(JSON.stringify((await get(path + "s")).body)).not.toContain(content);
});
test("multiple lists enforce privacy and ownership with idempotent membership", async () => {
  const a = auth((await register()).jwt),
    b = auth((await register()).jwt),
    p = "users/me/watchlists";
  const first = (await post(p).set(a).send({ name: "Private" }).expect(201))
    .body;
  await post(p).set(a).send({ name: "Private" }).expect(409);
  await post(p).set(a).send({ name: "Other" }).expect(201);
  const list = p + "/" + first.id,
    path = list + "/items/0";
  await get("watchlists/" + first.id).expect(404);
  await get(list).set(b).expect(404);
  await put(path).set(b).expect(404);
  await del(list).set(b).expect(404);
  await put(path).set(a).expect(204);
  await put(path).set(a).expect(204);
  expect((await get(list).set(a)).body.items).toHaveLength(1);
  await put(list).set(a).send({ name: "New", isPublic: true }).expect(200);
  await get("watchlists/" + first.id).expect(200);
  await del(path).set(a).expect(204);
  await del(list).set(a).expect(204);
});
test("favorite duplicates produce one event, one membership and one history change", async () => {
  const a = await register(),
    h = auth(a.jwt),
    p = "users/me/favorites";
  await Promise.all([
    put(p + "/1")
      .set(h)
      .expect(204),
    put(p + "/1")
      .set(h)
      .expect(204),
  ]);
  expect((await get(p).set(h)).body).toHaveLength(1);
  expect(
    await db.interaction.count({
      where: { user: { email: a.email }, type: "FAVORITED" },
    }),
  ).toBe(1);
  await del(p + "/1")
    .set(h)
    .expect(204);
});
test("views and clicks require opt-in and a unique idempotency key", async () => {
  const a = await register(),
    h = auth(a.jwt),
    payload = { eventKey: randomUUID(), type: "VIEW", canonicalId: 0 };
  const track = () => post("interactions").set(h).send(payload);
  await track().expect(200, { recorded: false });
  await put("users/me")
    .set(h)
    .send({ displayName: "Me", bio: "", trackViews: true })
    .expect(200);
  await track().expect(200, { recorded: true });
  await track().expect(200, { recorded: true });
  expect(
    await db.interaction.count({ where: { eventKey: payload.eventKey } }),
  ).toBe(1);
  await post("interactions")
    .set(h)
    .send({ ...payload, type: "CLICK" })
    .expect(409);
  await post("interactions")
    .set(h)
    .send({ ...payload, type: "RATING_SET" })
    .expect(400);
});
test("registered ranking uses explicit ordered history or onboarding without a synthetic user ID", async () => {
  const h = auth((await register()).jwt);
  const s = await db.catalogSnapshot.findUniqueOrThrow({ where: { id: 1 } });
  const f = jest.spyOn(global, "fetch").mockImplementation(async () =>
    Response.json({
      items: [],
      version: "cinematch-08-ecc3331475380f9d",
      catalogue_sha256: s.catalogueSha256,
      preprocessing_sha256: s.preprocessingSha256,
    }),
  );
  const predict = async () => {
    await post("recommendations/me").set(h).send({ limit: 3 }).expect(200);
    return JSON.parse(String(f.mock.calls.at(-1)![1]?.body));
  };
  await post("recommendations/me").send({}).expect(401);
  await put("users/me/preferences")
    .set(h)
    .send({ languages: ["en"], genres: [] })
    .expect(200);
  await put("users/me/favorites/0").set(h).expect(204);
  expect(await predict()).toEqual({
    limit: 3,
    history: [],
    favorites: [0],
    languages: ["en"],
    genres: [],
  });
  for (let i = 0; i < 8; i++) {
    await put("movies/" + i + "/rating")
      .set(h)
      .send({ value: 4.5 })
      .expect(204);
    if (i === 0) expect((await predict()).history).toHaveLength(1);
  }
  const req = await predict();
  expect(Object.keys(req).sort()).toEqual(["history", "limit"]);
  expect(req.history).toHaveLength(8);
  expect(req.history[0]).toMatchObject({ movie_id: 0, rating: 4.5 });
});
test("same key coalesces callers, hits, expires and reloads", async () => {
  const cache = app.get(Cache),
    key = randomUUID(),
    load = jest.fn(async () => {
      await new Promise((r) => setTimeout(r, 35));
      return { ok: true };
    });
  const read = () =>
    cache.remember(
      "probe",
      key,
      1,
      { setHeader: jest.fn() } as unknown as import("express").Response,
      load,
    );
  await Promise.all([read(), read(), read()]);
  await read();
  expect(load).toHaveBeenCalledTimes(1);
  await new Promise((r) => setTimeout(r, 1100));
  await read();
  expect(load).toHaveBeenCalledTimes(2);
});
test("cache is scoped to the user and invalidated by transactional mutations", async () => {
  const h = auth((await register()).jwt),
    b = auth((await register()).jwt);
  const s = await db.catalogSnapshot.findUniqueOrThrow({ where: { id: 1 } });
  const f = jest.spyOn(global, "fetch").mockImplementation(async () =>
    Response.json({
      items: [],
      version: "cinematch-08-ecc3331475380f9d",
      catalogue_sha256: s.catalogueSha256,
      preprocessing_sha256: s.preprocessingSha256,
    }),
  );
  const read = (user = h) =>
    post("recommendations/me").set(user).send({ limit: 5 }).expect(200);
  await read().expect("x-cache", "MISS");
  await read().expect("x-cache", "HIT");
  await read(b).expect("x-cache", "MISS");
  await put("movies/1/rating").set(h).send({ value: 2 }).expect(204);
  await read().expect("x-cache", "MISS");
  await put("users/me/favorites/1").set(h).expect(204);
  await read().expect("x-cache", "MISS");
  await put("users/me/preferences")
    .set(h)
    .send({ languages: ["hi"], genres: [] })
    .expect(200);
  await read().expect("x-cache", "MISS");
  expect(f).toHaveBeenCalledTimes(5);
});
test("Redis outage fails closed for auth and allows uncached browsing", async () => {
  const redis = app.get(Cache).redis;
  jest.spyOn(redis, "eval").mockRejectedValue(new Error("offline"));
  jest.spyOn(redis, "get").mockRejectedValue(new Error("offline"));
  await post("auth/login").send({}).expect(503);
  await get("movies/1").expect(200);
});
test("auth request budget is enforced", async () => {
  jest.spyOn(app.get(Cache).redis, "eval").mockResolvedValueOnce(201);
  await post("auth/register").send(creds()).expect(429);
});
test("only admins can inspect or schedule maintenance", async () => {
  const a = await register();
  await get("admin/jobs").expect(401);
  await get("admin/jobs").set(auth(a.jwt)).expect(403);
  await db.user.update({ where: { email: a.email }, data: { role: "ADMIN" } });
  await get("admin/jobs").set(auth(a.jwt)).expect(200);
  await post("admin/jobs/cleanup").set(auth(a.jwt)).expect(201);
});
test("worker deduplicates, backs off and recovers a failed maintenance job", async () => {
  const service = app.get(Maintenance);
  const key = randomUUID();
  const queue = new Queue("cinematch-maintenance", {
    connection: { url: process.env.REDIS_URL! },
  });
  const wait = async (state: string) => {
    for (let i = 0; i < 120; i++) {
      const job = await queue.getJob("cleanup-" + key);
      if (job && (await job.getState()) === state) {
        // The state read can observe a transition after getJob captured its fields.
        const current = await queue.getJob("cleanup-" + key);
        if (current) return current;
      }
      await new Promise((r) => setTimeout(r, 80));
    }
    throw Error("did not enter " + state);
  };
  const original = service.clean.bind(service);
  const spy = jest.spyOn(service, "clean").mockImplementation(async (job) => {
    if (job.id === "cleanup-" + key) throw new Error("fixture failure");
    return original(job);
  });
  try {
    const [a, b] = await Promise.all([
      service.enqueue(key),
      service.enqueue(key),
    ]);
    expect(a.id).toBe(b.id);
    expect((await wait("failed")).attemptsMade).toBe(3);
    expect((await service.inspect()).failed.some((j) => j.id === a.id)).toBe(
      true,
    );
    spy.mockRestore();
    await service.retry(a.id!);
    await wait("completed");
  } finally {
    await queue.close();
  }
}, 25000);
test("security headers, CORS, body limits and redacted errors", async () => {
  const r = await get("movies").set("Origin", origin).expect(200);
  expect(r.headers["x-content-type-options"]).toBe("nosniff");
  expect(r.headers["access-control-allow-credentials"]).toBe("true");
  await post("auth/login")
    .set("Origin", "https://evil.invalid")
    .send({})
    .expect(403);
  const secret = randomUUID();
  const res = await post("auth/register")
    .send({ password: secret.repeat(2000) })
    .expect(413);
  expect(JSON.stringify(res.body)).not.toContain(secret);
});
test("metrics need a live admin session and expose counts only", async () => {
  const a = await register();
  await get("admin/metrics").set(auth(a.jwt)).expect(403);
  await db.user.update({ where: { email: a.email }, data: { role: "ADMIN" } });
  const r = await get("admin/metrics").set(auth(a.jwt)).expect(200);
  expect(r.body.database.queries).toBeGreaterThan(0);
  expect(JSON.stringify(r.body)).not.toContain(a.email);
});
