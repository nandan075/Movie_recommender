import {
  CanActivate,
  ExecutionContext,
  Injectable,
  UnauthorizedException,
  applyDecorators,
  createParamDecorator,
  UseGuards,
  SetMetadata,
} from "@nestjs/common";
import { ApiBearerAuth } from "@nestjs/swagger";
import { Reflector } from "@nestjs/core";
import { JwtService } from "@nestjs/jwt";
import { Role } from "@prisma/client";
import { Database } from "../database/database.module";
import type { Request } from "express";

export type Principal = { id: string; sid: string; role: Role };
type Authenticated = Request & { actor: Principal };
export const Actor = createParamDecorator(
  (_, ctx: ExecutionContext) =>
    ctx.switchToHttp().getRequest<Authenticated>().actor,
);
export const Protected = (...roles: Role[]) =>
  applyDecorators(
    ApiBearerAuth(),
    SetMetadata("roles", roles),
    UseGuards(AccessGuard),
  );
@Injectable()
export class AccessGuard implements CanActivate {
  constructor(
    private jwt: JwtService,
    private db: Database,
    private reflector: Reflector,
  ) {}
  async canActivate(ctx: ExecutionContext) {
    const req = ctx.switchToHttp().getRequest<Authenticated>();
    const token = req.headers.authorization?.match(/^Bearer ([\w.-]+)$/)?.[1];
    if (!token) throw new UnauthorizedException();
    let claims: { sub: string; sid: string };
    try {
      claims = this.jwt.verify(token, {
        algorithms: ["HS256"],
        audience: "cinematch-api",
        issuer: "cinematch",
      });
    } catch {
      throw new UnauthorizedException();
    }
    if (!claims.sub || !claims.sid) throw new UnauthorizedException();
    const session = await this.db.session.findFirst({
      where: {
        id: claims.sid,
        userId: claims.sub,
        revokedAt: null,
        expiresAt: { gt: new Date() },
        user: { status: "ACTIVE" },
      },
      select: { user: { select: { role: true } } },
    });
    if (!session) throw new UnauthorizedException();
    req.actor = { id: claims.sub, sid: claims.sid, role: session.user.role };
    const roles = this.reflector.getAllAndOverride<Role[]>("roles", [
      ctx.getHandler(),
      ctx.getClass(),
    ]);
    return !roles?.length || roles.includes(req.actor.role);
  }
}
