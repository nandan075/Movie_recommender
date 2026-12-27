import { Module } from "@nestjs/common";
import { ConfigModule } from "@nestjs/config";
import { validate } from "./config/environment";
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
    HealthModule,
    MoviesModule,
    RecommendationsModule,
  ],
})
export class AppModule {}
