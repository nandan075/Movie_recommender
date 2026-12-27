import { UsersModule } from "./users/users.module";
import { ActivityModule } from "./activity/activity.module";
import { CacheModule } from "./cache/cache.module";
import { QueueModule } from "./jobs/jobs.module";
import { DiagnosticsModule } from "./health/diagnostics.module";
import { Module } from "@nestjs/common";
import { ConfigModule } from "@nestjs/config";
import { validate } from "./config/environment";
import { AuthModule } from "./auth/auth.module";
import { HealthModule } from "./health/health.module";
import { MoviesModule } from "./movies/movies.module";
import { RecommendationsModule } from "./recommendations/recommendations.module";
@Module({
  imports: [
    ConfigModule.forRoot({
      isGlobal: true,
      envFilePath: [".env", "../.env"],
      validate,
    }),
    AuthModule,
    UsersModule,
    ActivityModule,
    CacheModule,
    QueueModule,
    DiagnosticsModule,
    HealthModule,
    MoviesModule,
    RecommendationsModule,
  ],
})
export class AppModule {}
