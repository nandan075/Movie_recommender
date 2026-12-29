import {
  Get,
  Put,
  Delete,
  Controller,
  Query,
  Body,
  Param,
  HttpCode,
} from "@nestjs/common";
import { IsIn, IsString, Length, Matches } from "class-validator";
import { ApiProperty } from "@nestjs/swagger";
import { Actor, Principal, Protected } from "../auth/access";
import { Database } from "../database/database.module";
import { Identity } from "../movies/movies.module";
import { Activity, bounds, Window, summary, movieKey } from "./activity";

class Stars {
  @ApiProperty() @IsIn([0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5]) value!: number;
}
class Comment {
  @ApiProperty() @IsString() @Length(1, 2000) @Matches(/\S/) content!: string;
}

@Controller()
export class RatingsController {
  constructor(
    private db: Database,
    private activity: Activity,
  ) {}
  @Protected()
  @Get("users/me/ratings")
  ratings(@Actor() a: Principal, @Query() w: Window) {
    return this.db.rating.findMany({
      where: { userId: a.id },
      select: { movie: { select: summary }, value: true, updatedAt: true },
      ...bounds(w),
      orderBy: [{ updatedAt: "desc" }, { movieId: "asc" }],
    });
  }
  @Get("movies/:id/ratings")
  async aggregate(@Param() { id }: Identity) {
    const movieId = await movieKey(this.db, id);
    const r = await this.db.rating.aggregate({
      where: { movieId },
      _avg: { value: true },
      _count: true,
    });
    return { count: r._count, average: r._avg.value?.toNumber() ?? null };
  }
  @Protected()
  @Put("movies/:id/rating")
  @HttpCode(204)
  set(
    @Actor() { id: userId }: Principal,
    @Param() { id }: Identity,
    @Body() { value }: Stars,
  ) {
    return this.activity.change(
      userId,
      id,
      "RATING_SET",
      async (tx, movieId) => {
        const where = { userId_movieId: { userId, movieId } };
        if ((await tx.rating.findUnique({ where }))?.value.equals(value))
          return false;
        await tx.rating.upsert({
          where,
          create: { userId, movieId, value },
          update: { value },
        });
        return true;
      },
    );
  }
  @Protected()
  @Delete("movies/:id/rating")
  @HttpCode(204)
  remove(@Actor() { id: userId }: Principal, @Param() { id }: Identity) {
    return this.activity.change(
      userId,
      id,
      "RATING_REMOVED",
      async (tx, movieId) =>
        (await tx.rating.deleteMany({ where: { userId, movieId } })).count > 0,
    );
  }
  @Protected()
  @Get("users/me/reviews")
  ownReviews(@Actor() a: Principal, @Query() w: Window) {
    return this.db.review.findMany({
      where: { userId: a.id },
      select: {
        movie: { select: summary },
        content: true,
        visibility: true,
        updatedAt: true,
      },
      ...bounds(w),
      orderBy: [{ updatedAt: "desc" }, { movieId: "asc" }],
    });
  }
  @Get("movies/:id/reviews")
  async reviews(@Param() { id }: Identity, @Query() w: Window) {
    return this.db.review.findMany({
      where: {
        movieId: await movieKey(this.db, id),
        visibility: "PUBLIC",
        user: { status: "ACTIVE" },
      },
      select: {
        content: true,
        user: { select: { displayName: true } },
        updatedAt: true,
      },
      orderBy: [{ createdAt: "desc" }, { userId: "asc" }],
      ...bounds(w),
    });
  }
  @Protected()
  @Put("movies/:id/review")
  @HttpCode(204)
  async review(
    @Actor() { id: userId }: Principal,
    @Param() { id }: Identity,
    @Body() input: Comment,
  ) {
    const movieId = await movieKey(this.db, id);
    const content = input.content.trim();
    await this.db.review.upsert({
      where: { userId_movieId: { userId, movieId } },
      create: { movieId, userId, content, visibility: "PUBLIC" },
      update: { content },
    });
  }
  @Protected()
  @Delete("movies/:id/review")
  @HttpCode(204)
  async deleteReview(
    @Actor() { id: userId }: Principal,
    @Param() { id }: Identity,
  ) {
    await this.db.review.deleteMany({
      where: { userId, movieId: await movieKey(this.db, id) },
    });
  }
}
