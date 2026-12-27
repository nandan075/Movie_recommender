import {
  Injectable,
  NotFoundException,
  ConflictException,
} from "@nestjs/common";
import { EventType, Prisma } from "@prisma/client";
import { Type } from "class-transformer";
import { IsInt, Min, Max } from "class-validator";
import { ApiPropertyOptional } from "@nestjs/swagger";
import { Database } from "../database/database.module";

export class Window {
  @ApiPropertyOptional() @Type(() => Number) @IsInt() @Min(1) @Max(1000) page =
    1;
  @ApiPropertyOptional() @Type(() => Number) @IsInt() @Min(1) @Max(50) limit =
    20;
}
export const bounds = ({ page, limit }: Window) => ({
  skip: (page - 1) * limit,
  take: limit,
});
export const summary = { canonicalId: true, title: true, year: true } as const;
export async function movieKey(
  db: Prisma.TransactionClient,
  canonicalId: number,
) {
  const movie = await db.movie.findUnique({
    where: { canonicalId, available: true },
    select: { id: true },
  });
  if (!movie) throw new NotFoundException("Movie unavailable");
  return movie.id;
}

@Injectable()
export class Activity {
  constructor(private db: Database) {}
  async record(
    userId: string,
    canonicalId: number,
    type: EventType,
    eventKey: string,
  ) {
    return this.db.$transaction(async (tx) => {
      const profile = await tx.userProfile.findUnique({ where: { userId } });
      if (!profile?.trackViews) return { recorded: false };
      const movieId = await movieKey(tx, canonicalId);
      const existing = await tx.interaction.upsert({
        where: { userId_eventKey: { userId, eventKey } },
        create: { movieId, userId, type, eventKey },
        update: {},
        select: { type: true, movieId: true },
      });
      if (existing.movieId !== movieId || existing.type !== type)
        throw new ConflictException("Event key already used");
      return { recorded: true };
    });
  }
  async change(
    userId: string,
    canonicalId: number,
    type: EventType,
    fn: (tx: Prisma.TransactionClient, movieId: number) => Promise<boolean>,
  ) {
    await this.db.$transaction(async (tx) => {
      // Order same-account mutations before checking for duplicate state.
      await tx.$queryRaw`SELECT id FROM "User" WHERE id=${userId}::uuid FOR UPDATE`;
      const movieId = await movieKey(tx, canonicalId);
      if (!(await fn(tx, movieId))) return;
      await tx.interaction.create({ data: { type, movieId, userId } });
      await tx.user.update({
        where: { id: userId },
        data: { historyVersion: { increment: 1 } },
      });
    });
  }
}
