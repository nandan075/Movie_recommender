import {
  CanActivate,
  ExecutionContext,
  Global,
  HttpException,
  Injectable,
  Module,
  OnModuleDestroy,
  ServiceUnavailableException,
} from "@nestjs/common";
import { APP_GUARD } from "@nestjs/core";
import { ConfigService } from "@nestjs/config";
import { createHash } from "node:crypto";
import type { Request, Response } from "express";
import Redis from "ioredis";

export const digest = (data: unknown) =>
  createHash("sha256").update(JSON.stringify(data)).digest("hex");
@Injectable()
export class Cache implements OnModuleDestroy {
  readonly redis: Redis;
  readonly stats = { hits: 0, misses: 0, errors: 0, joined: 0, limited: 0 };
  private pending = new Map<string, Promise<unknown>>();
  constructor(env: ConfigService) {
    this.redis = new Redis(env.getOrThrow<string>("REDIS_URL"), {
      maxRetriesPerRequest: 1,
      connectTimeout: 800,
      commandTimeout: 500,
      enableOfflineQueue: false,
      retryStrategy: (n) => Math.min(n * 200, 3000),
    });
    this.redis.on("error", () => {
      this.stats.errors++;
    });
  }
  async onModuleInit() {
    if (this.redis.status === "ready") return;
    await new Promise<void>((resolve) => {
      const done = () => {
        clearTimeout(timer);
        this.redis.off("ready", done);
        resolve();
      };
      const timer = setTimeout(done, 1200);
      this.redis.once("ready", done);
    });
  }
  onModuleDestroy() {
    this.redis.disconnect();
  }
  async remember<T>(
    group: string,
    params: unknown,
    ttl: number,
    res: Response,
    load: () => Promise<T>,
    valid: (v: T) => boolean = () => true,
  ): Promise<T> {
    const key = "cm:v2:" + group + ":" + digest(params);
    try {
      const value = await this.redis.get(key);
      if (value !== null) {
        const item = JSON.parse(value);
        if (valid(item)) {
          this.stats.hits++;
          res.setHeader("X-Cache", "HIT");
          return item;
        }
      }
    } catch {
      this.stats.errors++;
    }
    const other = this.pending.get(key);
    if (other) {
      this.stats.joined++;
      res.setHeader("X-Cache", "JOIN");
      return other as Promise<T>;
    }
    this.stats.misses++;
    res.setHeader("X-Cache", "MISS");
    const pending = load()
      .then(async (result) => {
        if (valid(result)) {
          try {
            await this.redis.set(key, JSON.stringify(result), "EX", ttl);
          } catch {
            this.stats.errors++;
          }
        }
        return result;
      })
      .finally(() => this.pending.delete(key));
    this.pending.set(key, pending);
    return pending;
  }
}

// Increment and install expiry atomically, even if a client disconnects.
const increment =
  "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],60) end; return n";
@Injectable()
export class RateLimit implements CanActivate {
  private fallback = new Map<string, { until: number; count: number }>();
  constructor(
    private cache: Cache,
    private env: ConfigService,
  ) {}
  async canActivate(ctx: ExecutionContext) {
    const req = ctx.switchToHttp().getRequest<Request>();
    const path = String(req.route.path).toLowerCase();
    if (path.includes("/health/")) return true;
    const sensitive =
      path.includes("/auth/") && !path.endsWith("/reset-availability");
    const group = sensitive
      ? "auth"
      : path.includes("/recommendations")
        ? "ml"
        : "api";
    const max = sensitive
      ? this.env.getOrThrow<number>("AUTH_LIMIT")
      : group === "ml"
        ? 180
        : 600;
    const key =
      "cm:limit:" +
      group +
      ":" +
      digest(req.ip ?? req.socket.remoteAddress ?? "unknown");
    let count: number;
    try {
      count = Number(await this.cache.redis.eval(increment, 1, key));
    } catch {
      if (sensitive)
        throw new ServiceUnavailableException(
          "Authentication temporarily unavailable",
        );
      // Maintain a bounded local limit during cache outages.
      const now = Date.now();
      let current = this.fallback.get(key);
      if (!current || current.until <= now) {
        if (this.fallback.size >= 4096)
          for (const [k, v] of this.fallback)
            if (v.until <= now) this.fallback.delete(k);
        if (this.fallback.size >= 4096)
          throw new ServiceUnavailableException("Temporarily busy");
        current = { count: 0, until: now + 60000 };
        this.fallback.set(key, current);
      }
      count = ++current.count;
    }
    if (count > max) {
      this.cache.stats.limited++;
      throw new HttpException("Slow down", 429);
    }
    return true;
  }
}
@Global()
@Module({
  providers: [Cache, { provide: APP_GUARD, useClass: RateLimit }],
  exports: [Cache],
})
export class CacheModule {}
