import { Module } from "@nestjs/common";
import { Activity } from "./activity";
import { RatingsController } from "./ratings";
@Module({ providers: [Activity], controllers: [RatingsController] })
export class ActivityModule {}
