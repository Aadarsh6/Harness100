
import asyncio

from uuid import uuid4
from redis.exceptions import RedisError

from coordination.reconciler import QueueReconciler
from runtime.worker import PersistentWorker
from persistence.session_repository import SessionConflictError

class HarnessRuntime:

    def __init__(
        self,
        repository,
        queue,
        lease_manager,
        gateways,
        sandbox_pool,
        registry_factory,
        verifier=None,
        worker_count=2,
        reconcile_interval=5.0,
        profiles=None
    ):

        if type(worker_count) is not int or worker_count < 1:
            raise ValueError("Invalid worker count")

        self.repository = repository
        self.queue = queue
        self.lease_manager = lease_manager
        self.gateways = gateways

        self.sandbox_pool = sandbox_pool
        self.registry_factory = registry_factory
        self.verifier = verifier

        self.profiles = profiles

        self.worker_count = worker_count
        self.reconcile_interval = reconcile_interval

        self.instance_id = uuid4().hex[:12]

        self.reconciler = QueueReconciler(
            repository,
            queue
        )

        self.stop_event = asyncio.Event()

        self.workers = []
        self.tasks = []

        self.state = "created"

    async def start(self):

        if self.state != "created":
            raise RuntimeError("Runtime already started")

        await self.queue.initialize()

        for index in range(self.worker_count):

            worker = PersistentWorker(
                worker_id=(
                    f"{self.instance_id}-worker-{index + 1}"
                ),
                queue=self.queue,
                lease_manager=self.lease_manager,
                repository=self.repository,
                gateways=self.gateways,
                registry_factory=self.registry_factory,
                profiles=self.profiles,
                verifier=self.verifier
            )

            self.workers.append(worker)

            task = asyncio.create_task(
                worker.run_forever(self.stop_event)
            )

            self.tasks.append(task)

        reconciliation_task = asyncio.create_task(
            self.reconciler.run_forever(
                self.stop_event,
                interval_seconds=self.reconcile_interval
            )
        )

        self.tasks.append(reconciliation_task)

        self.state = "running"

        print(
            f"[RUNTIME] Started with "
            f"{self.worker_count} workers"
        )

    def list_profiles(self):

        if self.profiles is None:
            return []

        return [
            {
                "name": profile.name,
                "version": profile.version,
                "description": profile.description,
                "default_instructions": (
                    profile.default_instructions
                )
            }
            for profile in self.profiles.list_profiles()
        ]

    async def submit(
        self,
        task,
        instructions=None,
        max_steps=10,
        agent_type="calculator",
        agent_version=1
    ):

        if (
            not isinstance(agent_type, str)
            or not agent_type.strip()
        ):
            raise ValueError("Invalid agent type")

        if type(agent_version) is not int or agent_version < 1:
            raise ValueError("Invalid agent version")

        if self.profiles is not None:
        
            try:
            
                profile = self.profiles.get(
                    agent_type,
                    agent_version
                )

            except KeyError as error:
            
                raise ValueError(
                    f"Unknown agent profile: "
                    f"{agent_type} v{agent_version}"
                ) from error

            if instructions is None:
            
                instructions = profile.default_instructions

        else:
        
            if (agent_type, agent_version) != ("calculator", 1):
            
                raise ValueError(
                    "Legacy runtime supports only calculator v1"
                )

            if instructions is None:
            
                instructions = "Use available tools when needed."
        

        if (
            self.state != "running"
            or any(task.done() for task in self.tasks)
        ):
            raise RuntimeError("Runtime unavailable")

        # PostgreSQL is the source of truth

        session = await self.repository.create_session(
            task=task,
            instructions=instructions,
            max_steps=max_steps,
            agent_type=agent_type,
            agent_version=agent_version
        )

        session_id = session["session_id"]

        # Attempt immediate Redis publication

        try:

            await self.queue.publish_once(session_id)

            dispatch_status = "published"

        except RedisError:

            # Session is already durably committed.
            # Reconciliation can repair its delivery.

            dispatch_status = "publication_pending"

            print(
                "[RUNTIME] Session awaiting reconciliation:",
                session_id
            )

        return {
            "session_id": str(session_id),
            "status": session["status"],
            "dispatch_status": dispatch_status
        }

    async def get_session(self, session_id):

        return await self.repository.get_session(
            session_id
        )

    async def snapshot(self):

        return {
            "state": self.state,

            "configured_workers": self.worker_count,

            "running_workers": sum(
                not task.done()
                for task in self.tasks[:self.worker_count]
            ),

            "reconciler_running": (
                len(self.tasks) > self.worker_count
                and not self.tasks[-1].done()
            ),

            "queue": await self.queue.snapshot(),

            "sandbox": self.sandbox_pool.snapshot(),

            "gateways": {
                name: gateway.get_metrics()
                for name, gateway in self.gateways.items()
            }
        }

    async def list_sessions(
        self,
        session_status=None,
        limit=20,
        before_created_at=None,
        before_session_id=None
    ):

        return await self.repository.list_sessions(
            session_status=session_status,
            limit=limit,
            before_created_at=before_created_at,
            before_session_id=before_session_id
        )


    async def cancel_session(self, session_id):

        for _ in range(3):

            session = await self.repository.get_session(
                session_id
            )

            if session is None:
                return None

            # Repeated cancellation is safe

            if session["status"] == "cancelled":
                return session

            if session["status"] in {"completed", "failed"}:

                raise SessionConflictError(
                    "Session is already terminal"
                )

            try:

                return await self.repository.cancel_session(
                    session_id=session_id,
                    expected_version=session["version"]
                )

            except SessionConflictError:

                # A checkpoint may have changed the version.
                # Read the latest state and retry.
                continue

        raise SessionConflictError(
            "Session changed during cancellation"
        )

    async def close(self, timeout=15):

        if self.state == "closed":
            return

        self.state = "stopping"

        self.stop_event.set()

        if self.tasks:

            _, pending = await asyncio.wait(
                self.tasks,
                timeout=timeout
            )

            for task in pending:
                task.cancel()

            results = await asyncio.gather(
                *self.tasks,
                return_exceptions=True
            )

            for result in results:

                if isinstance(result, Exception):

                    print(
                        "[RUNTIME SHUTDOWN ERROR]",
                        type(result).__name__
                    )

        self.state = "closed"

        print("[RUNTIME] Stopped")
