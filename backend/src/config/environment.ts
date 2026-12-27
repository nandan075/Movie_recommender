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
  LOG_LEVEL: z.enum(["debug", "log", "warn", "error"]).default("log"),
});
export const validate = (env: Record<string, unknown>) => schema.parse(env);
export type Environment = z.infer<typeof schema>;
