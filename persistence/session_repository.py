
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
        max_steps=10,
        agent_type="calculator",
        agent_version=1
    ):

        if type(max_steps) is not int or max_steps < 1:
            raise ValueError(
                "max_steps must be a positive integer"
            )

        if (
            not isinstance(agent_type, str)
            or not agent_type.strip()
        ):
            raise ValueError("Invalid agent type")

        if (
            type(agent_version) is not int
            or agent_version < 1
        ):
            raise ValueError("Invalid agent version")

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
                    max_steps,
                    agent_type,
                    agent_version
                )
                VALUES (
                    $1, $2, $3, $4::jsonb,
                    $5, $6, $7
                )
                RETURNING *
                """,
                session_id,
                task,
                instructions,
                json.dumps(messages),
                max_steps,
                agent_type,
                agent_version
            )

        return self._decode_session(row)



    async def reclaim_interrupted_session(
        self,
        session_id,
        expected_version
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

                SET version = version + 1,
                    updated_at = NOW()

                WHERE session_id = $1
                AND version = $2
                AND fencing_token = 0
                AND status = 'running'
                AND completed_steps < max_steps

                RETURNING *
                """,
                session_id,
                expected_version
            )

        if row is None:

            raise SessionConflictError(
                "Interrupted session reclamation rejected"
            )

        return self._decode_session(row)


    async def list_sessions(
        self,
        session_status=None,
        limit=20,
        before_created_at=None,
        before_session_id=None
    ):

        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid page limit")

        if (
            (before_created_at is None)
            != (before_session_id is None)
        ):
            raise ValueError("Incomplete pagination cursor")

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            rows = await connection.fetch(
                """
                SELECT
                    session_id,
                    task,
                    status,
                    completed_steps,
                    max_steps,
                    provider_name,
                    version,
                    fencing_token,
                    created_at,
                    updated_at,
                    agent_type,
                    agent_version

                FROM sessions

                WHERE (
                    $1::text IS NULL
                    OR status = $1
                )

                AND (
                    $2::timestamptz IS NULL

                    OR (created_at, session_id)
                    < ($2::timestamptz, $3::uuid)
                )

                ORDER BY
                    created_at DESC,
                    session_id DESC

                LIMIT $4
                """,
                session_status,
                before_created_at,
                before_session_id,
                limit + 1
            )

        has_more = len(rows) > limit

        items = [
            dict(row)
            for row in rows[:limit]
        ]

        next_cursor = None

        if has_more:

            last = items[-1]

            next_cursor = {
                "created_at": last["created_at"],
                "session_id": last["session_id"]
            }

        return {
            "items": items,
            "has_more": has_more,
            "next_cursor": next_cursor
        }



    async def list_recoverable_session_ids(
        self,
        after=None,
        limit=100
    ):

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid batch limit")

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            rows = await connection.fetch(
                """
                SELECT session_id
                FROM sessions

                WHERE (
                    status = 'queued'
                    OR (
                        status = 'running'
                        AND fencing_token > 0
                    )
                )

                AND completed_steps < max_steps

                AND (
                    $1::uuid IS NULL
                    OR session_id > $1
                )

                ORDER BY session_id

                LIMIT $2
                """,
                after,
                limit
            )

        return [
            row["session_id"]
            for row in rows
        ]



    async def claim_execution(
        self,
        session_id,
        expected_version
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

                SET status = 'running',
                    fencing_token = fencing_token + 1,
                    version = version + 1,
                    updated_at = NOW()

                WHERE session_id = $1
                AND version = $2
                AND status IN ('queued', 'running')
                AND completed_steps < max_steps

                RETURNING *
                """,
                session_id,
                expected_version
            )

        if row is None:

            raise SessionConflictError(
                "Execution ownership claim rejected"
            )

        return self._decode_session(row)

    async def fail_execution_limit(
        self,
        session_id,
        expected_version,
        completed_steps,
        fencing_token,
        max_claims
    ):

        if (
            type(max_claims) is not int
            or max_claims < 1
            or type(fencing_token) is not int
            or fencing_token <= max_claims
        ):

            raise ValueError(
                "Execution claim limit not exceeded"
            )

        result = {
            "status": "execution_claim_limit_exceeded",
            "output": None,
            "steps": completed_steps,
            "error": "execution_claim_limit_exceeded",
            "fencing_token": fencing_token,
            "max_execution_claims": max_claims
        }

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            row = await connection.fetchrow(
                """
                UPDATE sessions

                SET status = 'failed',
                    result = $4::jsonb,
                    version = version + 1,
                    updated_at = NOW()

                WHERE session_id = $1
                AND version = $2
                AND completed_steps = $3
                AND fencing_token = $5
                AND status = 'running'

                RETURNING *
                """,
                session_id,
                expected_version,
                completed_steps,
                json.dumps(result),
                fencing_token
            )

        if row is None:

            raise SessionConflictError(
                "Execution limit update rejected"
            )

        return self._decode_session(row)


    async def fail_provider(
        self,
        session_id,
        expected_version,
        completed_steps,
        error_code,
        fencing_token=0
    ):

        result = {
            "status": "provider_error",
            "output": None,
            "steps": completed_steps + 1,
            "error": error_code
        }

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            row = await connection.fetchrow(
                """
                UPDATE sessions

                SET status = 'failed',
                    result = $4::jsonb,
                    version = version + 1,
                    updated_at = NOW()

                WHERE session_id = $1
                AND version = $2
                AND completed_steps = $3
                AND fencing_token = $5
                AND status = 'running'
                AND completed_steps < max_steps

                RETURNING *
                """,
                session_id,
                expected_version,
                completed_steps,
                json.dumps(result),
                fencing_token
            )

        if row is None:

            raise SessionConflictError(
                "Provider failure update rejected"
            )

        return self._decode_session(row)


    async def save_checkpoint(
        self,
        session_id,
        expected_version,
        messages,
        completed_steps,
        provider_name,
        result=None,
        fencing_token=0
    ):

        # 1. Validate checkpoint data

        if type(fencing_token) is not int or fencing_token < 0:
            raise ValueError("Invalid fencing token")

        if (
            type(expected_version) is not int
            or expected_version < 0
        ):
            raise ValueError("Invalid session version")

        if (
            type(completed_steps) is not int
            or completed_steps < 1
        ):
            raise ValueError("Invalid completed step count")

        if (
            not isinstance(messages, list)
            or not messages
            or not all(
                isinstance(message, dict)
                for message in messages
            )
        ):
            raise ValueError("Invalid message history")

        if (
            not isinstance(provider_name, str)
            or not provider_name.strip()
        ):
            raise ValueError("Invalid provider name")

        target_status = "running"

        # 2. Handle terminal checkpoints

        if result is not None:

            if not isinstance(result, dict):
                raise ValueError("Invalid final result")

            if result.get("steps") != completed_steps:
                raise ValueError("Result step mismatch")

            outcome = result.get("status")

            if outcome in (
                "verified",
                "finished",
                "verification_failed",
                "verification_error"
            ):
                target_status = "completed"

            elif outcome in (
                "incomplete",
                "max_steps_reached",
                "tool_budget_exceeded"
            ):
                target_status = "failed"

            else:

                raise ValueError("Invalid terminal outcome")

        # 3. Serialize checkpoint data

        messages_json = json.dumps(
            messages,
            allow_nan=False
        )

        result_json = (
            json.dumps(result, allow_nan=False)
            if result is not None
            else None
        )

        # 4. Atomically commit checkpoint

        async with self.pool.acquire(
            timeout=5
        ) as connection:

            row = await connection.fetchrow(
                """
                UPDATE sessions

                SET messages = $3::jsonb,
                    completed_steps = $4,
                    provider_name = $5,
                    status = $6,
                    result = $7::jsonb,
                    version = version + 1,
                    updated_at = NOW()

                WHERE session_id = $1
                AND version = $2
                AND status = 'running'
                AND completed_steps = $4::integer - 1
                AND completed_steps < max_steps
                AND ($6 <> 'running' OR $4::integer < max_steps)
                AND (
                    provider_name IS NULL
                    OR provider_name = $5
                )
                AND fencing_token = $8

                RETURNING *
                """,
                session_id,
                expected_version,
                messages_json,
                completed_steps,
                provider_name,
                target_status,
                result_json,
                fencing_token
            )

        if row is None:

            raise SessionConflictError(
                f"Checkpoint rejected for session "
                f"{session_id}: stale version, "
                "invalid state, step conflict, "
                "exhausted budget or provider mismatch"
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
