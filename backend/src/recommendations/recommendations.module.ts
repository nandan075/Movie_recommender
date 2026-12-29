import {
  BadGatewayException,
  BadRequestException,
  Body,
  Controller,
  GatewayTimeoutException,
  HttpCode,
  Injectable,
  Logger,
  Module,
  NotFoundException,
  Post,
  Res,
  ServiceUnavailableException,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import {
  ApiOkResponse,
  ApiProperty,
  ApiPropertyOptional,
} from "@nestjs/swagger";
import { Type } from "class-transformer";
import {
  ArrayMaxSize,
  IsArray,
  IsInt,
  IsNumber,
  Max,
  Min,
  IsIn,
  ValidateNested,
} from "class-validator";
import type { Response } from "express";
import { z } from "zod";
import { Actor, Principal, Protected } from "../auth/access";
import { Cache } from "../cache/cache.module";
import { Errors } from "../common/http";
import { Database, DatabaseModule } from "../database/database.module";
import { MovieView, select } from "../movies/movies.module";

class Limit {
  @ApiPropertyOptional({ default: 10, minimum: 1, maximum: 50 })
  @IsInt()
  @Min(1)
  @Max(50)
  limit = 10;
}
class Similar extends Limit {
  @ApiProperty() @IsInt() @Min(0) @Max(2147483647) canonicalId!: number;
}
class Rating {
  @ApiProperty() @IsInt() @Min(0) @Max(2147483647) canonicalId!: number;
  @ApiProperty()
  @IsNumber()
  @IsIn([0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5])
  @Min(0.5)
  @Max(5)
  rating!: number;
  @ApiProperty({ description: "Unix timestamp in seconds" })
  @IsInt()
  @Min(0)
  timestamp!: number;
}
class Personal extends Limit {
  @ApiProperty({ type: [Rating] })
  @IsArray()
  @ArrayMaxSize(500)
  @ValidateNested({ each: true })
  @Type(() => Rating)
  history!: Rating[];
}
class Hit extends MovieView {
  @ApiProperty() rank!: number;
  @ApiProperty() score!: number;
  @ApiProperty() strategy!: string;
}
class Results {
  @ApiProperty({ type: [Hit] }) items!: Hit[];
  @ApiProperty() version!: string;
}
const digest = z.string().regex(/^[a-f0-9]{64}$/);
const ranked = z.strictObject({
  version: z.string().min(1),
  catalogue_sha256: digest,
  preprocessing_sha256: digest,
  items: z
    .array(
      z.strictObject({
        movie_id: z.number().int().nonnegative().max(2147483647),
        rank: z.number().int().positive(),
        score: z.number().finite(),
        strategy: z.string().min(1),
        model_version: z.string(),
      }),
    )
    .max(50),
});
export const RELEASE = "cinematch-08-ecc3331475380f9d";
type Onboarding = {
  genres: string[];
  languages: string[];
  favorites: number[];
};
type Mode = "personal" | "similar";

@Injectable()
export class InferenceClient {
  private active = 0;
  constructor(private readonly env: ConfigService) {}
  async predict(mode: Mode, payload: object, requestId: string) {
    if (this.active >= this.env.getOrThrow<number>("ML_INFLIGHT_MAX"))
      throw new ServiceUnavailableException("Inference busy");
    this.active++;
    try {
      return await this.request(mode, payload, requestId);
    } finally {
      this.active--;
    }
  }
  private async request(mode: Mode, payload: object, requestId: string) {
    const endpoint = new URL(
      "/recommendations/" + mode,
      this.env.getOrThrow<string>("ML_SERVICE_URL"),
    );
    const timeout = this.env.getOrThrow<number>("ML_TIMEOUT_MS");
    const signal = AbortSignal.timeout(timeout);
    // Both operations are read-only. Never duplicate an expensive timed-out prediction.
    for (let attempt = 1; attempt <= 2; attempt++) {
      const started = performance.now();
      let status = 0;
      try {
        const r = await fetch(endpoint, {
          method: "POST",
          redirect: "error",
          signal,
          headers: {
            "Content-Type": "application/json",
            "X-Request-ID": requestId,
          },
          body: JSON.stringify(payload),
        });
        status = r.status;
        if (!r.ok) {
          await r.body?.cancel();
          if (attempt === 1 && status === 502) continue;
          if (status === 504) throw new GatewayTimeoutException();
          if (status === 404) throw new NotFoundException("Unknown movie");
          if (status === 422)
            throw new BadRequestException("Invalid recommendation request");
          if (status === 503)
            throw new ServiceUnavailableException(
              "Recommendations unavailable",
            );
          throw new BadGatewayException();
        }
        const reader = r.body?.getReader();
        const decoder = new TextDecoder();
        let bytes = 0;
        let raw = "";
        if (reader) {
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            bytes += value.length;
            if (bytes > 256 * 1024) {
              await reader.cancel();
              throw new BadGatewayException();
            }
            raw += decoder.decode(value, { stream: true });
          }
          raw += decoder.decode();
        }
        status = 502;
        const data = ranked.parse(JSON.parse(raw));
        const elapsed = performance.now() - started;
        status = 200;
        const timing = r.headers
          .get("server-timing")
          ?.match(/^inference;dur=(\d+(?:\.\d+)?)$/);
        return { data, elapsed, inference: timing?.[1] };
      } catch (err) {
        if (signal.aborted) {
          status = 504;
          throw new GatewayTimeoutException();
        }
        if (!status) {
          if (attempt === 1) continue;
          throw new ServiceUnavailableException("Recommendations unavailable");
        }
        if (
          err instanceof SyntaxError ||
          err instanceof z.ZodError ||
          err instanceof TypeError
        )
          throw new BadGatewayException();
        throw err;
      } finally {
        Logger.log(
          {
            requestId,
            mode,
            attempt,
            status,
            durationMs: performance.now() - started,
          },
          "Inference",
        );
      }
    }
    throw new ServiceUnavailableException();
  }
}

