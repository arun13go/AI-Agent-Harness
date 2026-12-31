"""Verify the Dev action pilot through the Foundry SDK HTTP route."""

from __future__ import annotations

from collections.abc import AsyncIterator
from hashlib import sha256

import pytest
from httpx import ASGITransport, AsyncClient

from agent_harness.adapters.foundry.request_identity import FoundryIngressIdentity
from agent_harness.adapters.storage.cosmos_stores import Document
from agent_harness.app.action_http_server import build_action_host
from agent_harness.core.errors import ConfigurationError, StorageError
from tests.conformance.fake_documents import FakeDocumentBackend

_TENANT = "4dc13462-e4d4-47e3-9bc5-b1f2c7390000"
_OTHER_TENANT = "4dc13462-e4d4-47e3-9bc5-b1f2c7390001"
_URL = "/invocations"


def _headers(user: str) -> dict[str, str]:
    return {"x-agent-user-id": user, "x-agent-foundry-call-id": "simulated-call"}


class _Pilot:
    def __init__(self) -> None:
        self.state = FakeDocumentBackend()
        self.audit = FakeDocumentBackend(unique_field="eventId")
        self.markers = FakeDocumentBackend()

    def client(
        self,
        tenant: str = _TENANT,
        *,
        approvers: tuple[str, ...] = ("reviewer", "owner"),
        proposal_only: bool = False,
    ) -> AsyncClient:
        identity = FoundryIngressIdentity(
            environment={"FOUNDRY_AGENT_TENANT_ID": tenant, "FOUNDRY_HOSTING_ENVIRONMENT": "test"}
        )
        subjects = frozenset(
            "foundry-" + sha256(f"{tenant}\0{approver}".encode()).hexdigest()
            for approver in approvers
        )
        app = build_action_host(
            identity=identity,
            approver_subjects=subjects,
            state=self.state,
            audit=self.audit,
            markers=self.markers,
            proposal_only=proposal_only,
        )
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_requires_platform_identity_and_rejects_unbounded_or_extra_input() -> None:
    pilot = _Pilot()
    async with pilot.client() as client:
        assert (await client.get("/readiness")).status_code == 200
        body = {"operation": "propose"}
        assert (await client.post(_URL, json=body)).status_code == 403
        duplicate = [*(_headers("owner").items()), ("x-agent-user-id", "reviewer")]
        assert (await client.post(_URL, json=body, headers=duplicate)).status_code == 403
        spoof = {**body, "approver_subject": "reviewer"}
        assert (await client.post(_URL, json=spoof, headers=_headers("owner"))).status_code == 400

        async def oversized() -> AsyncIterator[bytes]:
            yield b" " * 4096
            yield b"!"

        streamed = await client.post(_URL, content=oversized(), headers=_headers("owner"))
        assert streamed.status_code == 413
    assert await pilot.state.find(_TENANT) == []
    assert await pilot.markers.find(_TENANT) == []


@pytest.mark.parametrize("decision", ["approved", "denied"])
async def test_independent_approval_and_restart_safe_resume(decision: str) -> None:
    pilot = _Pilot()
    async with pilot.client() as client:
        proposal = await client.post(_URL, json={"operation": "propose"}, headers=_headers("owner"))
        assert proposal.status_code == 201
        pending = proposal.json()
        review = {
            "operation": "decide",
            "decision": decision,
            "approval_id": pending["approval_id"],
            "proposal_digest": pending["proposal_digest"],
        }
        resume = {"operation": "resume", "checkpoint_id": pending["checkpoint_id"]}
        assert (await client.post(_URL, json=resume, headers=_headers("owner"))).status_code == 409
        for caller in ("owner", "unlisted"):
            rejected = await client.post(_URL, json=review, headers=_headers(caller))
            assert rejected.status_code == 403
        mismatch = {**review, "proposal_digest": "0" * 64}
        rejected = await client.post(_URL, json=mismatch, headers=_headers("reviewer"))
        assert rejected.status_code == 409
        assert await pilot.markers.find(_TENANT) == []
        recorded = await client.post(_URL, json=review, headers=_headers("reviewer"))
        assert recorded.status_code == 200
        assert recorded.json() == {"decision": decision}
        assert await pilot.markers.find(_TENANT) == []
        rejected = await client.post(_URL, json=resume, headers=_headers("reviewer"))
        assert rejected.status_code == 409
    async with pilot.client(_OTHER_TENANT) as outsider:
        rejected = await outsider.post(_URL, json=resume, headers=_headers("owner"))
        assert rejected.status_code == 409
        rejected = await outsider.post(_URL, json=review, headers=_headers("reviewer"))
        assert rejected.status_code == 403
        assert await pilot.markers.find(_OTHER_TENANT) == []
    async with pilot.client() as restarted:
        first = await restarted.post(_URL, json=resume, headers=_headers("owner"))
    async with pilot.client() as restarted:
        replay = await restarted.post(_URL, json=resume, headers=_headers("owner"))
    markers = await pilot.markers.find(_TENANT)
    if decision == "denied":
        assert first.status_code == replay.status_code == 409
        assert markers == []
    else:
        assert first.status_code == replay.status_code == 200
        assert len(markers) == 1
        assert first.json() == replay.json() == {"marker_id": markers[0]["id"]}
    events = await pilot.audit.find(_TENANT)
    assert len(events) == (9 if decision == "approved" else 6)


