
import json

from uuid import uuid4

class SessionConflictError(Exception):
    pass

class SessionRepository:

    def __init__(self, pool):

        self.pool = pool

    @staticmethod
    def _decode_session(row):

        if row is None:
            return None

        session = dict(row)

        session["messages"] = json.loads(
            session["messages"]
        )

        if session["result"] is not None:

            session["result"] = json.loads(
                session["result"]
            )

        return session

    async def create_session(
        self,
        task,
        instructions,
        max_steps=10
    ):

        if type(max_steps) is not int or max_steps < 1:

            raise ValueError(
                "max_steps must be a positive integer"
            )

        session_id = uuid4()

        messages = [
            {
                "role": "system",
                "content": instructions
            },
            {
                "role": "user",
                "content": task
            }
        ]

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            row = await connection.fetchrow(
                """
                INSERT INTO sessions (
                    session_id,
                    task,
                    instructions,
                    messages,
                    max_steps
                )
                VALUES ($1, $2, $3, $4::jsonb, $5)
                RETURNING *
                """,
                session_id,
                task,
                instructions,
                json.dumps(messages),
                max_steps
            )

        return self._decode_session(row)

    
    async def _transition(
        self,
        session_id,
        expected_version,
        allowed_from,
        target_status
    ):

        if (
            type(expected_version) is not int
            or expected_version < 0
        ):

            raise ValueError("Invalid session version")

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            row = await connection.fetchrow(
                """
                UPDATE sessions

                SET status = $4,
                    version = version + 1,
                    updated_at = NOW()

                WHERE session_id = $1
                AND version = $2
                AND status = ANY($3::text[])

                RETURNING *
                """,
                session_id,
                expected_version,
                allowed_from,
                target_status
            )

        if row is None:

            raise SessionConflictError(
                f"Cannot transition session {session_id} "
                f"to {target_status}: "
                "missing session, stale version "
                "or invalid state"
            )

        return self._decode_session(row)

    async def start_session(
        self,
        session_id,
        expected_version
    ):

        return await self._transition(
            session_id=session_id,
            expected_version=expected_version,
            allowed_from=["queued"],
            target_status="running"
        )

    async def cancel_session(
        self,
        session_id,
        expected_version
    ):

        return await self._transition(
            session_id=session_id,
            expected_version=expected_version,
            allowed_from=["queued", "running"],
            target_status="cancelled"
        )


    async def get_session(self, session_id):

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            row = await connection.fetchrow(
                """
                SELECT *
                FROM sessions
                WHERE session_id = $1
                """,
                session_id
            )

        return self._decode_session(row)