@Injectable()
export class Recommendations {
  constructor(
    private readonly db: Database,
    private readonly client: InferenceClient,
    private readonly env: ConfigService,
  ) {}
  async registered(userId: string, limit: number, res: Response) {
    const u = await this.db.user.findUniqueOrThrow({
      where: { id: userId },
      select: {
        ratings: {
          where: { movie: { available: true } },
          orderBy: [{ updatedAt: "desc" }, { movieId: "asc" }],
          take: 500,
          select: {
            movie: { select: { canonicalId: true } },
            value: true,
            updatedAt: true,
          },
        },
        favorites: {
          where: { movie: { available: true } },
          take: 50,
          orderBy: [{ createdAt: "desc" }, { movieId: "asc" }],
          select: { movie: { select: { canonicalId: true } } },
        },
        genres: { select: { genre: { select: { name: true } } } },
        languages: { select: { language: true } },
      },
    });
    const history = u.ratings.reverse().map((r) => ({
      canonicalId: r.movie.canonicalId,
      rating: r.value.toNumber(),
      timestamp: Math.floor(r.updatedAt.getTime() / 1000),
    }));
    const preferences = history.length
      ? undefined
      : {
          genres: u.genres.map((g) => g.genre.name),
          languages: u.languages.map((l) => l.language),
          favorites: u.favorites.map((f) => f.movie.canonicalId),
        };
    return this.run({ limit, history }, res, preferences);
  }
  async run(
    input: Similar | Personal,
    res: Response,
    preferences?: Onboarding,
  ): Promise<Results> {
    const personal = "history" in input;
    if (
      input.limit > this.env.getOrThrow<number>("MAX_TOP_K") ||
      (personal &&
        input.history.some(
          (x) =>
            Array.isArray(x) || x.timestamp > Math.floor(Date.now() / 1000),
        ))
    )
      throw new BadRequestException("Invalid limit or timestamp");
    const ids = [
      ...new Set(
        personal
          ? [
              ...input.history.map((x) => x.canonicalId),
              ...(preferences?.favorites ?? []),
            ]
          : [input.canonicalId],
      ),
    ];
    const snapshot = await this.db.catalogSnapshot.findUnique({
      where: { id: 1 },
    });
    if (!snapshot?.verifiedRows)
      throw new ServiceUnavailableException("Catalogue import pending");
    if (
      ids.length &&
      (await this.db.movie.count({
        where: { canonicalId: { in: ids }, available: true },
      })) !== ids.length
    )
      throw new NotFoundException("Movie unavailable");
    const payload = personal
      ? {
          limit: input.limit,
          ...preferences,
          history: input.history.map((x) => ({
            movie_id: x.canonicalId,
            rating: x.rating,
            timestamp: x.timestamp,
          })),
        }
      : { limit: input.limit, movie_id: input.canonicalId };
    const { data, elapsed, inference } = await this.client.predict(
      personal ? "personal" : "similar",
      payload,
      String(res.getHeader("x-request-id")),
    );
    if (
      (this.env.get("NODE_ENV") !== "test" && data.version !== RELEASE) ||
      snapshot.catalogueSha256 !== data.catalogue_sha256 ||
      snapshot.preprocessingSha256 !== data.preprocessing_sha256
    )
      throw new ServiceUnavailableException("Catalogue and model mismatch");
    const wanted = data.items.map((x) => x.movie_id);
    if (
      wanted.length > input.limit ||
      new Set(wanted).size !== wanted.length ||
      data.items.some(
        (x, i) =>
          x.rank !== i + 1 ||
          x.model_version !== data.version ||
          x.movie_id >= snapshot.verifiedRows ||
          ids.includes(x.movie_id),
      )
    )
      throw new BadGatewayException();
    const start = performance.now();
    const movies = wanted.length
      ? await this.db.movie.findMany({
          where: { canonicalId: { in: wanted }, available: true },
          select,
        })
      : [];
    if (movies.length !== wanted.length)
      throw new ServiceUnavailableException("Enrichment incomplete");
    const byId = new Map(movies.map((x) => [x.canonicalId, x]));
    res.setHeader(
      "Server-Timing",
      [
        "ml;dur=" + elapsed.toFixed(3),
        "enrich;dur=" + (performance.now() - start).toFixed(3),
        ...(inference ? ["inference;dur=" + inference] : []),
      ].join(", "),
    );
    const items = data.items.flatMap(({ movie_id, rank, score, strategy }) => {
      const movie = byId.get(movie_id);
      return movie ? [{ ...movie, rank, score, strategy }] : [];
    });
    return { items, version: data.version };
  }
}
@Controller("recommendations")
class RecommendationController {
  constructor(
    private readonly recommendations: Recommendations,
    private cache: Cache,
    private db: Database,
  ) {}
  private async cached(
    mode: string,
    params: unknown,
    res: Response,
    loader: () => Promise<Results>,
  ) {
    const snapshot = await this.db.catalogSnapshot.findUnique({
      where: { id: 1 },
    });
    if (!snapshot?.verifiedRows)
      throw new ServiceUnavailableException("Catalogue import pending");
    return this.cache.remember(
      mode,
      [RELEASE, snapshot.catalogueSha256, snapshot.preprocessingSha256, params],
      120,
      res,
      loader,
      (v) => v.version === RELEASE,
    );
  }
  @Post("me")
  @Protected()
  @HttpCode(200)
  @ApiOkResponse({ type: Results })
  async me(
    @Actor() a: Principal,
    @Body() input: Limit,
    @Res({ passthrough: true }) res: Response,
  ) {
    const { historyVersion } = await this.db.user.findUniqueOrThrow({
      where: { id: a.id },
      select: { historyVersion: true },
    });
    return this.cached(
      "personal",
      [a.id, historyVersion, input.limit],
      res,
      () => this.recommendations.registered(a.id, input.limit, res),
    );
  }
  @Post("similar")
  @HttpCode(200)
  @ApiOkResponse({ type: Results })
  @Errors(400, 404, 502, 503, 504)
  similar(@Body() input: Similar, @Res({ passthrough: true }) res: Response) {
    return this.cached("similar", input, res, () =>
      this.recommendations.run(input, res),
    );
  }
  @Post("personal")
  @HttpCode(200)
  @ApiOkResponse({ type: Results })
  @Errors(400, 404, 502, 503, 504)
  personal(@Body() input: Personal, @Res({ passthrough: true }) res: Response) {
    return this.recommendations.run(input, res);
  }
}
@Module({
  imports: [DatabaseModule],
  controllers: [RecommendationController],
  providers: [Recommendations, InferenceClient],
})
export class RecommendationsModule {}
