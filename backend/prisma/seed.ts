import { PrismaClient } from "@prisma/client";
const db = new PrismaClient();
async function seed() {
  if (process.env.NODE_ENV === "production")
    throw new Error("Development seed only");
  const result = await db.genre.createMany({
    data: ["action", "drama", "comedy"].map((name) => ({ name })),
    skipDuplicates: true,
  });
  console.log({ insertedGenres: result.count });
}
seed().finally(() => db.$disconnect());
