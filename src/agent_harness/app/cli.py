"""Expose the governed local read path as a command-line application."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from agent_harness.adapters.extraction.factory import create_document_extractor
from agent_harness.adapters.foundry.model_client import create_foundry_chat_client
from agent_harness.adapters.maf.agent_executor import MafAgentExecutor
from agent_harness.adapters.retrieval.azure_search_factory import create_azure_search_provider
from agent_harness.adapters.retrieval.document_corpus import (
    list_document_files,
    load_document_corpus,
)
from agent_harness.adapters.retrieval.in_memory import InMemoryRetrievalProvider
from agent_harness.adapters.retrieval.lexical import IdfCoverageScorer
from agent_harness.adapters.retrieval.markdown_corpus import load_markdown_corpus
from agent_harness.adapters.storage.in_memory_action_stores import (
    InMemoryApprovalProvider,
    InMemoryArtifactStore,
    InMemoryCheckpointStore,
    InMemoryIdempotencyLedger,
    InMemoryProposalStore,
    InMemoryRunStateStore,
)
from agent_harness.adapters.storage.in_memory_audit import InMemoryAuditSink
from agent_harness.adapters.tools.maintenance_request import MaintenanceRequestTool
from agent_harness.adapters.tools.service_status import ServiceStatusTool
from agent_harness.app.action_lifecycle import ActionLifecycle
from agent_harness.app.eval_export import export_rows, write_rows
from agent_harness.app.grounded_executor import (
    create_grounded_executor,
    ensure_grounded_profile_supported,
)
from agent_harness.app.read_executor import ReadToolExecutor
from agent_harness.app.release_report import (
    build_report,
    foundry_metrics,
    junit_metrics,
    load_metrics,
    load_thresholds,
    merge_metrics,
    parse_labels,
    render_markdown,
    retrieval_metrics,
    telemetry_metrics,
    write_text,
)
from agent_harness.app.retrieval_eval import evaluate_retrieval
from agent_harness.app.search_ingest import Refresh, known_source_versions, sync_corpus
from agent_harness.app.search_live import build_backend, check_isolation
from agent_harness.core.configuration import HarnessConfig, ProfileName, load_harness_config
from agent_harness.core.contracts import RetrievalProvider, Tool
from agent_harness.core.errors import ConfigurationError, HarnessError
from agent_harness.core.registry import Registry
from agent_harness.core.types import (
    ApprovalDecision,
    IdentityScope,
    Message,
    ModelRequest,
    RequestContext,
    RetrievedItem,
    ToolCall,
)


def _build_parser() -> argparse.ArgumentParser:
    """Build command-line arguments for local execution."""

    parser = argparse.ArgumentParser(prog="agent-harness")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="Run the deterministic local read path")
    run_parser.add_argument("--profile", type=Path, required=True)
    run_parser.add_argument(
        "--config-schema",
        type=Path,
        default=Path("config/schema/v1/harness.schema.json"),
    )
    run_parser.add_argument(
        "--event-schema",
        type=Path,
        default=Path("config/schema/v1/run-event.schema.json"),
    )
    run_parser.add_argument("--tenant", required=True)
    run_parser.add_argument("--subject", required=True)
    run_parser.add_argument("--service", default="api")

    agent_parser = subparsers.add_parser(
        "agent-run",
        help="Run the governed MAF agent against a Foundry model",
    )
    agent_parser.add_argument("--profile", type=Path, required=True)
    agent_parser.add_argument(
        "--config-schema",
        type=Path,
        default=Path("config/schema/v1/harness.schema.json"),
    )
    agent_parser.add_argument(
        "--event-schema",
        type=Path,
        default=Path("config/schema/v1/run-event.schema.json"),
    )
    agent_parser.add_argument("--tenant", required=True)
    agent_parser.add_argument("--subject", required=True)
    agent_parser.add_argument("--prompt", required=True)

    action_parser = subparsers.add_parser(
        "action-demo",
        help="Run the local proposal, approval, and action lifecycle",
    )
    action_parser.add_argument("--profile", type=Path, required=True)
    action_parser.add_argument(
        "--config-schema",
        type=Path,
        default=Path("config/schema/v1/harness.schema.json"),
    )
    action_parser.add_argument(
        "--event-schema",
        type=Path,
        default=Path("config/schema/v1/run-event.schema.json"),
    )
    action_parser.add_argument("--tenant", required=True)
    action_parser.add_argument("--subject", required=True)
    action_parser.add_argument("--approver", required=True)
    action_parser.add_argument("--title", default="Patch development service")
    action_parser.add_argument(
        "--decision",
        choices=[ApprovalDecision.APPROVED.value, ApprovalDecision.DENIED.value],
        default=ApprovalDecision.APPROVED.value,
    )

    grounded_parser = subparsers.add_parser(
        "grounded-run",
        help="Answer a question only from a local Markdown corpus, using a Foundry model",
    )
    grounded_parser.add_argument("--profile", type=Path, required=True)
    grounded_parser.add_argument(
        "--config-schema",
        type=Path,
        default=Path("config/schema/v1/harness.schema.json"),
    )
    grounded_parser.add_argument(
        "--event-schema",
        type=Path,
        default=Path("config/schema/v1/run-event.schema.json"),
    )
    grounded_parser.add_argument("--tenant", required=True)
    grounded_parser.add_argument("--subject", required=True)
    grounded_parser.add_argument(
        "--corpus",
        type=Path,
        help="Local Markdown folder (in-memory adapter only; Azure AI Search serves its own index)",
    )
    grounded_parser.add_argument("--question", required=True)
    grounded_parser.add_argument(
        "--corpus-label",
        action="append",
        default=[],
        help="Access label required to read the corpus (repeatable)",
    )
    grounded_parser.add_argument(
        "--caller-label",
        action="append",
        default=[],
        help="Access label the caller holds (repeatable). Development only: hosts must take "
        "labels from authentication",
    )
    grounded_parser.add_argument("--fresh-days", type=int, default=30)
    grounded_parser.add_argument(
        "--minimum-score",
        type=float,
        default=None,
        help="Override the profile's retrieval.minimumScore",
    )

    eval_parser = subparsers.add_parser(
        "eval-retrieval",
        help="Measure grounded-path relevance over a versioned question set (no model call)",
    )
    eval_parser.add_argument("--profile", type=Path, required=True)
    eval_parser.add_argument(
        "--config-schema",
        type=Path,
        default=Path("config/schema/v1/harness.schema.json"),
    )
    eval_parser.add_argument(
        "--event-schema",
        type=Path,
        default=Path("config/schema/v1/run-event.schema.json"),
    )
    eval_parser.add_argument("--dataset", type=Path, default=Path("evals/grounded-relevance"))
    eval_parser.add_argument(
        "--minimum-score",
        type=float,
        default=None,
        help="Override the profile's retrieval.minimumScore",
    )
    eval_parser.add_argument(
        "--report-only",
        action="store_true",
        help="Report metrics without checking thresholds.yaml",
    )
    eval_parser.add_argument(
        "--search-index",
        help="Score this Azure AI Search index instead of the profile's (it must hold the "
        "evaluation corpus for the evaluation tenant)",
    )

    release_parser = subparsers.add_parser(
        "release-report",
        help="Combine test, retrieval, quality and operational results into one release verdict",
    )
    release_parser.add_argument("--thresholds", type=Path, required=True)
    release_parser.add_argument("--junit", type=Path, help="pytest junit XML (policy scorecard)")
    release_parser.add_argument("--retrieval-eval", type=Path, help="eval-retrieval JSON output")
    release_parser.add_argument(
        "--foundry-eval",
        type=Path,
        help="completed MAF Foundry evaluation result JSON",
    )
    release_parser.add_argument(
        "--app-insights",
        type=Path,
        help="result of evals/release/telemetry.kql from `az monitor app-insights query`",
    )
    release_parser.add_argument(
        "--metrics",
        type=Path,
        action="append",
        default=[],
        help='JSON {"scorecard": {"metric": number}} (repeatable)',
    )
    release_parser.add_argument("--baseline", type=Path, help="metrics saved by an earlier report")
    release_parser.add_argument("--json-out", type=Path, help="save the merged metrics")
    release_parser.add_argument("--markdown", type=Path, help="write the Markdown report")
    release_parser.add_argument(
        "--label", action="append", default=[], help="KEY=VALUE run label (repeatable)"
    )

    export_parser = subparsers.add_parser(
        "export-eval-rows",
        help="Write evaluation rows in Foundry's inputData shape (no cloud call)",
    )
    export_parser.add_argument("--target", choices=("grounded", "assistant"), required=True)
    export_parser.add_argument("--out", type=Path, required=True)
    export_parser.add_argument("--dataset", type=Path, default=Path("evals/grounded-relevance"))
    export_parser.add_argument(
        "--assistant-file", type=Path, default=Path("evals/release/assistant.yaml")
    )

    search_parser = subparsers.add_parser(
        "search-index",
        help="Create, load, verify or delete a live Azure AI Search index (Entra auth, no keys)",
    )
    search_parser.add_argument("--endpoint", required=True)
    search_parser.add_argument("--index", required=True)
    search_parser.add_argument("--action", choices=("sync", "isolation", "delete"), required=True)
    search_parser.add_argument(
        "--corpus", type=Path, help="Markdown folder to synchronize (sync only)"
    )
    search_parser.add_argument("--tenant", help="Tenant that owns the corpus (sync only)")
    search_parser.add_argument(
        "--corpus-id",
        help="Name of the corpus within the tenant; a sync touches only this corpus (sync only)",
    )
    search_parser.add_argument(
        "--corpus-label",
        action="append",
        default=[],
        help="Access label required to read the corpus (repeatable, sync only)",
    )
    search_parser.add_argument("--fresh-days", type=int, default=30)
    search_parser.add_argument(
        "--dry-run", action="store_true", help="Report what a sync would change, and change nothing"
    )
    search_parser.add_argument(
        "--allow-large-delete",
        action="store_true",
        help="Allow a sync that removes more than half of an existing corpus",
    )
    search_parser.add_argument(
        "--extract-documents",
        action="store_true",
        help="Also index PDF and Word files, extracted by Azure AI Document Intelligence "
        "(AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT). Billed per page; unchanged files are not "
        "extracted again, but a dry run still extracts new and changed ones",
    )
    return parser


def _require_profile(
    config: HarnessConfig,
    *,
    command: str,
    expected: ProfileName,
) -> None:
    """Reject profile and demo-command combinations that are not composed yet."""

    if config.profile is expected:
        return
    if config.profile is ProfileName.GROUNDED_ASSISTANT:
        raise ConfigurationError(
            f"The grounded-assistant profile runs only with the 'grounded-run' command, "
            f"not '{command}'"
        )
    raise ConfigurationError(
        f"Command '{command}' requires the '{expected.value}' profile; "
        f"received '{config.profile.value}'"
    )


async def _run_read(args: argparse.Namespace) -> dict[str, object]:
    """Compose and execute one local governed run."""

    config = load_harness_config(args.profile, args.config_schema)
    _require_profile(config, command="run", expected=ProfileName.ASSISTANT)
    identity = IdentityScope(tenant_scope=args.tenant, subject_scope=args.subject)
    context = RequestContext(
        identity=identity,
        run_id=f"run-{uuid4().hex}",
        correlation_id=f"correlation-{uuid4().hex}",
        trace_id=uuid4().hex,
        deadline=datetime.now(UTC) + timedelta(seconds=config.runtime.timeout_seconds),
    )
    tools = Registry[Tool]("tool")
    tools.register(
        "get_service_status",
        ServiceStatusTool(
            {
                args.tenant: {
                    "api": "healthy",
                    "worker": "degraded",
                }
            }
        ),
    )
    audit_sink = InMemoryAuditSink(args.event_schema)
    runner = ReadToolExecutor(config=config, tools=tools, audit_sink=audit_sink)
    result = await runner.run(
        authenticated_identity=identity,
        context=context,
        call=ToolCall(
            call_id=f"call-{uuid4().hex}",
            tool_name="get_service_status",
            arguments={"service": args.service},
        ),
    )
    return {
        "runId": context.run_id,
        "result": result.value,
        "sourceLabel": result.source_label,
        "auditEventCount": len(audit_sink.events),
    }


async def _run_agent(args: argparse.Namespace) -> dict[str, object]:
    """Compose MAF with Foundry and execute one governed model request."""

    config = load_harness_config(args.profile, args.config_schema)
    _require_profile(config, command="agent-run", expected=ProfileName.ASSISTANT)
    identity = IdentityScope(tenant_scope=args.tenant, subject_scope=args.subject)
    context = RequestContext(
        identity=identity,
        run_id=f"run-{uuid4().hex}",
        correlation_id=f"correlation-{uuid4().hex}",
        trace_id=uuid4().hex,
        deadline=datetime.now(UTC) + timedelta(seconds=config.runtime.timeout_seconds),
    )
    tools = Registry[Tool]("tool")
    tools.register(
        "get_service_status",
        ServiceStatusTool(
            {
                args.tenant: {
                    "api": "healthy",
                    "worker": "degraded",
                }
            }
        ),
    )
    audit_sink = InMemoryAuditSink(args.event_schema)
    client = create_foundry_chat_client(config)
    try:
        response = await MafAgentExecutor(
            config=config,
            client=client,
            tools=tools,
            audit_sink=audit_sink,
        ).run(
            authenticated_identity=identity,
            request=ModelRequest(
                context=context,
                messages=(Message("user", args.prompt, "trusted-user-input"),),
                tools=tuple(tool.definition for _, tool in tools),
                max_output_tokens=1024,
            ),
        )
    finally:
        await client.project_client.close()
    return {
        "runId": context.run_id,
        "response": response.message.content if response.message is not None else None,
        "modelId": response.model_id,
        "finishReason": response.finish_reason,
        "usage": {
            "input": response.usage.input_tokens,
            "output": response.usage.output_tokens,
            "cachedInput": response.usage.cached_input_tokens,
        },
        "auditEventCount": len(audit_sink.events),
    }


async def _run_grounded(args: argparse.Namespace) -> dict[str, object]:
    """Load a local corpus and answer one question only from in-scope evidence."""

    config = load_harness_config(args.profile, args.config_schema)
    _require_profile(config, command="grounded-run", expected=ProfileName.GROUNDED_ASSISTANT)
    ensure_grounded_profile_supported(config)
    _require_valid_minimum_score(args.minimum_score)
    now = datetime.now(UTC)
    corpus: Sequence[RetrievedItem] | None = None
    if config.retrieval.adapter == "azure-ai-search":
        if args.corpus is not None or args.corpus_label:
            raise ConfigurationError(
                "--corpus and --corpus-label apply only to the in-memory adapter; "
                "Azure AI Search serves the index named in the profile"
            )
        retrieval: RetrievalProvider = create_azure_search_provider(config, environ=os.environ)
    else:
        if args.corpus is None:
            raise ConfigurationError("--corpus is required for the in-memory adapter")
        corpus = load_markdown_corpus(
            args.corpus,
            tenant_scope=args.tenant,
            authorization_labels=args.corpus_label,
            ingested_at=now,
            fresh_for=timedelta(days=args.fresh_days),
        )
        retrieval = InMemoryRetrievalProvider(corpus, scorer=IdfCoverageScorer())
    identity = IdentityScope(tenant_scope=args.tenant, subject_scope=args.subject)
    context = RequestContext(
        identity=identity,
        run_id=f"run-{uuid4().hex}",
        correlation_id=f"correlation-{uuid4().hex}",
        trace_id=uuid4().hex,
        deadline=now + timedelta(seconds=config.runtime.timeout_seconds),
    )
    audit_sink = InMemoryAuditSink(args.event_schema)
    client = create_foundry_chat_client(config)
    try:
        executor = create_grounded_executor(
            config=config,
            retrieval=retrieval,
            runtime=MafAgentExecutor(
                config=config,
                client=client,
                tools=Registry[Tool]("tool"),
                audit_sink=audit_sink,
            ),
            audit_sink=audit_sink,
            minimum_evidence_score=args.minimum_score,
        )
        response = await executor.run(
            authenticated_identity=identity,
            context=context,
            question=args.question,
            authorization_labels=args.caller_label,
        )
    finally:
        await client.project_client.close()
    return {
        "runId": context.run_id,
        "route": response.route.value,
        "reasons": [reason.value for reason in response.reasons],
        "answer": response.message.content,
        "citations": [
            {
                "sourceId": citation.source_id,
                "sourceVersion": citation.source_version,
                "path": citation.structural_path,
            }
            for citation in response.citations
        ],
        "includedEvidenceCount": len(response.included_evidence_ids),
        "omittedEvidenceCount": len(response.omitted_evidence_ids),
        "retrievalAttempts": response.retrieval_attempts,
        "chunkCount": len(corpus) if corpus is not None else None,
        "modelId": response.model.model_id if response.model is not None else None,
        "auditEventCount": len(audit_sink.events),
    }


async def _run_eval_retrieval(args: argparse.Namespace) -> dict[str, object]:
    """Score the grounded path over a question set without calling a model."""

    config = load_harness_config(args.profile, args.config_schema)
    _require_profile(config, command="eval-retrieval", expected=ProfileName.GROUNDED_ASSISTANT)
    ensure_grounded_profile_supported(config)
    _require_valid_minimum_score(args.minimum_score)
    retrieval = None
    if config.retrieval.adapter == "azure-ai-search":
        retrieval = create_azure_search_provider(
            config, environ=os.environ, index_name=args.search_index
        )
    elif args.search_index is not None:
        raise ConfigurationError("--search-index applies only to the azure-ai-search adapter")
    report = await evaluate_retrieval(
        dataset_dir=args.dataset,
        config=config,
        event_schema=args.event_schema,
        minimum_score=args.minimum_score,
        apply_thresholds=not args.report_only,
        retrieval=retrieval,
    )
    return report.to_json()


def _require_valid_minimum_score(minimum_score: float | None) -> None:
    if minimum_score is not None and not 0.0 <= minimum_score <= 1.0:
        raise ConfigurationError("Minimum score must be between 0 and 1")


def _run_release_report(args: argparse.Namespace) -> dict[str, object]:
    """Merge result files, apply the release thresholds and write the requested reports."""

    thresholds = load_thresholds(args.thresholds)
    sources: list[dict[str, dict[str, float]]] = [load_metrics(path) for path in args.metrics]
    if args.junit is not None:
        sources.append(junit_metrics(args.junit))
    if args.retrieval_eval is not None:
        sources.append(retrieval_metrics(args.retrieval_eval))
    if args.foundry_eval is not None:
        sources.append(foundry_metrics(args.foundry_eval))
    if args.app_insights is not None:
        sources.append(telemetry_metrics(args.app_insights))
    baseline = load_metrics(args.baseline) if args.baseline is not None else None
    report = build_report(
        thresholds,
        merge_metrics(sources),
        baseline=baseline,
        labels=parse_labels(args.label),
    )
    if args.json_out is not None:
        write_text(args.json_out, json.dumps(report.metrics, indent=2, sort_keys=True) + "\n")
    if args.markdown is not None:
        write_text(args.markdown, render_markdown(report))
    return report.to_json()


def _run_export_rows(args: argparse.Namespace) -> dict[str, object]:
    """Write one target's evaluation rows as the JSON array Foundry takes as ``inputData``."""

    rows = export_rows(args.target, grounded_dir=args.dataset, assistant_file=args.assistant_file)
    write_rows(args.out, rows)
    return {"target": args.target, "rows": len(rows)}


