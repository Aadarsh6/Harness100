
import asyncio

from coordination.heartbeat import (
    run_with_lease,
    LeaseLostError
)

from gateway.async_failover import (
    AsyncSessionFailoverProvider
)

from gateway.pinned_provider import PinnedSessionProvider

from persistence.session_repository import (
    SessionConflictError
)

from runtime.persistent_harness import PersistentAsyncHarness


TERMINAL_STATES = {
    "completed",
    "failed",
    "cancelled"
}


class PersistentWorker:

    def __init__(
        self,
        worker_id,
        queue,
        lease_manager,
        repository,
        gateways,
        registry_factory,
        verifier=None,
        lease_ttl_ms=5000,
        heartbeat_interval=1.0,
        renew_timeout=0.75
    ):

        self.worker_id = worker_id
        self.queue = queue
        self.lease_manager = lease_manager
        self.repository = repository
        self.gateways = gateways

        self.registry_factory = registry_factory
        self.verifier = verifier

        self.lease_ttl_ms = lease_ttl_ms
        self.heartbeat_interval = heartbeat_interval
        self.renew_timeout = renew_timeout

    async def _confirm_ownership(self, lease):

        try:

            renewed = await asyncio.wait_for(
                self.lease_manager.renew(lease),
                timeout=self.renew_timeout
            )

        except Exception as error:

            raise LeaseLostError(
                "Ownership could not be confirmed"
            ) from error

        if not renewed:
            raise LeaseLostError("Lease ownership lost")

    def _create_provider(self, session):

        provider_name = session["provider_name"]

        if provider_name is None:

            return AsyncSessionFailoverProvider(
                self.gateways
            )

        return PinnedSessionProvider(
            provider_name=provider_name,
            gateway=self.gateways[provider_name]
        )

    async def _execute(self, job, lease):

        session = await self.repository.get_session(
            job.session_id
        )

        if session is None:
            raise RuntimeError("Session does not exist")

        # Duplicate delivery of a finished session

        if session["status"] in TERMINAL_STATES:

            print("[WORKER] Session already terminal")

            return

        # Do not take over unmanaged legacy executions

        if (
            session["status"] == "running"
            and session["fencing_token"] == 0
        ):
            raise SessionConflictError(
                "Legacy execution cannot be reclaimed"
            )

        provider = self._create_provider(session)

        # Confirm lease after reading the session snapshot

        await self._confirm_ownership(lease)

        # Atomically establish database ownership

        claimed = await self.repository.claim_execution(
            session_id=job.session_id,
            expected_version=session["version"]
        )

        print(
            f"[WORKER] {self.worker_id} acquired "
            f"fencing token {claimed['fencing_token']}"
        )

        # Confirm ownership again before executing

        await self._confirm_ownership(lease)

        harness = PersistentAsyncHarness(
            provider=provider,
            registry=self.registry_factory(),
            repository=self.repository
        )

        return await harness.run_claimed_session(
            claimed,
            verifier=self.verifier
        )

    async def process(self, job):

        # 1. Acquire Redis execution lease

        lease = await self.lease_manager.acquire(
            session_id=job.session_id,
            worker_id=self.worker_id,
            ttl_ms=self.lease_ttl_ms
        )

        if lease is None:

            print("[WORKER] Session already leased")

            return "busy"

        try:

            # 2. Execute under heartbeat supervision

            try:

                await run_with_lease(
                    self.lease_manager,
                    lease,
                    operation=lambda: self._execute(
                        job,
                        lease
                    ),
                    interval_seconds=self.heartbeat_interval,
                    renew_timeout=self.renew_timeout
                )

            except SessionConflictError:

                print("[WORKER] Ownership conflict")

                return "conflict"

            # 3. Independently verify durable final state

            stored = await self.repository.get_session(
                job.session_id
            )

            if (
                stored is None
                or stored["status"] not in TERMINAL_STATES
            ):
                raise RuntimeError(
                    "Cannot acknowledge unfinished session"
                )

            # 4. Acknowledge only after terminal commit

            await self.queue.acknowledge(
                job.message_id
            )

            print("[WORKER] Job acknowledged")

            return "acknowledged"

        finally:

            # 5. Ownership-safe release

            await self.lease_manager.release(lease)
