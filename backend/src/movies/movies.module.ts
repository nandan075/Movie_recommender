import {
  Controller,
  Res,
  BadRequestException,
  Get,
  Module,
  Param,
  Query,
  Injectable,
  NotFoundException,
} from "@nestjs/common";
import {
  IsIn,
  Matches,
  IsInt,
  IsOptional,
  IsString,
  Length,
  Max,
  Min,
} from "class-validator";
import { Transform } from "class-transformer";
import {
  ApiOkResponse,
  ApiParam,
  ApiProperty,
  ApiPropertyOptional,
} from "@nestjs/swagger";
import { Database, DatabaseModule } from "../database/database.module";
import type { Response } from "express";
import { Cache } from "../cache/cache.module";
import { Errors } from "../common/http";
const Integer = () =>
  Transform(({ value }) =>
    typeof value === "string" && /^(0|[1-9]\d*)$/.test(value)
      ? Number(value)
      : NaN,
  );
export class Pagination {
  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @Length(1, 60)
  genre?: string;
  @ApiPropertyOptional({ minimum: 0, maximum: 10 })
  @IsOptional()
  @Integer()
  @IsInt()
  @Min(0)
  @Max(10)
  ratingMin?: number;
  @ApiPropertyOptional()
  @IsOptional()
  @Matches(/^[a-z]{2,3}$/)
  language?: string;
  @ApiPropertyOptional()
  @IsOptional()
  @Integer()
  @IsInt()
  @Min(1)
  @Max(9999)
  year?: number;
  @ApiPropertyOptional({ enum: ["canonical", "popular", "newest"] })
  @IsIn(["canonical", "popular", "newest"])
  sort = "canonical";
  @ApiPropertyOptional({ description: "Literal title substring" })
  @IsOptional()
  @IsString()
  @Transform(({ value }) => (typeof value === "string" ? value.trim() : value))
  @Length(1, 100)
  q?: string;
  @ApiPropertyOptional({ description: "Exclusive canonical ID cursor" })
  @IsOptional()
  @Integer()
  @IsInt()
  @Min(0)
  @Max(2147483647)
  after?: number;
  @ApiPropertyOptional({ default: 1, minimum: 1, maximum: 10000 })
  @Integer()
  @IsInt()
  @Min(1)
  @Max(10000)
  page = 1;
  @ApiPropertyOptional({ default: 12, minimum: 1, maximum: 50 })
  @Integer()
  @IsInt()
  @Min(1)
  @Max(50)
  limit = 12;
}
export class Identity {
  @Integer() @IsInt() @Min(0) @Max(2147483647) id!: number;
}
export class MovieView {
  @ApiProperty() canonicalId!: number;
  @ApiProperty() title!: string;
  @ApiProperty({ type: Number, nullable: true }) year!: number | null;
  @ApiProperty({ type: String, nullable: true }) language!: string | null;
  @ApiProperty({ type: String, nullable: true }) overview!: string | null;
  @ApiProperty() isIndian!: boolean;
  @ApiPropertyOptional({ type: String, nullable: true }) posterPath?:
    string | null;
  @ApiPropertyOptional({ type: String, nullable: true }) backdropPath?:
    string | null;
}
class MovieDetail extends MovieView {
  @ApiPropertyOptional({ type: String, nullable: true, format: "date-time" })
  releaseDate?: Date | null;
  @ApiPropertyOptional({ type: Number, nullable: true }) runtimeMinutes?:
    number | null;
  @ApiPropertyOptional({ type: Number, nullable: true }) ratingMean?:
    number | null;
  @ApiProperty({ type: [String] }) genres!: string[];
}
class Page {
  @ApiProperty({ type: [MovieView] }) items!: MovieView[];
  @ApiProperty() page!: number;
  @ApiProperty() limit!: number;
  @ApiProperty() hasMore!: boolean;
}
export const select = {
  canonicalId: true,
  title: true,
  year: true,
  language: true,
  overview: true,
  isIndian: true,
  posterPath: true,
  backdropPath: true,
} as const;
@Injectable()
export class MoviesService {
  constructor(private readonly db: Database) {}
  async list({
    page,
    limit,
    q,
    after,
    genre,
    ratingMin,
    language,
    year,
    sort,
  }: Pagination): Promise<Page> {
    if (after !== undefined && sort !== "canonical")
      throw new BadRequestException("Use page for sorted results");
    const rows = await this.db.movie.findMany({
      where: {
        available: true,
        language,
        year,
        ...(ratingMin === undefined ? {} : { ratingMean: { gte: ratingMin } }),
        ...(genre
          ? { genres: { some: { genre: { name: genre.toLowerCase() } } } }
          : {}),
        ...(q
          ? {
              title: {
                contains: q.replace(/[\\%_]/g, "\\$&"),
                mode: "insensitive" as const,
              },
            }
          : {}),
        ...(after !== undefined ? { canonicalId: { gt: after } } : {}),
      },
      select,
      orderBy:
        sort === "popular"
          ? [
              { popularity: { sort: "desc", nulls: "last" } },
              { canonicalId: "asc" },
            ]
          : sort === "newest"
            ? [
                { year: { sort: "desc", nulls: "last" } },
                { releaseDate: { sort: "desc", nulls: "last" } },
                { canonicalId: "asc" },
              ]
            : { canonicalId: "asc" },
      skip: after === undefined ? (page - 1) * limit : 0,
      take: limit + 1,
    });
    return {
      page,
      limit,
      items: rows.slice(0, limit),
      hasMore: rows.length > limit,
    };
  }
  async suggestions(q?: string) {
    if (!q || q.length < 3)
      throw new BadRequestException("Enter at least three characters");
    return this.db.movie.findMany({
      where: {
        available: true,
        title: { contains: q.replace(/[\\%_]/g, "\\$&"), mode: "insensitive" },
      },
      select: { title: true, canonicalId: true, year: true },
      orderBy: { canonicalId: "asc" },
      take: 8,
    });
  }
  async genres() {
    const rows = await this.db.genre.findMany({
      orderBy: { name: "asc" },
      take: 100,
      select: { name: true },
    });
    return rows.map((g) => g.name);
  }
  async one(canonicalId: number): Promise<MovieDetail> {
    const movie = await this.db.movie.findUnique({
      where: { canonicalId, available: true },
      select: {
        ...select,
        releaseDate: true,
        runtimeMinutes: true,
        ratingMean: true,
        genres: { select: { genre: { select: { name: true } } } },
      },
    });
    if (!movie) throw new NotFoundException("Movie unavailable");
    return { ...movie, genres: movie.genres.map((g) => g.genre.name).sort() };
  }
}
@Controller("movies")
class MoviesController {
  constructor(
    private readonly movies: MoviesService,
    private cache: Cache,
  ) {}
  @Get()
  @ApiOkResponse({ type: Page })
  @Errors(400, 500)
  list(
    @Query() pagination: Pagination,
    @Res({ passthrough: true }) res: Response,
  ) {
    return this.cache.remember("browse-with-art", pagination, 60, res, () =>
      this.movies.list(pagination),
    );
  }
  @Get("genres")
  @ApiOkResponse({ type: [String] })
  genres(@Res({ passthrough: true }) res: Response) {
    return this.cache.remember("genres", {}, 300, res, () =>
      this.movies.genres(),
    );
  }
  @Get("suggestions") suggestions(@Query() query: Pagination) {
    return this.movies.suggestions(query.q);
  }
  @Get(":id")
  @ApiParam({
    name: "id",
    schema: { type: "integer", minimum: 0, maximum: 2147483647 },
    description: "Canonical ML movie ID",
  })
  @ApiOkResponse({ type: MovieDetail })
  @Errors(400, 404, 500)
  one(@Param() params: Identity, @Res({ passthrough: true }) res: Response) {
    return this.cache.remember("movie-detail", params.id, 300, res, () =>
      this.movies.one(params.id),
    );
  }
}
@Module({
  imports: [DatabaseModule],
  providers: [MoviesService],
  controllers: [MoviesController],
})
export class MoviesModule {}
