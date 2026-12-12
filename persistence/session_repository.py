
import json

from uuid import uuid4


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
