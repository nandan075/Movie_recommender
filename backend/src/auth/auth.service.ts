import {
  ConflictException,
  Injectable,
  UnauthorizedException,
  ServiceUnavailableException,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { JwtService } from "@nestjs/jwt";
import { Prisma } from "@prisma/client";
import { randomBytes, createHash, randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import * as argon from "argon2";
import { Database } from "../database/database.module";

const hash = (s: string) =>
  argon.hash(s, {
    type: argon.argon2id,
    memoryCost: 19456,
    timeCost: 2,
    parallelism: 1,
  });
const random = () => randomBytes(32).toString("base64url");
const digest = (s: string) => createHash("sha256").update(s).digest("hex");
const denied = () =>
  new UnauthorizedException("Invalid or expired credentials");
export const publicAccount = {
  id: true,
  displayName: true,
  email: true,
  role: true,
} as const;

@Injectable()
export class DevelopmentMail {
  constructor(private config: ConfigService) {}
  async send(email: string, token: string) {
    const dir = this.config.get<string>("DEV_MAIL_DIR");
    if (!dir) return;
    await mkdir(dir, { recursive: true, mode: 0o700 });
    await writeFile(
      join(dir, randomUUID() + ".json"),
      JSON.stringify({ email, token }),
      { mode: 0o600, flag: "wx" },
    );
  }
}

@Injectable()
export class AuthService {
  private dummy = hash(random());
  constructor(
    private db: Database,
    private jwt: JwtService,
    private config: ConfigService,
    private mail: DevelopmentMail,
  ) {}
  async register(email: string, displayName: string, password: string) {
    const passwordHash = await hash(password);
    try {
      await this.db.user.create({
        data: { email, displayName, passwordHash },
        select: { id: true },
      });
    } catch (e) {
      if (!(
        e instanceof Prisma.PrismaClientKnownRequestError && e.code === "P2002"
      ))
        throw e;
    }
    return { accepted: true };
  }
  private issue(sub: string, sid: string, refresh: string, expiresAt: Date) {
    const expiresIn = this.config.getOrThrow<number>("ACCESS_SECONDS");
    const accessToken = this.jwt.sign(
      { sub, sid },
      {
        algorithm: "HS256",
        expiresIn,
        issuer: "cinematch",
        audience: "cinematch-api",
        jwtid: randomUUID(),
      },
    );
    return { accessToken, refresh, expiresAt, expiresIn };
  }
  async login(email: string, password: string) {
    const user = await this.db.user.findUnique({ where: { email } });
    const ok = await argon.verify(
      user?.passwordHash.startsWith("$argon2id$")
        ? user.passwordHash
        : await this.dummy,
      password,
    );
    if (!ok || user?.status !== "ACTIVE") throw denied();
    const refresh = random();
    const session = await this.db.$transaction(async (tx) => {
      // Serialize login with password changes and deactivation.
      const valid = await tx.$queryRaw<
        { id: string }[]
      >`SELECT id FROM "User" WHERE id=${user.id}::uuid AND status='ACTIVE' AND "passwordHash"=${user.passwordHash} FOR UPDATE`;
      if (!valid.length) throw denied();
      return tx.session.create({
        data: {
          userId: user.id,
          tokenHash: digest(refresh),
          expiresAt: new Date(Date.now() + 30 * 86400000),
        },
      });
    });
    return this.issue(user.id, session.id, refresh, session.expiresAt);
  }
  async rotate(token: string) {
    const old = digest(token),
      refresh = random();
    const session = await this.db.$transaction(async (tx) => {
      const updated = await tx.session.updateManyAndReturn({
        where: {
          tokenHash: old,
          revokedAt: null,
          expiresAt: { gt: new Date() },
          user: { status: "ACTIVE" },
        },
        data: { tokenHash: digest(refresh) },
      });
      const row = updated[0];
      if (row) {
        await tx.spentToken.create({
          data: { sessionId: row.id, digest: old },
        });
        return row;
      }
      const replay = await tx.spentToken.findUnique({ where: { digest: old } });
      if (replay)
        await tx.session.updateMany({
          where: { id: replay.sessionId, revokedAt: null },
          data: { revokedAt: new Date() },
        });
      return null;
    });
    // Reject outside the transaction so reuse revocation commits.
    if (!session) throw denied();
    return this.issue(session.userId, session.id, refresh, session.expiresAt);
  }
  async revoke(userId: string, id?: string) {
    await this.db.session.updateMany({
      where: { userId, id, revokedAt: null },
      data: { revokedAt: new Date() },
    });
  }
  async requestReset(email: string) {
    if (!this.config.get("DEV_MAIL_DIR"))
      throw new ServiceUnavailableException("Reset delivery unavailable");
    const user = await this.db.user.findFirst({
      where: { email, status: "ACTIVE" },
      select: { id: true },
    });
    if (user) {
      const token = random();
      await this.db.passwordReset.create({
        data: {
          userId: user.id,
          digest: digest(token),
          expiresAt: new Date(Date.now() + 900000),
        },
      });
      await this.mail.send(email, token);
    }
    return { accepted: true };
  }
  async change(userId: string, current: string, next: string) {
    const user = await this.db.user.findUniqueOrThrow({
      where: { id: userId },
    });
    if (!(await argon.verify(user.passwordHash, current))) throw denied();
    return this.replace(userId, next, user.passwordHash);
  }
  async reset(token: string, next: string) {
    const code = digest(token);
    const row = await this.db.passwordReset.findUnique({
      where: { digest: code },
    });
    if (!row || row.expiresAt <= new Date()) throw denied();
    return this.replace(row.userId, next, undefined, code);
  }
  private async replace(
    userId: string,
    next: string,
    previous?: string,
    code?: string,
  ) {
    const passwordHash = await hash(next);
    await this.db.$transaction(async (tx) => {
      const changed = await tx.user.updateMany({
        where: { id: userId, status: "ACTIVE", passwordHash: previous },
        data: { passwordHash },
      });
      if (!changed.count) throw new ConflictException();
      if (
        code &&
        !(
          await tx.passwordReset.deleteMany({
            where: { userId, digest: code, expiresAt: { gt: new Date() } },
          })
        ).count
      )
        throw denied();
      await tx.passwordReset.deleteMany({ where: { userId } });
      await tx.session.updateMany({
        where: { userId, revokedAt: null },
        data: { revokedAt: new Date() },
      });
    });
  }
}
