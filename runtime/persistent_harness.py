from gateway.errors import ProviderError
from gateway.rate_limiter import estimate_request_tokens

from runtime.async_harness import AsyncHarness
from runtime.context_budget import build_research_context

from persistence.session_repository import SessionConflictError

from research.citations import validate_citations

import json

from research.source_policy import authorize_source_fetch


MAX_TOOL_CALLS_PER_RESPONSE = 4
MAX_TOOL_CALLS_PER_SESSION = 12


def check_tool_budget(messages, requested, step):

    # Allow a final text response even when
    # the tool budget has been exhausted.

    if requested == 0:

        return None

    used = sum(
        len(message.get("tool_calls") or [])
        for message in messages
        if message.get("role") == "assistant"
    )

    if requested > MAX_TOOL_CALLS_PER_RESPONSE:

        reason = "response_tool_limit"

    elif used + requested > MAX_TOOL_CALLS_PER_SESSION:

        reason = "session_tool_limit"

    else:

        return None

    return {
        "status": "tool_budget_exceeded",
        "output": None,
        "steps": step,
        "reason": reason,

        "previous_tool_calls": used,
        "requested_tool_calls": requested,

        "max_tool_calls_per_response": (
            MAX_TOOL_CALLS_PER_RESPONSE
        ),

        "max_tool_calls_per_session": (
            MAX_TOOL_CALLS_PER_SESSION
        )
    }


