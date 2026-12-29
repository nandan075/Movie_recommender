import {
  Body,
  Controller,
  Get,
  Module,
  Post,
  Global,
  Res,
  Req,
  HttpCode,
  ForbiddenException,
  UnauthorizedException,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { JwtModule } from "@nestjs/jwt";
import { ApiProperty, ApiHeader } from "@nestjs/swagger";
import { IsEmail, IsString, Length, MaxLength, Matches } from "class-validator";
import { Transform } from "class-transformer";
import { parse } from "cookie";
import type { Request, Response } from "express";
import { Database, DatabaseModule } from "../database/database.module";
import { AuthService, DevelopmentMail, publicAccount } from "./auth.service";
import { Actor, Protected, AccessGuard, Principal } from "./access";

class Email {
  @ApiProperty()
  @IsEmail()
  @MaxLength(320)
  @Transform(({ value }) =>
    typeof value === "string" ? value.trim().toLowerCase() : value,
  )
  email!: string;
}
class Credentials extends Email {
  @ApiProperty() @IsString() @Length(12, 128) @Matches(/\S/) password!: string;
}
export class Name {
  @ApiProperty()
  @IsString()
  @Length(1, 100)
  @Matches(/\S/)
  displayName!: string;
}
class Registration extends Credentials {
  @ApiProperty()
  @IsString()
  @Length(1, 100)
  @Matches(/\S/)
  displayName!: string;
}
class NextPassword {
  @ApiProperty()
  @IsString()
  @Length(12, 128)
  @Matches(/\S/)
  newPassword!: string;
}
class Reset extends NextPassword {
  @ApiProperty() @Matches(/^[\w-]{43}$/) token!: string;
}
class Change extends NextPassword {
  @ApiProperty() @IsString() @Length(1, 128) currentPassword!: string;
}

@Controller("auth")
class AuthController {
  constructor(
    private service: AuthService,
    private env: ConfigService,
    private db: Database,
  ) {}
  private get cookie() {
    return {
      httpOnly: true,
      secure: this.env.get("COOKIE_SECURE") === "true",
      sameSite: "strict" as const,
      path: "/api/v1/auth",
    };
  }
  private send(
    res: Response,
    result: Awaited<ReturnType<AuthService["login"]>>,
  ) {
    const { expiresAt, refresh, ...access } = result;
    res.cookie("cm_refresh", refresh, { ...this.cookie, expires: expiresAt });
    res.setHeader("Cache-Control", "no-store");
    return access;
  }
  @Post("register")
  @HttpCode(202)
  register(@Body() b: Registration) {
    return this.service.register(b.email, b.displayName.trim(), b.password);
  }
  @Post("login")
  @HttpCode(200)
  async login(
    @Body() b: Credentials,
    @Res({ passthrough: true }) res: Response,
  ) {
    return this.send(res, await this.service.login(b.email, b.password));
  }
  @Post("refresh")
  @HttpCode(200)
  @ApiHeader({ name: "X-CineMatch", required: true, example: "1" })
  async refresh(
    @Req() req: Request,
    @Res({ passthrough: true }) res: Response,
  ) {
    if (
      req.header("x-cinematch") !== "1" ||
      !this.env
        .getOrThrow<string[]>("ALLOWED_ORIGINS")
        .includes(req.headers.origin ?? "")
    )
      throw new ForbiddenException();
    const token = parse(req.headers.cookie ?? "").cm_refresh;
    if (!token || !/^[\w-]{43}$/.test(token)) throw new UnauthorizedException();
    return this.send(res, await this.service.rotate(token));
  }
  @Protected() @Get("me") me(@Actor() a: Principal) {
    return this.db.user.findUniqueOrThrow({
      where: { id: a.id },
      select: publicAccount,
    });
  }
  @Protected()
  @Post("logout")
  @HttpCode(204)
  async logout(
    @Actor() a: Principal,
    @Res({ passthrough: true }) res: Response,
  ) {
    await this.service.revoke(a.id, a.sid);
    res.clearCookie("cm_refresh", this.cookie);
  }
  @Protected()
  @Post("logout-all")
  @HttpCode(204)
  async logoutAll(
    @Actor() a: Principal,
    @Res({ passthrough: true }) res: Response,
  ) {
    await this.service.revoke(a.id);
    res.clearCookie("cm_refresh", this.cookie);
  }
  @Get("reset-availability")
  resetAvailability() {
    return { enabled: Boolean(this.env.get("DEV_MAIL_DIR")) };
  }
  @Post("forgot-password")
  @HttpCode(202)
  forgot(@Body() b: Email) {
    return this.service.requestReset(b.email);
  }
  @Post("reset-password")
  @HttpCode(204)
  reset(@Body() b: Reset) {
    return this.service.reset(b.token, b.newPassword);
  }
  @Protected()
  @Post("password")
  @HttpCode(204)
  async change(
    @Actor() a: Principal,
    @Body() b: Change,
    @Res({ passthrough: true }) res: Response,
  ) {
    await this.service.change(a.id, b.currentPassword, b.newPassword);
    res.clearCookie("cm_refresh", this.cookie);
  }
}
@Global()
@Module({
  imports: [
    DatabaseModule,
    JwtModule.registerAsync({
      inject: [ConfigService],
      useFactory: (c: ConfigService) => ({
        secret: c.getOrThrow<string>("JWT_SECRET"),
      }),
    }),
  ],
  controllers: [AuthController],
  providers: [AuthService, AccessGuard, DevelopmentMail],
  exports: [AccessGuard, JwtModule, AuthService, DatabaseModule],
})
export class AuthModule {}
