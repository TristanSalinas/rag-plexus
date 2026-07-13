// Postgres connection pool for the query tier. Reads DATABASE_URL from the
// environment (set to the `pg` service inside the compose network).
import pg from "pg";

let pool: pg.Pool | null = null;

export function getPool(): pg.Pool {
  if (!pool) {
    const connectionString = process.env.DATABASE_URL;
    if (!connectionString) {
      throw new Error("DATABASE_URL is not set");
    }
    pool = new pg.Pool({ connectionString, max: 4 });
  }
  return pool;
}
