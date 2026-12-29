import helmet from "helmet";
import { json } from "express";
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
      statusCode === 504
        ? "Recommendation service timed out"
        : statusCode === 502
          ? "Invalid recommendation response"
          : statusCode >= 500 && statusCode !== 503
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
  const proxies = env
    .getOrThrow<string>("TRUSTED_PROXY")
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
  if (proxies.length)
    app.getHttpAdapter().getInstance().set("trust proxy", proxies);
  app.setGlobalPrefix("api/v1");
  app.use(helmet());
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
          path: req.route?.path ?? "unmatched",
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
    credentials: true,
    allowedHeaders: [
      "Authorization",
      "Content-Type",
      "X-CineMatch",
      "X-Request-ID",
    ],
    exposedHeaders: ["x-request-id", "x-cache", "server-timing"],
  });
  app.use((req: Request, res: Response, next: NextFunction) => {
    const origin = req.headers.origin;
    const reject = (statusCode: number, message: string) =>
      res.status(statusCode).json({
        statusCode,
        message,
        requestId: res.getHeader("x-request-id"),
      });
    if (
      origin &&
      !env.getOrThrow<string[]>("ALLOWED_ORIGINS").includes(origin)
    ) {
      reject(403, "Origin not allowed");
      return;
    }
    if (
      req.is("application/x-www-form-urlencoded") ||
      req.is("multipart/form-data")
    ) {
      reject(415, "Use JSON");
      return;
    }
    json({ limit: "64kb", inflate: false })(
      req,
      res,
      (error?: { status?: number }) => {
        if (error) {
          reject(error.status === 413 ? 413 : 400, "Invalid or oversized JSON");
          return;
        }
        next();
      },
    );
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
      .addBearerAuth()
      .build();
    SwaggerModule.setup("docs", app, SwaggerModule.createDocument(app, spec));
  }
}
