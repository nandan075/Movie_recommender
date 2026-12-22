import { Injectable, Module, OnModuleDestroy } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { PrismaClient } from "@prisma/client";
@Injectable()
export class Database extends PrismaClient implements OnModuleDestroy {
  constructor(config: ConfigService) {
    super({ datasourceUrl: config.getOrThrow<string>("DATABASE_URL") });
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
