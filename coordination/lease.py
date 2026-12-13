
from dataclasses import dataclass
from uuid import UUID, uuid4


RENEW_SCRIPT = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("PEXPIRE", KEYS[1], ARGV[2])
end

return 0
"""


RELEASE_SCRIPT = """
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
end

return 0
"""


@dataclass(frozen=True)
class Lease:

    session_id: UUID
    worker_id: str
    token: str
    ttl_ms: int


class RedisLeaseManager:

    def __init__(
        self,
        client,
        prefix="harness100:lease"
    ):

        self.client = client
        self.prefix = prefix

    def key(self, session_id):

        return f"{self.prefix}:{session_id}"

    async def acquire(
        self,
        session_id,
        worker_id,
        ttl_ms=5000
    ):

        session_id = UUID(str(session_id))

        if not isinstance(worker_id, str) or not worker_id.strip():
            raise ValueError("Worker ID required")

        if type(ttl_ms) is not int or ttl_ms < 1:
            raise ValueError("Invalid lease TTL")

        token = f"{worker_id}:{uuid4().hex}"

        acquired = await self.client.set(
            self.key(session_id),
            token,
            nx=True,
            px=ttl_ms
        )

        if not acquired:
            return None

        return Lease(
            session_id=session_id,
            worker_id=worker_id,
            token=token,
            ttl_ms=ttl_ms
        )

    async def renew(self, lease):

        result = await self.client.eval(
            RENEW_SCRIPT,
            1,
            self.key(lease.session_id),
            lease.token,
            lease.ttl_ms
        )

        return result == 1

    async def release(self, lease):

        result = await self.client.eval(
            RELEASE_SCRIPT,
            1,
            self.key(lease.session_id),
            lease.token
        )

        return result == 1

    async def is_owner(self, lease):

        token = await self.client.get(
            self.key(lease.session_id)
        )

        return token == lease.token

    async def remaining_ms(self, session_id):

        return await self.client.pttl(
            self.key(session_id)
        )
