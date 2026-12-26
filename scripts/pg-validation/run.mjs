import { PGlite } from "@electric-sql/pglite";
import { pg_trgm } from "@electric-sql/pglite/contrib/pg_trgm";
import { vector } from "@electric-sql/pglite-pgvector";
import { PGLiteSocketServer } from "@electric-sql/pglite-socket";
import { spawn } from "node:child_process";
import { once } from "node:events";
for (const mode of ["fresh", "legacy"]) {
  const db = await PGlite.create({ extensions: { vector, pg_trgm } });
  const server = new PGLiteSocketServer({ db, port: 55479, host: "127.0.0.1", maxConnections: 8 });
  await server.start();
  try {
    const child = spawn(process.argv[2] || "python", ["scripts/postgres_smoke.py", mode],
      { stdio: "inherit", windowsHide: true, env: { ...process.env, PAPERQA_OFFLINE: "1" } });
    const [code] = await once(child, "exit");
    if (code !== 0) throw new Error("PostgreSQL smoke test failed");
  } finally {
    await server.stop();
    await db.close();
  }
}