async def _run_search_index(args: argparse.Namespace) -> dict[str, object]:
    """Operate the live search index named on the command line."""

    if args.action == "sync":
        if args.corpus is None or args.tenant is None or args.corpus_id is None:
            raise ConfigurationError("--corpus, --tenant and --corpus-id are required for sync")
        return await _run_sync(args)
    backend = build_backend(endpoint=args.endpoint, index_name=args.index)
    if args.action == "isolation":
        return await check_isolation(backend)
    await backend.delete_index()
    return {"action": "delete", "index": args.index}


async def _run_sync(args: argparse.Namespace) -> dict[str, object]:
    """Synchronize a folder into a corpus, extracting PDF and Word files only when asked."""

    now = datetime.now(UTC)
    fresh_for = timedelta(days=args.fresh_days)
    if not args.extract_documents:
        # Without extraction these files would be skipped, and a sync would then remove the
        # chunks of any that were indexed before. Refuse instead of letting that happen quietly.
        documents = list_document_files(args.corpus)
        if documents:
            raise ConfigurationError(
                f"The folder contains {len(documents)} PDF or Word file(s); pass "
                "--extract-documents to index them, or move them out of the folder"
            )
        items = load_markdown_corpus(
            args.corpus,
            tenant_scope=args.tenant,
            authorization_labels=args.corpus_label,
            ingested_at=now,
            fresh_for=fresh_for,
        )
        return await sync_corpus(
            build_backend(endpoint=args.endpoint, index_name=args.index),
            items=items,
            tenant_scope=args.tenant,
            corpus_id=args.corpus_id,
            dry_run=args.dry_run,
            allow_large_delete=args.allow_large_delete,
        )
    backend = build_backend(endpoint=args.endpoint, index_name=args.index)
    extractor = create_document_extractor(os.environ)
    known = await known_source_versions(backend, tenant_scope=args.tenant, corpus_id=args.corpus_id)
    loaded = await load_document_corpus(
        args.corpus,
        extractor=extractor,
        tenant_scope=args.tenant,
        authorization_labels=args.corpus_label,
        ingested_at=now,
        fresh_for=fresh_for,
        known_versions=known,
    )
    report = await sync_corpus(
        backend,
        items=loaded.items,
        tenant_scope=args.tenant,
        corpus_id=args.corpus_id,
        dry_run=args.dry_run,
        allow_large_delete=args.allow_large_delete,
        unchanged_sources=loaded.unchanged_sources,
        refresh=Refresh(now, now + fresh_for, tuple(args.corpus_label)),
    )
    return {
        **report,
        "extractedFiles": loaded.extracted_files,
        "extractedPages": loaded.extracted_pages,
    }


