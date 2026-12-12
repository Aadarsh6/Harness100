
import asyncio
import json

from persistence.database import database_pool


async def main():

    async with database_pool(
        min_size=1,
        max_size=2
    ) as pool:

        # 1. Verify Python database connectivity

        database = await pool.fetchval(
            "SELECT current_database()"
        )

        assert database == "harness100"

        print("[PASS] PostgreSQL connection")

        # 2. Read our previously persisted record

        message = await pool.fetchval(
            """
            SELECT message
            FROM durability_test
            WHERE id = $1
            """,
            1
        )

        assert message == "Harness100 persistent state"

        print("[PASS] Existing persistent data retrieved")

        # 3. Verify transaction behaviour

        async with pool.acquire(timeout=5) as connection:

            await connection.execute(
                """
                CREATE TEMP TABLE transaction_test (
                    id INTEGER PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

            # Successful transaction

            async with connection.transaction():

                await connection.execute(
                    """
                    INSERT INTO transaction_test
                    VALUES ($1, $2)
                    """,
                    1,
                    "Committed"
                )

            count = await connection.fetchval(
                "SELECT COUNT(*) FROM transaction_test"
            )

            assert count == 1

            print("[PASS] Transaction commit")

            # Failed transaction

            try:

                async with connection.transaction():

                    await connection.execute(
                        """
                        INSERT INTO transaction_test
                        VALUES ($1, $2)
                        """,
                        2,
                        "Should be rolled back"
                    )

                    raise RuntimeError(
                        "Simulated checkpoint failure"
                    )

            except RuntimeError as error:

                assert str(error) == (
                    "Simulated checkpoint failure"
                )

            count = await connection.fetchval(
                "SELECT COUNT(*) FROM transaction_test"
            )

            assert count == 1

            print("[PASS] Transaction rollback")

            await connection.execute(
                "DROP TABLE transaction_test"
            )

        # 4. Verify bounded connection acquisition

        async with pool.acquire(timeout=5) as first:

            async with pool.acquire(timeout=5) as second:

                first_pid = await first.fetchval(
                    "SELECT pg_backend_pid()"
                )

                second_pid = await second.fetchval(
                    "SELECT pg_backend_pid()"
                )

                assert first_pid != second_pid

                try:

                    async with pool.acquire(timeout=0.5):

                        raise AssertionError(
                            "Connection limit exceeded"
                        )

                except TimeoutError:

                    print(
                        "[PASS] Connection limit respected"
                    )

        # 5. Verify pool remains usable

        async with pool.acquire(timeout=5) as connection:

            reused_pid = await connection.fetchval(
                "SELECT pg_backend_pid()"
            )

            assert reused_pid in {
                first_pid,
                second_pid
            }

        print("[PASS] Database connection reused")

        # 6. Pool metrics

        metrics = {
            "database": database,
            "pool_size": pool.get_size(),
            "idle_connections": pool.get_idle_size(),
            "max_connections": pool.get_max_size()
        }

        print("\n--- Database Pool Metrics ---")

        print(json.dumps(metrics, indent=4))

        assert pool.get_size() == 2
        assert pool.get_idle_size() == 2

    print("[PASS] Database pool closed")

    print("\n[TEST] Database infrastructure passed")


if __name__ == "__main__":

    asyncio.run(main())
