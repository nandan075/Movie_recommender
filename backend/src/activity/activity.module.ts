import { Collections, CollectionsController, SharedLists } from "./collections";
import { Module } from "@nestjs/common";
import { Activity } from "./activity";
import { RatingsController } from "./ratings";
@Module({
  providers: [Activity, Collections],
  controllers: [RatingsController, CollectionsController, SharedLists],
})
export class ActivityModule {}