async def _run_action_demo(args: argparse.Namespace) -> dict[str, object]:
    """Compose and execute one local action lifecycle."""

    config = load_harness_config(args.profile, args.config_schema)
    _require_profile(config, command="action-demo", expected=ProfileName.ACTION_AGENT)
    identity = IdentityScope(tenant_scope=args.tenant, subject_scope=args.subject)
    context = RequestContext(
        identity=identity,
        run_id=f"run-{uuid4().hex}",
        correlation_id=f"correlation-{uuid4().hex}",
        trace_id=uuid4().hex,
        deadline=datetime.now(UTC) + timedelta(seconds=config.runtime.timeout_seconds),
    )
    tool = MaintenanceRequestTool()
    tools = Registry[Tool]("tool")
    tools.register(tool.definition.name, tool)
    audit_sink = InMemoryAuditSink(args.event_schema)
    runner = ActionLifecycle(
        config=config,
        tools=tools,
        artifacts=InMemoryArtifactStore(),
        proposals=InMemoryProposalStore(),
        checkpoints=InMemoryCheckpointStore(),
        approvals=InMemoryApprovalProvider(),
        run_states=InMemoryRunStateStore(),
        idempotency=InMemoryIdempotencyLedger(),
        audit_sink=audit_sink,
    )
    pending = await runner.propose(
        authenticated_identity=identity,
        context=context,
        call=ToolCall(
            call_id=f"call-{uuid4().hex}",
            tool_name=tool.definition.name,
            arguments={"title": args.title},
        ),
    )
    decision = await runner.decide(
        approver_identity=IdentityScope(
            tenant_scope=args.tenant,
            subject_scope=args.approver,
        ),
        approval_id=pending.approval_id,
        decision=ApprovalDecision(args.decision),
    )
    result = None
    if decision.decision is ApprovalDecision.APPROVED:
        result = await runner.resume(
            authenticated_identity=identity,
            checkpoint_id=pending.checkpoint_id,
        )
    return {
        "runId": context.run_id,
        "proposalId": pending.proposal_id,
        "approvalId": pending.approval_id,
        "decision": decision.decision.value,
        "result": result.value if result is not None else None,
        "effectCount": tool.effect_count,
        "auditEventCount": len(audit_sink.events),
    }


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""

    args = _build_parser().parse_args(argv)
    try:
        if args.command == "action-demo":
            output = asyncio.run(_run_action_demo(args))
        elif args.command == "agent-run":
            output = asyncio.run(_run_agent(args))
        elif args.command == "grounded-run":
            output = asyncio.run(_run_grounded(args))
        elif args.command == "eval-retrieval":
            output = asyncio.run(_run_eval_retrieval(args))
        elif args.command == "release-report":
            output = _run_release_report(args)
        elif args.command == "export-eval-rows":
            output = _run_export_rows(args)
        elif args.command == "search-index":
            output = asyncio.run(_run_search_index(args))
        else:
            output = asyncio.run(_run_read(args))
    except HarnessError as error:
        print(json.dumps({"error": error.code, "message": error.message}), file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2, sort_keys=True))
    return 1 if output.get("passed") is False else 0
