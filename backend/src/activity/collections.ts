import {
  Body,
  Param,
  ParseUUIDPipe,
  Controller,
  NotFoundException,
  Get,
  Post,
  Put,
  Delete,
  HttpCode,
  Query,
  Injectable,
} from "@nestjs/common";
import { IsString, Length, Matches, IsBoolean, IsUUID } from "class-validator";
import { ApiProperty } from "@nestjs/swagger";
import { Protected, Actor, Principal } from "../auth/access";
import { Database } from "../database/database.module";
import { Identity } from "../movies/movies.module";
import { Activity, bounds, Window, summary } from "./activity";
class List {
  @ApiProperty() @IsString() @Length(1, 80) @Matches(/\S/) name!: string;
  @ApiProperty() @IsBoolean() isPublic = false;
}
class Item extends Identity {
  @IsUUID() listId!: string;
}
const fields = { id: true, name: true, isPublic: true } as const;
@Injectable()
export class Collections {
  constructor(
    private db: Database,
    private activity: Activity,
  ) {}
  async contents(id: string, w: Window, userId?: string) {
    const list = await this.db.watchlist.findFirst({
      where: {
        id,
        ...(userId
          ? { userId }
          : { isPublic: true, user: { status: "ACTIVE" } }),
      },
      select: {
        ...fields,
        items: {
          select: { movie: { select: summary } },
          orderBy: [{ addedAt: "desc" }, { movieId: "asc" }],
          ...bounds(w),
        },
      },
    });
    if (!list) throw new NotFoundException();
    return list;
  }
  favorite(userId: string, id: number, add: boolean) {
    return this.activity.change(
      userId,
      id,
      add ? "FAVORITED" : "UNFAVORITED",
      async (tx, movieId) => {
        const row = { userId, movieId };
        const result = add
          ? await tx.favoriteMovie.createMany({
              data: [row],
              skipDuplicates: true,
            })
          : await tx.favoriteMovie.deleteMany({ where: row });
        return result.count > 0;
      },
    );
  }
  membership(userId: string, { id, listId }: Item, add: boolean) {
    return this.activity.change(
      userId,
      id,
      add ? "LIST_ADD" : "LIST_REMOVE",
      async (tx, movieId) => {
        if (!(await tx.watchlist.findUnique({ where: { id: listId, userId } })))
          throw new NotFoundException();
        const row = { userId, listId, movieId };
        const result = add
          ? await tx.watchlistItem.createMany({
              data: [row],
              skipDuplicates: true,
            })
          : await tx.watchlistItem.deleteMany({ where: row });
        return result.count > 0;
      },
    );
  }
}
@Controller("watchlists")
export class SharedLists {
  constructor(private service: Collections) {}
  @Get(":id") list(@Param("id", ParseUUIDPipe) id: string, @Query() w: Window) {
    return this.service.contents(id, w);
  }
}
@Protected()
@Controller("users/me")
export class CollectionsController {
  constructor(
    private db: Database,
    private service: Collections,
  ) {}
  @Get("favorites") favorites(
    @Actor() { id: userId }: Principal,
    @Query() w: Window,
  ) {
    return this.db.favoriteMovie.findMany({
      where: { userId },
      orderBy: [{ createdAt: "desc" }, { movieId: "asc" }],
      select: { movie: { select: summary } },
      ...bounds(w),
    });
  }
  @Put("favorites/:id") @HttpCode(204) addFavorite(
    @Actor() a: Principal,
    @Param() { id }: Identity,
  ) {
    return this.service.favorite(a.id, id, true);
  }
  @Delete("favorites/:id") @HttpCode(204) removeFavorite(
    @Actor() a: Principal,
    @Param() { id }: Identity,
  ) {
    return this.service.favorite(a.id, id, false);
  }
  @Get("watchlists") all(
    @Actor() { id: userId }: Principal,
    @Query() w: Window,
  ) {
    return this.db.watchlist.findMany({
      where: { userId },
      orderBy: { name: "asc" },
      select: fields,
      ...bounds(w),
    });
  }
  @Post("watchlists") create(
    @Actor() { id: userId }: Principal,
    @Body() b: List,
  ) {
    return this.db.watchlist.create({
      data: { userId, name: b.name.trim(), isPublic: b.isPublic },
      select: fields,
    });
  }
  @Put("watchlists/:id") update(
    @Actor() { id: userId }: Principal,
    @Param("id", ParseUUIDPipe) id: string,
    @Body() b: List,
  ) {
    return this.db.watchlist.update({
      where: { id, userId },
      data: { name: b.name.trim(), isPublic: b.isPublic },
      select: fields,
    });
  }
  @Delete("watchlists/:id") @HttpCode(204) async remove(
    @Actor() { id: userId }: Principal,
    @Param("id", ParseUUIDPipe) id: string,
  ) {
    await this.db.$transaction(async (tx) => {
      await tx.user.update({
        where: { id: userId },
        data: { historyVersion: { increment: 1 } },
      });
      await tx.watchlist.delete({ where: { id, userId } });
    });
  }
  @Get("watchlists/:id") one(
    @Actor() a: Principal,
    @Param("id", ParseUUIDPipe) id: string,
    @Query() w: Window,
  ) {
    return this.service.contents(id, w, a.id);
  }
  @Put("watchlists/:listId/items/:id")
  @HttpCode(204)
  add(@Actor() a: Principal, @Param() p: Item) {
    return this.service.membership(a.id, p, true);
  }
  @Delete("watchlists/:listId/items/:id")
  @HttpCode(204)
  drop(@Actor() a: Principal, @Param() p: Item) {
    return this.service.membership(a.id, p, false);
  }
}
