
from dataclasses import dataclass
from uuid import UUID

from redis.exceptions import ResponseError


@dataclass(frozen=True)
class Job:

    message_id: str
    session_id: UUID


@dataclass
class ReclaimBatch:

    next_cursor: str
    jobs: list[Job]
    deleted_ids: list[str]


PUBLISH_ONCE_SCRIPT = """
local existing = redis.call(
    "HGET", KEYS[2], ARGV[1]
)

if existing then

    local entries = redis.call(
        "XRANGE", KEYS[1], existing, existing
    )

    if #entries > 0 then

        local fields = entries[1][2]

        for i = 1, #fields, 2 do

            if fields[i] == "session_id"
                and fields[i + 1] == ARGV[1] then

                return {existing, 0}

            end

        end

    end

end

local message_id = redis.call(
    "XADD",
    KEYS[1],
    "*",
    "session_id",
    ARGV[1]
)

redis.call(
    "HSET",
    KEYS[2],
    ARGV[1],
    message_id
)

return {message_id, 1}
"""



class RedisJobQueue:

    def __init__(
        self,
        client,
        stream="harness100:jobs",
        group="harness-workers"
    ):

        self.client = client
        self.stream = stream
        self.group = group
        self.index_key = f"{self.stream}:index"

    async def initialize(self):

        try:

            await self.client.xgroup_create(
                name=self.stream,
                groupname=self.group,
                id="0-0",
                mkstream=True
            )

        except ResponseError as error:

            if not str(error).startswith("BUSYGROUP"):
                raise

    @staticmethod
    def _decode_job(message_id, fields):

        return Job(
            message_id=message_id,
            session_id=UUID(fields["session_id"])
        )

    async def publish(self, session_id):

        session_id = UUID(str(session_id))

        return await self.client.xadd(
            self.stream,
            {
                "session_id": str(session_id)
            }
        )


    async def publish_once(self, session_id):

        session_id = UUID(str(session_id))

        message_id, created = await self.client.eval(
            PUBLISH_ONCE_SCRIPT,
            2,
            self.stream,
            self.index_key,
            str(session_id)
        )

        return message_id, bool(created)



    async def receive(
        self,
        consumer,
        count=1,
        block_ms=1000
    ):

        if count < 1:
            raise ValueError("count must be positive")

        if not 0 <= block_ms <= 3000:
            raise ValueError("Invalid block duration")

        response = await self.client.xreadgroup(
            groupname=self.group,
            consumername=consumer,
            streams={self.stream: ">"},
            count=count,
            block=block_ms or None
        )

        return [
            self._decode_job(message_id, fields)

            for _, messages in response

            for message_id, fields in messages
        ]

    async def acknowledge(self, message_id):

        acknowledged = await self.client.xack(
            self.stream,
            self.group,
            message_id
        )

        return acknowledged == 1

    async def reclaim(
        self,
        consumer,
        min_idle_ms,
        cursor="0-0",
        count=1
    ):

        if min_idle_ms < 1:
            raise ValueError("Invalid idle threshold")

        if count < 1:
            raise ValueError("count must be positive")

        next_cursor, messages, deleted = (
            await self.client.xautoclaim(
                name=self.stream,
                groupname=self.group,
                consumername=consumer,
                min_idle_time=min_idle_ms,
                start_id=cursor,
                count=count
            )
        )

        return ReclaimBatch(
            next_cursor=next_cursor,

            jobs=[
                self._decode_job(message_id, fields)
                for message_id, fields in messages
            ],

            deleted_ids=deleted
        )

    async def snapshot(self):

        pending = await self.client.xpending(
            self.stream,
            self.group
        )

        return {
            "stream": self.stream,
            "group": self.group,
            "stream_length": await self.client.xlen(
                self.stream
            ),
            "pending_jobs": pending["pending"],
            "consumers": pending["consumers"]
        }
