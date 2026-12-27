import {
  Controller,
  Get,
  Module,
  ServiceUnavailableException,
} from "@nestjs/common";
import { ApiOkResponse, ApiProperty } from "@nestjs/swagger";
import { Database, DatabaseModule } from "../database/database.module";
import { Errors } from "../common/http";
class Health {
  @ApiProperty({ enum: ["live", "ready"] }) status!: "live" | "ready";
}
@Controller("health")
class HealthController {
  constructor(private readonly db: Database) {}
  @Get("live")
  @ApiOkResponse({ type: Health })
  live(): Health {
    return { status: "live" };
  }
  @Get("ready")
  @ApiOkResponse({ type: Health })
  @Errors(503)
  async ready(): Promise<Health> {
    if (!(await this.db.available()))
      throw new ServiceUnavailableException(
        "Database unavailable or migrations pending",
      );
    return { status: "ready" };
  }
}
@Module({ imports: [DatabaseModule], controllers: [HealthController] })
export class HealthModule {}
