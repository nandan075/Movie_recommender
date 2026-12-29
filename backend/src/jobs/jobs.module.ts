import {
  Controller,
  Get,
  Post,
  Param,
  Module,
  Injectable,
  Logger,
  OnModuleInit,
  OnModuleDestroy,
  NotFoundException,
  ServiceUnavailableException,
  ConflictException,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { Queue, Worker, Job } from "bullmq";
import { Database } from "../database/database.module";
import { Protected } from "../auth/access";

const name = "cinematch-maintenance";
const options = {
  attempts: 3,
  backoff: { type: "exponential", delay: 500 },
  removeOnComplete: 100,
  removeOnFail: 100,
};
@Injectable()
export class Maintenance implements OnModuleInit, OnModuleDestroy {
  private queue: Queue;
  private worker?: Worker;
  private timer?: NodeJS.Timeout;
  readonly metrics = {
    completed: 0,
    failed: 0,
    lastMs: 0,
    connectionErrors: 0,
  };
  constructor(
    private db: Database,
    private config: ConfigService,
  ) {
    const connection = {
      url: config.getOrThrow<string>("REDIS_URL"),
      maxRetriesPerRequest: 1,
      connectTimeout: 800,
      commandTimeout: 1500,
    };
    this.queue = new Queue(name, { connection, defaultJobOptions: options });
    this.queue.on("error", () => {
      this.metrics.connectionErrors++;
    });
  }
  onModuleInit() {
    if (this.config.get("WORKER_ENABLED") !== "true") return;
    this.worker = new Worker(name, (job) => this.clean(job), {
      connection: {
        url: this.config.getOrThrow<string>("REDIS_URL"),
        maxRetriesPerRequest: null,
      },
      concurrency: this.config.getOrThrow<number>("JOB_CONCURRENCY"),
    });
    this.worker.on("error", () => {
      this.metrics.connectionErrors++;
    });
    this.worker.on("completed", (job) => {
      this.metrics.completed++;
      this.metrics.lastMs = Date.now() - (job.processedOn ?? Date.now());
      Logger.log(
        { job: job.id, durationMs: this.metrics.lastMs },
        "Maintenance",
      );
    });
    this.worker.on("failed", (job) => {
      this.metrics.failed++;
      Logger.warn({ job: job?.id, attempt: job?.attemptsMade }, "Maintenance");
    });
    if (this.config.get("NODE_ENV") !== "test") {
      const schedule = () => {
        void this.enqueue().catch(() =>
          Logger.warn("Maintenance scheduling unavailable", "Maintenance"),
        );
      };
      schedule();
      this.timer = setInterval(schedule, 900000);
      this.timer.unref();
    }
  }
  async clean(job: Job) {
    if (job.name !== "cleanup") throw new Error("Unknown maintenance job");
    const now = new Date();
    const sessions = await this.db.session.findMany({
      where: { expiresAt: { lt: now } },
      take: 250,
      select: { id: true },
      orderBy: { expiresAt: "asc" },
    });
    const resets = await this.db.passwordReset.findMany({
      where: { expiresAt: { lt: now } },
      take: 250,
      select: { digest: true },
      orderBy: { expiresAt: "asc" },
    });
    const [a, b] = await this.db.$transaction([
      this.db.session.deleteMany({
        where: {
          id: { in: sessions.map((s) => s.id) },
          expiresAt: { lt: now },
        },
      }),
      this.db.passwordReset.deleteMany({
        where: {
          digest: { in: resets.map((r) => r.digest) },
          expiresAt: { lt: now },
        },
      }),
    ]);
    return { sessions: a.count, resets: b.count };
  }
  async enqueue(bucket = String(Math.floor(Date.now() / 900000))) {
    if (!this.queue.closing) {
      const job = await this.queue.add(
        "cleanup",
        {},
        { jobId: "cleanup-" + bucket },
      );
      return { id: job.id };
    }
    throw new ServiceUnavailableException();
  }
  async inspect() {
    const failed = await this.queue.getFailed(0, 19);
    return {
      counts: await this.queue.getJobCounts(
        "waiting",
        "active",
        "completed",
        "delayed",
        "failed",
      ),
      failed: failed.map((j) => ({
        id: j.id,
        attempts: j.attemptsMade,
        time: j.timestamp,
      })),
      metrics: this.metrics,
    };
  }
  async retry(id: string) {
    if (!/^cleanup-[\w-]{1,60}$/.test(id)) throw new NotFoundException();
    const job = await this.queue.getJob(id);
    if (!job) throw new NotFoundException();
    if (!(await job.isFailed())) throw new ConflictException();
    await job.retry();
    return { id };
  }
  async onModuleDestroy() {
    clearInterval(this.timer);
    await this.worker?.close();
    await this.queue.close();
  }
}
@Protected("ADMIN")
@Controller("admin/jobs")
class JobAdmin {
  constructor(private service: Maintenance) {}
  @Get() list() {
    return this.service.inspect();
  }
  @Post("cleanup") start() {
    return this.service.enqueue();
  }
  @Post(":id/retry") retry(@Param("id") id: string) {
    return this.service.retry(id);
  }
}
@Module({
  providers: [Maintenance],
  controllers: [JobAdmin],
  exports: [Maintenance],
})
export class QueueModule {}
