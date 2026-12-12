
import asyncio

from pathlib import Path

from persistence.database import database_pool


MIGRATIONS_DIR = (
    Path(__file__).parent / "migrations"
)


async def apply_migrations(pool):

    async with pool.acquire(timeout=5) as connection:

        # 1. Create migration tracking table

        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (

                version TEXT PRIMARY KEY,

                applied_at TIMESTAMPTZ
                    NOT NULL DEFAULT NOW()
            )
            """
        )

        # 2. Discover migration files

        migrations = sorted(
            MIGRATIONS_DIR.glob("*.sql")
        )

        # 3. Apply pending migrations

        for migration in migrations:

            version = migration.stem

            async with connection.transaction():

                already_applied = (
                    await connection.fetchval(
                        """
                        SELECT EXISTS (
                            SELECT 1
                            FROM schema_migrations
                            WHERE version = $1
                        )
                        """,
                        version
                    )
                )

                if already_applied:

                    print(f"[SKIP] {version}")

                    continue

                sql = migration.read_text(
                    encoding="utf-8"
                )

                await connection.execute(sql)

                await connection.execute(
                    """
                    INSERT INTO schema_migrations (
                        version
                    )
                    VALUES ($1)
                    """,
                    version
                )

            print(f"[APPLIED] {version}")

    print("\n[PASS] Database migrations complete")


async def main():

    async with database_pool() as pool:

        await apply_migrations(pool)


if __name__ == "__main__":

    asyncio.run(main())
