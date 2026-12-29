import {
  CallHandler,
  Controller,
  ExecutionContext,
  Get,
  Injectable,
  Module,
  NestInterceptor,
} from "@nestjs/common";
import { APP_INTERCEPTOR } from "@nestjs/core";
import { ConfigService } from "@nestjs/config";
import { Protected } from "../auth/access";
import { Cache } from "../cache/cache.module";
import { Database } from "../database/database.module";
import { Maintenance, QueueModule } from "../jobs/jobs.module";
import type { Response } from "express";

@Injectable()
export class Traffic implements NestInterceptor {
  readonly totals = {
    calls: 0,
    serverErrors: 0,
    clientErrors: 0,
    durationMs: 0,
  };
  intercept(ctx: ExecutionContext, next: CallHandler) {
    const started = performance.now();
    const res = ctx.switchToHttp().getResponse<Response>();
    res.setHeader("Cache-Control", "no-store");
    res.once("finish", () => {
      this.totals.calls++;
      this.totals.durationMs += performance.now() - started;
      if (res.statusCode >= 500) this.totals.serverErrors++;
      else if (res.statusCode >= 400) this.totals.clientErrors++;
    });
    return next.handle();
  }
}
@Protected("ADMIN")
@Controller("admin")
class Diagnostics {
  constructor(
    private cache: Cache,
    private db: Database,
    private worker: Maintenance,
    private env: ConfigService,
    private traffic: Traffic,
  ) {}
  @Get("metrics")
  async metrics() {
    let model: unknown = { status: "unavailable" };
    try {
      const r = await fetch(
        new URL("/model/info", this.env.getOrThrow("ML_SERVICE_URL")),
        { signal: AbortSignal.timeout(1000), redirect: "error" },
      );
      if (r.ok) {
        const { version, status, load_ms, startup_ms, rss_mib } =
          await r.json();
        model = { version, status, load_ms, startup_ms, rss_mib };
      }
    } catch {
      /* report unavailable */
    }
    return {
      requests: this.traffic.totals,
      database: { ready: await this.db.available(), ...this.db.metrics },
      redis: { status: this.cache.redis.status, ...this.cache.stats },
      jobs: this.worker.metrics,
      model,
    };
  }
}
@Module({
  imports: [QueueModule],
  controllers: [Diagnostics],
  providers: [Traffic, { provide: APP_INTERCEPTOR, useExisting: Traffic }],
})
export class DiagnosticsModule {}
