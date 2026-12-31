"""Foundry Invocations entry point for the isolated Dev marker pilot."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from azure.ai.agentserver.invocations import InvocationAgentServerHost
from azure.identity import ManagedIdentityCredential
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse

from agent_harness.adapters.foundry.request_identity import FoundryIngressIdentity
from agent_harness.adapters.storage.cosmos_rest import CosmosRestBackend
from agent_harness.adapters.storage.cosmos_stores import (
    CosmosApprovalProvider,
    CosmosArtifactStore,
    CosmosAuditSink,
    CosmosCheckpointStore,
    CosmosIdempotencyLedger,
    CosmosProposalStore,
    CosmosRunStateStore,
    DocumentBackend,
    DocumentConflict,
)
from agent_harness.app.action_lifecycle import ActionLifecycle
from agent_harness.core.configuration import load_harness_config
from agent_harness.core.contracts import Tool
from agent_harness.core.errors import (
    ActionLifecycleError,
    ActionOutcomeUnknownError,
    AuthorizationError,
    ConfigurationError,
    HarnessError,
    StorageError,
)
from agent_harness.core.registry import Registry
from agent_harness.core.types import (
    ApprovalDecision,
    RequestContext,
    ToolCall,
    ToolDefinition,
    ToolResult,
    ToolRiskTier,
)

_LOGGER = logging.getLogger(__name__)
_SCHEMA = Path("config/schema/v1")
_MAX_BODY_BYTES = 4096


class _Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Propose(_Command):
    operation: Literal["propose"]


class _Decide(_Command):
    operation: Literal["decide"]
    approval_id: Annotated[str, Field(pattern=r"^approval-[a-f0-9]{32}$")]
    proposal_digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    decision: Literal["approved", "denied"]


class _Resume(_Command):
    operation: Literal["resume"]
    checkpoint_id: Annotated[str, Field(pattern=r"^checkpoint-[a-f0-9]{32}$")]


_COMMAND: TypeAdapter[_Propose | _Decide | _Resume] = TypeAdapter(
    Annotated[_Propose | _Decide | _Resume, Field(discriminator="operation")]
)


class _MarkerTool:
    definition = ToolDefinition(
        name="create_dev_marker",
        description="Create one removable marker in the dedicated Dev pilot container",
        input_schema={"type": "object", "maxProperties": 0},
        risk_tier=ToolRiskTier.ACT,
    )

    def __init__(self, backend: DocumentBackend) -> None:
        self._backend = backend

    async def invoke(
        self, *, context: RequestContext, call: ToolCall, idempotency_key: str | None = None
    ) -> ToolResult:
        if idempotency_key is None:
            raise ConfigurationError("The Dev marker requires a lifecycle idempotency key")
        tenant = context.identity.tenant_scope
        try:
            await self._backend.create(
                tenant, {"id": idempotency_key, "tenantScope": tenant, "kind": "dev-marker"}
            )
        except (StorageError, DocumentConflict) as error:
            raise ActionOutcomeUnknownError("Dev marker creation could not be confirmed") from error
        return ToolResult(call_id=call.call_id, value={"marker_id": idempotency_key})


def _reject(status: int, code: str) -> JSONResponse:
    _LOGGER.warning("Action invocation rejected: %s", code)
    return JSONResponse({"error": code}, status_code=status)


def build_action_host(
    *,
    identity: FoundryIngressIdentity,
    approver_subjects: frozenset[str],
    state: DocumentBackend,
    audit: DocumentBackend,
    markers: DocumentBackend,
    proposal_only: bool = False,
) -> InvocationAgentServerHost:
    """Compose the same action host against Azure or the local test document backends."""
    if proposal_only and approver_subjects:
        raise ConfigurationError("Proposal-only mode cannot have enrolled approvers")
    if (not proposal_only and not approver_subjects) or any(
        not re.fullmatch(r"foundry-[a-f0-9]{64}", subject) for subject in approver_subjects
    ):
        raise ConfigurationError("A valid HARNESS_ACTION_APPROVER_SUBJECTS allowlist is required")
    config = load_harness_config(
        Path("config/profiles/action-agent.yaml"), _SCHEMA / "harness.schema.json"
    )
    marker = _MarkerTool(markers)
    tools = Registry[Tool]("tool")
    tools.register(marker.definition.name, marker)
    approvals = CosmosApprovalProvider(state)
    checkpoints = CosmosCheckpointStore(state)
    audit_sink = CosmosAuditSink(audit, _SCHEMA / "run-event.schema.json")
    review_window = timedelta(minutes=15)
    lifecycle = ActionLifecycle(
        config=config,
        tools=tools,
        artifacts=CosmosArtifactStore(state),
        proposals=CosmosProposalStore(state),
        checkpoints=checkpoints,
        approvals=approvals,
        run_states=CosmosRunStateStore(state),
        idempotency=CosmosIdempotencyLedger(state),
        audit_sink=audit_sink,
        approval_ttl=review_window,
    )
    host = InvocationAgentServerHost(configure_observability=None, access_log=None)

    @host.invoke_handler
    async def invoke(request: Request) -> JSONResponse:
        try:
            caller = await identity(request)
            body = bytearray()
            async with asyncio.timeout(10):
                async for chunk in request.stream():
                    if len(chunk) > _MAX_BODY_BYTES - len(body):
                        return _reject(413, "request_too_large")
                    body.extend(chunk)
            command = _COMMAND.validate_json(body)
            if proposal_only and not isinstance(command, _Propose):
                return _reject(403, "action_disabled_in_proposal_only_mode")
            if isinstance(command, _Propose):
                run = uuid4().hex
                context = RequestContext(
                    identity=caller,
                    run_id=f"run-{run}",
                    correlation_id=f"correlation-{run}",
                    trace_id=run,
                    deadline=datetime.now(UTC) + review_window,
                )
                pending = await lifecycle.propose(
                    authenticated_identity=caller,
                    context=context,
                    call=ToolCall(f"call-{run}", marker.definition.name, {}),
                )
                return JSONResponse(
                    {
                        "operation": "create_dev_marker",
                        "approval_id": pending.approval_id,
                        "checkpoint_id": pending.checkpoint_id,
                        "proposal_digest": pending.proposal_digest,
                        "expires_at": context.deadline.isoformat(),
                    },
                    status_code=201,
                )
            if isinstance(command, _Decide):
                if caller.subject_scope not in approver_subjects:
                    return _reject(403, "approver_not_allowed")
                approval = await approvals.get_request(
                    tenant_scope=caller.tenant_scope, approval_id=command.approval_id
                )
                if approval is None or approval.context.identity == caller:
                    return _reject(403, "independent_approval_required")
                if approval.proposal_digest != command.proposal_digest:
                    return _reject(409, "proposal_digest_mismatch")
                decision = await lifecycle.decide(
                    approver_identity=caller,
                    approval_id=command.approval_id,
                    decision=ApprovalDecision(command.decision),
                )
                if decision.decision is ApprovalDecision.EXPIRED:
                    return _reject(409, "approval_expired")
                return JSONResponse({"decision": decision.decision.value})
            checkpoint = await checkpoints.load(
                identity=caller, checkpoint_id=command.checkpoint_id
            )
            if checkpoint is None or not await audit_sink.has_approved(checkpoint):
                return _reject(409, "audited_approval_required")
            result = await lifecycle.resume(
                authenticated_identity=caller, checkpoint_id=command.checkpoint_id
            )
            return JSONResponse(result.value)
        except AuthorizationError as error:
            return _reject(403, error.code)
        except (ValidationError, ClientDisconnect):
            return _reject(400, "invalid_invocation")
        except TimeoutError:
            return _reject(408, "invocation_body_timeout")
        except ActionLifecycleError as error:
            return _reject(409, error.code)
        except HarnessError as error:
            return _reject(503, error.code)

    return host


def main() -> None:
    """Start only inside Foundry; do not fall back to local identity or storage."""
    identity = FoundryIngressIdentity()
    endpoint = os.environ.get("HARNESS_ACTION_COSMOS_ENDPOINT", "")
    mode = os.environ.get("HARNESS_ACTION_PROPOSAL_ONLY", "false")
    if mode not in {"true", "false"}:
        raise ConfigurationError("HARNESS_ACTION_PROPOSAL_ONLY must be true or false")
    subjects = os.environ.get("HARNESS_ACTION_APPROVER_SUBJECTS", "")
    approvers = frozenset(subjects.split(",") if subjects else ())
    with ManagedIdentityCredential() as credential:
        state, audit, markers = (
            CosmosRestBackend(
                endpoint=endpoint,
                database="harness-action-dev",
                container=name,
                credential=credential,
            )
            for name in ("state", "audit", "markers")
        )
        build_action_host(
            identity=identity,
            approver_subjects=approvers,
            state=state,
            audit=audit,
            markers=markers,
            proposal_only=mode == "true",
        ).run(port=8088)


if __name__ == "__main__":
    main()
