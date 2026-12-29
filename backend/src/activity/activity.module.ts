import { Collections, CollectionsController, SharedLists } from "./collections";
import { IsUUID, IsIn, IsInt, Min, Max } from "class-validator";
import { Actor, Protected, Principal } from "../auth/access";
import { ApiProperty } from "@nestjs/swagger";
import { Module, Controller, Post, Body, HttpCode } from "@nestjs/common";
import { Activity } from "./activity";
import { RatingsController } from "./ratings";
class Signal {
  @ApiProperty() @IsUUID() eventKey!: string;
  @ApiProperty({ enum: ["VIEW", "CLICK"] }) @IsIn(["VIEW", "CLICK"]) type!:
    "VIEW" | "CLICK";
  @ApiProperty() @IsInt() @Min(0) @Max(2147483647) canonicalId!: number;
}
@Controller("interactions")
@Protected()
class InteractionController {
  constructor(private events: Activity) {}
  @Post()
  @HttpCode(200)
  record(@Actor() a: Principal, @Body() s: Signal) {
    return this.events.record(a.id, s.canonicalId, s.type, s.eventKey);
  }
}
@Module({
  providers: [Activity, Collections],
  controllers: [
    InteractionController,
    RatingsController,
    CollectionsController,
    SharedLists,
  ],
})
export class ActivityModule {}