async def test_ambiguous_marker_write_does_not_repeat_the_effect() -> None:
    class _LostResponse(FakeDocumentBackend):
        async def create(self, partition: str, document: Document) -> None:
            await super().create(partition, document)
            raise StorageError("Lost marker response")

    pilot = _Pilot()
    pilot.markers = _LostResponse()
    async with pilot.client() as client:
        proposal = await client.post(_URL, json={"operation": "propose"}, headers=_headers("owner"))
        pending = proposal.json()
        response = await client.post(
            _URL,
            json={
                "operation": "decide",
                "decision": "approved",
                "approval_id": pending["approval_id"],
                "proposal_digest": pending["proposal_digest"],
            },
            headers=_headers("reviewer"),
        )
        assert response.status_code == 200
        resume = {"operation": "resume", "checkpoint_id": pending["checkpoint_id"]}
        failed = await client.post(_URL, json=resume, headers=_headers("owner"))
    async with pilot.client() as restarted:
        replay = await restarted.post(_URL, json=resume, headers=_headers("owner"))
    assert failed.status_code == replay.status_code == 409
    assert failed.json() == replay.json() == {"error": "action_outcome_unknown"}
    assert len(await pilot.markers.find(_TENANT)) == 1


def test_empty_approver_allowlist_refuses_startup() -> None:
    with pytest.raises(ConfigurationError, match="allowlist"):
        _Pilot().client(approvers=())


async def test_proposal_only_persists_a_proposal_but_refuses_decide_and_resume() -> None:
    pilot = _Pilot()
    async with pilot.client(approvers=(), proposal_only=True) as client:
        proposal = await client.post(_URL, json={"operation": "propose"}, headers=_headers("owner"))
        assert proposal.status_code == 201
        pending = proposal.json()
    async with pilot.client(approvers=(), proposal_only=True) as restarted:
        for operation, fields in (
            (
                "decide",
                {
                    "approval_id": pending["approval_id"],
                    "proposal_digest": pending["proposal_digest"],
                    "decision": "approved",
                },
            ),
            ("resume", {"checkpoint_id": pending["checkpoint_id"]}),
        ):
            reply = await restarted.post(
                _URL, json={"operation": operation, **fields}, headers=_headers("owner")
            )
            assert reply.status_code == 403
            assert reply.json() == {"error": "action_disabled_in_proposal_only_mode"}
    assert len(await pilot.state.find(_TENANT, kind="proposal")) == 1
    assert await pilot.state.find(_TENANT, kind="approval-result") == []
    assert await pilot.markers.find(_TENANT) == []


async def test_resume_fails_closed_when_the_decision_could_not_be_audited() -> None:
    class _UnavailableAudit(FakeDocumentBackend):
        unavailable = False

        async def create(self, partition: str, document: Document) -> None:
            if self.unavailable:
                raise StorageError("Audit append unavailable")
            await super().create(partition, document)

    pilot = _Pilot()
    audit = _UnavailableAudit(unique_field="eventId")
    pilot.audit = audit
    async with pilot.client() as client:
        proposal = await client.post(_URL, json={"operation": "propose"}, headers=_headers("owner"))
        pending = proposal.json()
        audit.unavailable = True
        decision = await client.post(
            _URL,
            json={
                "operation": "decide",
                "decision": "approved",
                "approval_id": pending["approval_id"],
                "proposal_digest": pending["proposal_digest"],
            },
            headers=_headers("reviewer"),
        )
        assert decision.status_code == 503
    audit.unavailable = False
    async with pilot.client() as restarted:
        reply = await restarted.post(
            _URL,
            json={"operation": "resume", "checkpoint_id": pending["checkpoint_id"]},
            headers=_headers("owner"),
        )
    assert reply.status_code == 409
    assert reply.json() == {"error": "audited_approval_required"}
    assert await pilot.markers.find(_TENANT) == []