class PersistentAsyncHarness(AsyncHarness):

    def __init__(
        self,
        provider,
        registry,
        repository
    ):

        super().__init__(
            provider=provider,
            registry=registry
        )

        self.repository = repository

        self._used = False

    @staticmethod
    def _final_result(response, step, verifier):

        output = response.content

        if (
            response.finish_reason != "stop"
            or not output
        ):

            status = "incomplete"

        elif verifier is None:

            status = "finished"

        else:

            try:

                status = (
                    "verified"
                    if verifier(output)
                    else "verification_failed"
                )

            except Exception:

                status = "verification_error"

        return {
            "status": status,
            "output": output,
            "steps": step
        }

    async def run_session(
        self,
        session_id,
        expected_version=0,
        verifier=None
    ):

        if self._used:
            raise RuntimeError("Harness already used")

        if self.provider.active_provider is not None:
            raise RuntimeError(
                "Expected fresh session provider"
            )

        self._used = True

        session = await self.repository.start_session(
            session_id,
            expected_version
        )

        return await self._run_committed(
            session,
            verifier
        )

    async def resume_session(
        self,
        session_id,
        expected_version,
        verifier=None
    ):

        if self._used:
            raise RuntimeError("Harness already used")

        session = await self.repository.get_session(
            session_id
        )

        if (
            session is None
            or session["status"] != "running"
            or session["version"] != expected_version
        ):
            raise SessionConflictError(
                "Session cannot be resumed"
            )

        if (
            session["provider_name"]
            != self.provider.active_provider
        ):
            raise ValueError(
                "Recovered provider affinity mismatch"
            )

        self._used = True

        session = (
            await self.repository.reclaim_interrupted_session(
                session_id,
                expected_version
            )
        )

        print(
            "[RECOVERY] Resuming session:",
            session_id
        )

        print(
            "[RECOVERY] Completed steps:",
            session["completed_steps"]
        )

        return await self._run_committed(
            session,
            verifier
        )

    async def run_claimed_session(
        self,
        session,
        verifier=None
    ):

        if self._used:
            raise RuntimeError("Harness already used")

        if session["status"] != "running":
            raise ValueError("Session is not running")

        if session["fencing_token"] < 1:
            raise ValueError("Fenced ownership required")

        if (
            session["provider_name"]
            != self.provider.active_provider
        ):
            raise ValueError("Provider affinity mismatch")

        self._used = True

        return await self._run_committed(
            session,
            verifier
        )

    async def _run_committed(
        self,
        session,
        verifier
    ):

        session_id = session["session_id"]

        messages = session["messages"]

        version = session["version"]

        fencing_token = session["fencing_token"]

        max_steps = session["max_steps"]

        # 1. Agent execution loop

        for step in range(
            session["completed_steps"] + 1,
            max_steps + 1
        ):

            print(f"\n[PERSISTENT HARNESS] Step {step}")

            # 2. Prepare context and execute provider

            try:

                tools = self.registry.get_schemas()

                model_messages = messages

                if session.get("agent_type") == "research":

                    model_messages = build_research_context(
                        messages=messages,
                        tools=tools
                    )

                    if model_messages != messages:

                        print(
                            "[CONTEXT] Tokens before:",
                            estimate_request_tokens(
                                messages, tools
                            )
                        )

                        print(
                            "[CONTEXT] Tokens after:",
                            estimate_request_tokens(
                                model_messages, tools
                            )
                        )

                response = await self.provider.complete(
                    messages=model_messages,
                    tools=tools
                )

            except ProviderError as error:

                failed = await self.repository.fail_provider(
                    session_id=session_id,
                    expected_version=version,
                    completed_steps=step - 1,
                    error_code=error.code,
                    fencing_token=fencing_token
                )

                return failed["result"]

            # 3. Check the execution budget before
            # recording or executing requested tools.

            provider_name = self.provider.active_provider

            if provider_name is None:

                raise RuntimeError(
                    "Session provider is not pinned"
                )

            result = check_tool_budget(
                messages=messages,
                requested=len(response.tool_calls or []),
                step=step
            )

            if result is None:

                # Preserve original, uncompacted history.

                messages.append(response.to_message())

            # 4. Handle the model response

            if result is not None:

                print(
                    "[BUDGET] Rejected tool batch:",
                    result["reason"]
                )

            elif not response.tool_calls:

                result = self._final_result(
                    response,
                    step,
                    verifier
                )

                if (
                    session.get("agent_type") == "research"
                    and response.finish_reason == "stop"
                    and isinstance(result["output"], str)
                    and result["output"].strip()
                ):

                    result["citation_validation"] = (
                        validate_citations(
                            output=result["output"],
                            messages=messages
                        )
                    )

                    print(
                        "[CITATIONS]",
                        result["citation_validation"]["status"]
                    )

            else:

                # Execute complete tool-call batch

                for tool_call in response.tool_calls:
                
                    print(
                        "[LLM] Requested:",
                        tool_call.name
                    )

                    rejection = None

                    if tool_call.name == "fetch_source":
                    
                        rejection = authorize_source_fetch(
                            messages=messages,
                            arguments=tool_call.arguments
                        )

                    if rejection is not None:
                    
                        tool_result = json.dumps(rejection)

                        print(
                            "[SOURCE POLICY] Rejected:",
                            rejection["error"]
                        )

                    else:
                    
                        tool_result = await self._execute_tool(
                            tool_call.name,
                            tool_call.arguments
                        )

                    # Both rejected and executed calls must
                    # produce a corresponding tool message.

                    print("[TOOL] Result:", tool_result)

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result
                    })

                # Execution budget exhausted

                if step == max_steps:

                    result = {
                        "status": "max_steps_reached",
                        "output": None,
                        "steps": step
                    }

            # 5. Commit completed iteration

            checkpoint = await self.repository.save_checkpoint(
                session_id=session_id,
                expected_version=version,
                messages=messages,
                completed_steps=step,
                provider_name=provider_name,
                result=result,
                fencing_token=fencing_token
            )

            # Always use latest committed version

            version = checkpoint["version"]

            messages = checkpoint["messages"]

            print(
                f"[CHECKPOINT] "
                f"Step={step}, "
                f"Version={version}, "
                f"Status={checkpoint['status']}"
            )

            # 6. Return only after terminal commit

            if result is not None:

                return checkpoint["result"]

        raise RuntimeError(
            "Session ended without a terminal checkpoint"
        )