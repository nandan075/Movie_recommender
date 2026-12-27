import {
  Controller,
  Get,
  Module,
  Param,
  Query,
  Injectable,
  NotFoundException,
} from "@nestjs/common";
import { IsInt, IsOptional, IsString, Length, Max, Min } from "class-validator";
import { Transform } from "class-transformer";
import {
  ApiOkResponse,
  ApiParam,
  ApiProperty,
  ApiPropertyOptional,
} from "@nestjs/swagger";
import { Database, DatabaseModule } from "../database/database.module";
import { Errors } from "../common/http";
const Integer = () =>
  Transform(({ value }) =>
    typeof value === "string" && /^(0|[1-9]\d*)$/.test(value)
      ? Number(value)
      : NaN,
  );
class Pagination {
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
class Identity {
  @Integer() @IsInt() @Min(0) @Max(2147483647) id!: number;
}
export class MovieView {
  @ApiProperty() canonicalId!: number;
  @ApiProperty() title!: string;
  @ApiProperty({ type: Number, nullable: true }) year!: number | null;
  @ApiProperty({ type: String, nullable: true }) language!: string | null;
  @ApiProperty({ type: String, nullable: true }) overview!: string | null;
  @ApiProperty() isIndian!: boolean;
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
} as const;
@Injectable()
export class MoviesService {
  constructor(private readonly db: Database) {}
  async list({ page, limit, q, after }: Pagination): Promise<Page> {
    const rows = await this.db.movie.findMany({
      where: {
        available: true,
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
      orderBy: { canonicalId: "asc" },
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
  async one(canonicalId: number): Promise<MovieView> {
    const movie = await this.db.movie.findUnique({
      where: { canonicalId, available: true },
      select,
    });
    if (!movie) throw new NotFoundException("Movie unavailable");
    return movie;
  }
}
@Controller("movies")
class MoviesController {
  constructor(private readonly movies: MoviesService) {}
  @Get()
  @ApiOkResponse({ type: Page })
  @Errors(400, 500)
  list(@Query() pagination: Pagination) {
    return this.movies.list(pagination);
  }
  @Get(":id")
  @ApiParam({
    name: "id",
    schema: { type: "integer", minimum: 0, maximum: 2147483647 },
    description: "Canonical ML movie ID",
  })
  @ApiOkResponse({ type: MovieView })
  @Errors(400, 404, 500)
  one(@Param() params: Identity) {
    return this.movies.one(params.id);
  }
}
@Module({
  imports: [DatabaseModule],
  providers: [MoviesService],
  controllers: [MoviesController],
})
export class MoviesModule {}
