import asyncio
import traceback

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

MAX_EXECUTION_CLAIMS = 4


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
        renew_timeout=0.75,
        profiles=None
    ):

        self.worker_id = worker_id
        self.queue = queue
        self.lease_manager = lease_manager
        self.repository = repository
        self.gateways = gateways

        self.registry_factory = registry_factory

        self.profiles = profiles

        if profiles is None and registry_factory is None:
            raise ValueError(
                "A profile registry or tool factory is required"
            )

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

    def _create_registry(self, session):

        if self.profiles is not None:

            profile = self.profiles.get(
                session["agent_type"],
                session["agent_version"]
            )

            return profile.create_registry()

        # Backward compatibility for existing benchmarks

        agent_type = session.get("agent_type", "calculator")
        agent_version = session.get("agent_version", 1)

        if (agent_type, agent_version) != ("calculator", 1):

            raise ValueError(
                "Legacy factory supports only calculator v1"
            )

        return self.registry_factory()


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

            print(
                "[WORKER] Orphaned job detected:",
                job.session_id
            )

            return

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

        if (
            claimed["fencing_token"]
            > MAX_EXECUTION_CLAIMS
        ):

            print(
                "[WORKER] Execution claim limit exceeded:",
                job.session_id
            )

            failed = await self.repository.fail_execution_limit(
                session_id=job.session_id,
                expected_version=claimed["version"],
                completed_steps=claimed["completed_steps"],
                fencing_token=claimed["fencing_token"],
                max_claims=MAX_EXECUTION_CLAIMS
            )

            return failed["result"]

        provider = self._create_provider(claimed)

        registry = self._create_registry(claimed)

        harness = PersistentAsyncHarness(
            provider=provider,
            registry=registry,
            repository=self.repository
        )

        return await self._run_cancellable(
            harness,
            claimed
        )


    async def run_forever(
        self,
        stop_event,
        reclaim_idle_ms=2000,
        poll_interval=0.2,
        error_backoff=1.0
    ):

        if (
            reclaim_idle_ms < 1
            or poll_interval <= 0
            or error_backoff <= 0
        ):
            raise ValueError("Invalid worker configuration")

        await self.queue.initialize()

        cursor = "0-0"

        print(f"[WORKER] {self.worker_id} started")

        async def pause(seconds):

            try:

                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=seconds
                )

            except TimeoutError:
                pass

        try:

            while not stop_event.is_set():

                try:

                    # 1. Scan unfinished jobs

                    batch = await self.queue.reclaim(
                        consumer=self.worker_id,
                        min_idle_ms=reclaim_idle_ms,
                        cursor=cursor,
                        count=1
                    )

                    cursor = batch.next_cursor

                    if batch.deleted_ids:

                        print(
                            "[WORKER] Missing stream entries:",
                            batch.deleted_ids
                        )

                    for job in batch.jobs:

                        if stop_event.is_set():
                            break

                        print(
                            "[WORKER] Reclaimed job:",
                            job.message_id
                        )

                        await self.process(job)

                    if stop_event.is_set():
                        break

                    # 2. Receive new jobs

                    jobs = await self.queue.receive(
                        consumer=self.worker_id,
                        count=1,
                        block_ms=500
                    )

                    for job in jobs:

                        if stop_event.is_set():
                            break

                        print(
                            "[WORKER] Received new job:",
                            job.message_id
                        )

                        await self.process(job)

                    # Prevent excessive polling

                    await pause(poll_interval)

                except LeaseLostError as error:
                
                    cause = error.__cause__
                
                    print(
                        f"[WORKER] Lease lost: "
                        f"worker={self.worker_id}, "
                        f"reason={error}, "
                        f"cause={type(cause).__name__ if cause else 'none'}"
                    )
                
                    await pause(error_backoff)

                except Exception as error:

                    print(
                        "[WORKER ERROR]",
                        type(error).__name__
                    )
                    traceback.print_exc()

                    await pause(error_backoff)

        finally:

            print(f"[WORKER] {self.worker_id} stopped")


    async def _run_cancellable(self, harness, claimed):

        async def monitor():

            while True:

                stored = await self.repository.get_session(
                    claimed["session_id"]
                )

                if stored is None:

                    raise SessionConflictError(
                        "Session no longer exists"
                    )

                if stored["status"] == "cancelled":

                    print("[WORKER] Cancellation detected")

                    return

                if (
                    stored["fencing_token"]
                    != claimed["fencing_token"]
                ):

                    raise SessionConflictError(
                        "Execution ownership changed"
                    )

                await asyncio.sleep(0.5)

        execution_task = asyncio.create_task(
            harness.run_claimed_session(
                claimed,
                verifier=self.verifier
            )
        )

        monitor_task = asyncio.create_task(
            monitor()
        )

        try:

            done, _ = await asyncio.wait(
                {execution_task, monitor_task},
                return_when=asyncio.FIRST_COMPLETED
            )

            if monitor_task in done:

                await monitor_task

                return None

            return await execution_task

        finally:

            for task in (
                execution_task,
                monitor_task
            ):

                if not task.done():
                    task.cancel()

            await asyncio.gather(
                execution_task,
                monitor_task,
                return_exceptions=True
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

                stored = await self.repository.get_session(
                    job.session_id
                )

                if (
                    stored is None
                    or stored["status"] not in TERMINAL_STATES
                ):

                    print("[WORKER] Ownership conflict")

                    return "conflict"

                print("[WORKER] Session already terminal")

            # 3. Independently verify durable final state

            stored = await self.repository.get_session(
                job.session_id
            )

            if stored is None:

                # Confirm ownership before acknowledging
                # an orphaned job.

                await self._confirm_ownership(lease)

                print(
                    "[WORKER] Acknowledging orphaned job:",
                    job.message_id
                )

            elif stored["status"] not in TERMINAL_STATES:

                raise RuntimeError(
                    "Cannot acknowledge unfinished session"
                )

            # 4. Acknowledge terminal or orphaned job

            await self.queue.acknowledge(
                job.message_id
            )

            print("[WORKER] Job acknowledged")

            return "acknowledged"

        finally:

            # 5. Ownership-safe release

            await self.lease_manager.release(lease)
