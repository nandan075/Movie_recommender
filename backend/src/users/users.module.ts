import {
  Controller,
  Get,
  Put,
  Delete,
  Module,
  Body,
  Param,
  ParseUUIDPipe,
  Injectable,
  BadRequestException,
  HttpCode,
} from "@nestjs/common";
import {
  IsBoolean,
  IsArray,
  ArrayMaxSize,
  ArrayUnique,
  IsString,
  MaxLength,
  Matches,
} from "class-validator";
import { ApiProperty } from "@nestjs/swagger";
import { Actor, Principal, Protected } from "../auth/access";
import { Name } from "../auth/auth.module";
import { AuthService, publicAccount } from "../auth/auth.service";
import { Database } from "../database/database.module";

class Profile extends Name {
  @ApiProperty() @IsString() @MaxLength(400) bio!: string;
  @ApiProperty() @IsBoolean() trackViews!: boolean;
}
class Preferences {
  @ApiProperty({ type: [String] })
  @IsArray()
  @ArrayUnique()
  @ArrayMaxSize(12)
  @Matches(/^[a-z]{2,3}$/, { each: true })
  languages!: string[];
  @ApiProperty({ type: [String] })
  @IsArray()
  @ArrayUnique()
  @ArrayMaxSize(12)
  @IsString({ each: true })
  @MaxLength(60, { each: true })
  genres!: string[];
}

@Injectable()
export class Accounts {
  constructor(private db: Database) {}
  async profile(id: string) {
    const u = await this.db.user.findUniqueOrThrow({
      where: { id },
      select: {
        ...publicAccount,
        profile: { select: { bio: true, trackViews: true } },
        genres: { select: { genre: { select: { name: true } } } },
        languages: { select: { language: true } },
      },
    });
    return {
      ...u,
      profile: u.profile ?? { bio: "", trackViews: false },
      genres: u.genres.map((g) => g.genre.name),
      languages: u.languages.map((l) => l.language),
    };
  }
  async preferences(id: string, input: Preferences) {
    const names = input.genres.map((n) => n.trim().toLowerCase());
    const genres = await this.db.genre.findMany({
      where: { name: { in: names } },
      select: { id: true },
    });
    if (genres.length !== names.length)
      throw new BadRequestException("Unknown or repeated genre");
    await this.db.$transaction(async (tx) => {
      await tx.user.update({
        where: { id },
        data: { historyVersion: { increment: 1 } },
      });
      await tx.favoriteGenre.deleteMany({ where: { userId: id } });
      await tx.preferredLanguage.deleteMany({ where: { userId: id } });
      await tx.favoriteGenre.createMany({
        data: genres.map((g) => ({ userId: id, genreId: g.id })),
      });
      await tx.preferredLanguage.createMany({
        data: input.languages.map((language) => ({ userId: id, language })),
      });
    });
    return this.profile(id);
  }
}
@Controller("users/me")
@Protected()
class UsersController {
  constructor(
    private db: Database,
    private accounts: Accounts,
    private auth: AuthService,
  ) {}
  @Get() me(@Actor() a: Principal) {
    return this.accounts.profile(a.id);
  }
  @Put() async update(@Actor() a: Principal, @Body() input: Profile) {
    const { displayName, ...profile } = input;
    await this.db.user.update({
      where: { id: a.id },
      data: {
        displayName: displayName.trim(),
        profile: { upsert: { create: profile, update: profile } },
      },
    });
    return this.accounts.profile(a.id);
  }
  @Put("preferences") preferences(
    @Actor() a: Principal,
    @Body() input: Preferences,
  ) {
    return this.accounts.preferences(a.id, input);
  }
  @Get("sessions") async sessions(@Actor() a: Principal) {
    const rows = await this.db.session.findMany({
      where: { userId: a.id, revokedAt: null, expiresAt: { gt: new Date() } },
      select: { id: true, createdAt: true, expiresAt: true },
      orderBy: { createdAt: "desc" },
      take: 50,
    });
    return rows.map((s) => ({ ...s, current: s.id === a.sid }));
  }
  @Delete("sessions/:id")
  @HttpCode(204)
  revoke(@Actor() a: Principal, @Param("id", ParseUUIDPipe) id: string) {
    return this.auth.revoke(a.id, id);
  }
  @Delete()
  @HttpCode(204)
  async disable(@Actor() a: Principal) {
    await this.db.$transaction([
      this.db.user.update({
        where: { id: a.id },
        data: { status: "DISABLED" },
      }),
      this.db.session.updateMany({
        where: { userId: a.id, revokedAt: null },
        data: { revokedAt: new Date() },
      }),
      this.db.passwordReset.deleteMany({ where: { userId: a.id } }),
      this.db.watchlist.updateMany({
        where: { userId: a.id },
        data: { isPublic: false },
      }),
    ]);
  }
}
@Module({ providers: [Accounts], controllers: [UsersController] })
export class UsersModule {}
