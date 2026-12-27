import { Module } from "@nestjs/common";
import { ConfigModule } from "@nestjs/config";
import { validate } from "./config/environment";
import { HealthModule } from "./health/health.module";
import { MoviesModule } from "./movies/movies.module";
@Module({
  imports: [
    ConfigModule.forRoot({
      isGlobal: true,
      envFilePath: [".env", "../.env"],
      validate,
    }),
    HealthModule,
    MoviesModule,
  ],
})
export class AppModule {}
