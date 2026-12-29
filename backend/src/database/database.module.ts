import { Injectable, Module, OnModuleDestroy } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { PrismaClient, Prisma } from "@prisma/client";
@Injectable()
export class Database
  extends PrismaClient<Prisma.PrismaClientOptions, "query">
  implements OnModuleDestroy
{
  readonly metrics = { queries: 0, durationMs: 0, slow: 0 };
  constructor(config: ConfigService) {
    const uri = new URL(config.getOrThrow<string>("DATABASE_URL"));
    if (!uri.searchParams.has("connection_limit"))
      uri.searchParams.set("connection_limit", "5");
    if (!uri.searchParams.has("pool_timeout"))
      uri.searchParams.set("pool_timeout", "5");
    super({
      datasourceUrl: uri.toString(),
      log: [{ emit: "event", level: "query" }],
    });
    this.$on("query", (e) => {
      this.metrics.queries++;
      this.metrics.durationMs += e.duration;
      if (e.duration > 200) this.metrics.slow++;
    });
  }
  async available() {
    try {
      await this.$queryRaw`SELECT "canonicalId" FROM "Movie" LIMIT 1`;
      return true;
    } catch {
      return false;
    }
  }
  async onModuleDestroy() {
    await this.$disconnect();
  }
}
@Module({ providers: [Database], exports: [Database] })
export class DatabaseModule {}
