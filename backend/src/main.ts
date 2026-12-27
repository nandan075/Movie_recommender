import "reflect-metadata";
import { NestFactory } from "@nestjs/core";
import { ConsoleLogger, LogLevel } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { AppModule } from "./app.module";
import { configure } from "./common/http";
async function main() {
  const logger = new ConsoleLogger({ json: true });
  const app = await NestFactory.create(AppModule, {
    logger,
    bodyParser: false,
  });
  const env = app.get(ConfigService);
  const levels: LogLevel[] = ["error", "warn", "log", "debug"];
  logger.setLogLevels(
    levels.slice(0, levels.indexOf(env.getOrThrow<LogLevel>("LOG_LEVEL")) + 1),
  );
  configure(app);
  app.enableShutdownHooks();
  await app.listen(env.getOrThrow<number>("PORT"), "0.0.0.0");
}
void main();
