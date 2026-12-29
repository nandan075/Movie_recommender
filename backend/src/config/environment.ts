import { z } from "zod";
const schema = z.object({
  NODE_ENV: z
    .enum(["development", "test", "production"])
    .default("development"),
  PORT: z.coerce.number().int().min(1).max(65535).default(3000),
  DATABASE_URL: z.url({ protocol: /^postgres(ql)?$/ }),
  ML_SERVICE_URL: z
    .url({ protocol: /^https?$/ })
    .default("http://localhost:8000"),
  ML_TIMEOUT_MS: z.coerce.number().int().min(50).max(30000).default(2500),
  ML_INFLIGHT_MAX: z.coerce.number().int().min(1).max(16).default(3),
  MAX_TOP_K: z.coerce.number().int().min(1).max(50).default(50),
  ALLOWED_ORIGINS: z
    .string()
    .default("http://localhost:5173")
    .transform((v) => v.split(",").map((s) => s.trim()))
    .pipe(
      z.array(
        z.url({ protocol: /^https?$/ }).refine((v) => new URL(v).origin === v),
      ),
    ),
  TRUSTED_PROXY: z.string().default(""),
  JWT_SECRET: z.string().min(48),
  ACCESS_SECONDS: z.coerce.number().int().min(30).max(900).default(600),
  REDIS_URL: z.url({ protocol: /^rediss?$/ }),
  WORKER_ENABLED: z.enum(["true", "false"]).default("true"),
  JOB_CONCURRENCY: z.coerce.number().int().min(1).max(3).default(1),
  COOKIE_SECURE: z.enum(["true", "false"]).default("true"),
  DEV_MAIL_DIR: z.string().min(1).optional(),
  AUTH_LIMIT: z.coerce.number().int().min(1).max(200).default(12),
  LOG_LEVEL: z.enum(["debug", "log", "warn", "error"]).default("log"),
});
export function validate(env: Record<string, unknown>) {
  const config = schema.parse(env);
  if (
    config.NODE_ENV === "production" &&
    (config.COOKIE_SECURE !== "true" ||
      config.DEV_MAIL_DIR ||
      /^(?:example|fixture|replace|change|placeholder)/i.test(
        config.JWT_SECRET,
      ) ||
      config.ALLOWED_ORIGINS.some((origin) => !origin.startsWith("https://")))
  )
    throw new Error(
      "Production requires HTTPS origins, secure cookies and a private JWT secret. Disable development mail.",
    );
  return config;
}
export type Environment = z.infer<typeof schema>;
