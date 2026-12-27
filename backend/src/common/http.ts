import { Prisma } from "@prisma/client";
import { ApiProperty, ApiResponse } from "@nestjs/swagger";
import {
  ArgumentsHost,
  Catch,
  ExceptionFilter,
  HttpException,
  INestApplication,
  Logger,
  ValidationPipe,
  applyDecorators,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { randomUUID } from "node:crypto";
import type { Request, Response, NextFunction } from "express";
import { DocumentBuilder, SwaggerModule } from "@nestjs/swagger";
export class ApiError {
  @ApiProperty() statusCode!: number;
  @ApiProperty() message!: string;
  @ApiProperty() requestId!: string;
}
export const Errors = (...codes: number[]) =>
  applyDecorators(
    ...codes.map((status) => ApiResponse({ status, type: ApiError })),
  );
@Catch()
class ErrorsFilter implements ExceptionFilter {
  catch(ex: unknown, host: ArgumentsHost) {
    const res = host.switchToHttp().getResponse<Response>();
    if (ex instanceof Prisma.PrismaClientKnownRequestError) {
      if (ex.code === "P2002") ex = new HttpException("Conflict", 409);
      else if (["P2025", "P2003"].includes(ex.code))
        ex = new HttpException("Resource unavailable", 404);
      else if (["P1001", "P1017", "P2024"].includes(ex.code))
        ex = new HttpException("Database unavailable", 503);
    }
    const statusCode = ex instanceof HttpException ? ex.getStatus() : 500;
    const response = ex instanceof HttpException ? ex.getResponse() : null;
    const detail =
      response && typeof response === "object" && "message" in response
        ? response.message
        : response;
    const message =
      statusCode >= 500 && statusCode !== 503
        ? "Internal server error"
        : Array.isArray(detail)
          ? detail.join("; ")
          : String(detail ?? "Service unavailable");
    res
      .status(statusCode)
      .json({ statusCode, message, requestId: res.getHeader("x-request-id") });
  }
}
export function configure(app: INestApplication) {
  const env = app.get(ConfigService);
  app.setGlobalPrefix("api/v1");
  app.use((req: Request, res: Response, next: NextFunction) => {
    const incoming = req.header("x-request-id");
    const requestId =
      incoming && /^[\w.-]{1,80}$/.test(incoming) ? incoming : randomUUID();
    res.setHeader("x-request-id", requestId);
    const start = Date.now();
    res.on("finish", () =>
      Logger.log(
        {
          requestId,
          method: req.method,
          path: req.path,
          status: res.statusCode,
          durationMs: Date.now() - start,
        },
        "HTTP",
      ),
    );
    next();
  });
  app.enableCors({
    origin: env.getOrThrow<string[]>("ALLOWED_ORIGINS"),
    exposedHeaders: ["x-request-id"],
  });
  app.useGlobalPipes(
    new ValidationPipe({
      transform: true,
      whitelist: true,
      forbidNonWhitelisted: true,
    }),
  );
  app.useGlobalFilters(new ErrorsFilter());
  if (env.get("NODE_ENV") !== "production") {
    const spec = new DocumentBuilder()
      .setTitle("CineMatch")
      .setVersion("1")
      .build();
    SwaggerModule.setup("docs", app, SwaggerModule.createDocument(app, spec));
  }
}
