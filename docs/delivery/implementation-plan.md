# Implementation Plan

> **Audience:** contributors and maintainers  
> **Status:** current and authoritative  
> **Purpose:** delivery order, current status, and completion evidence

This plan says **what ships when**. The [pattern catalogue](pattern-catalog.md) defines detailed
behavior, and the [adapter contract guide](../architecture/adapter-contracts.md) defines shared
adapter expectations.

## Delivery Rules

- Build thin, testable increments.
- Keep the harness lightweight: less code, fewer parts, opt-in cloud resources
  ([ADR 0031](../decisions/0031-lightweight-by-design.md)).
- Keep local policy tests independent of Azure.
- Use released MAF capabilities instead of creating another agent runtime.
- Record architecture changes in ADRs.
- Mark a phase complete only when its exit evidence passes.

## Status

**Current delivery target:** the [Dev solution accelerator](#dev-solution-accelerator-verified)
is verified. The v1.0 release gates below still apply to a v1.0 release, not to running the Dev
quickstart.

| Phase | Outcome | Status |
|---|---|---|
| 0 | Tooling, schemas, contracts, and decisions | Complete |
| 1A | Governance and read path foundation | Complete |
| 1B | Approval and action lifecycle | Complete |
| 1C | MAF and Foundry runtime integration | Complete (approved live-test model exception) |
| 1D | Azure Dev deployment | Complete |
| 2 | Grounded-assistant profile | Complete (grounded path on Azure AI Search, Markdown/PDF/Word ingestion, HTTP hosting verified locally and on a hosted agent) |
| 3 | Durable Azure adapters | Complete with limits (stores built and conformance-tested on fakes; live validation, expiry and deletion tests carried forward; [ADR 0033](../decisions/0033-phase-3-scope.md)) |
| 4 | Evaluation and operations | Close-out evidence complete; the first go-live report is intentionally FAIL (safety and telemetry evidence incomplete) ([ADR 0034](../decisions/0034-phase-4-evaluation-and-release-report.md)) |
| 5 | Deployment and CI hardening | Partial: ARM drift check and local what-if passed; CI identity and clean-resource-group deployment evidence are pending |
| 6 | Pilots and v1.0 release | Sample demos verified; real pilots, migration guidance, and deployment from one release tag are pending |

## Architecture Evolution

Each phase adds one capability layer. Detailed behavior remains authoritative in the
[pattern catalogue](pattern-catalog.md).

```mermaid
flowchart LR
    P0[Phase 0<br/>Define contracts]
    P1[Phase 1<br/>Run governed agent]
    P2[Phase 2<br/>Ground answers]
    P3[Phase 3<br/>Persist in Azure]
    P4[Phase 4<br/>Measure readiness]
    P5[Phase 5<br/>Harden delivery]
    P6[Phase 6<br/>Validate v1.0]

    P0 --> P1 --> P2 --> P3 --> P4 --> P5 --> P6
```

### Phase 0: Define the Rules

```mermaid
flowchart LR
    ADR[Decisions] --> CONTRACTS[Typed contracts]
    CONFIG[Configuration schema] --> TESTS[Deterministic checks]
    EVENTS[Run-event schema] --> TESTS
    CONTRACTS --> TESTS
```

Phase 0 defines and validates the boundaries before runtime implementation.

### Phase 1: Run the First Governed Agent

```mermaid
flowchart LR
    P1A[1A<br/>Governed read]
    P1B[1B<br/>Approval and action]
    P1C[1C<br/>MAF and Foundry]
    P1D[1D<br/>Azure Dev]

    P1A --> P1B --> P1C --> P1D
```

Phase 1 proves the local governance lifecycle, then connects and deploys it without changing the
policy envelope.

### Phase 2: Ground Answers

```mermaid
flowchart LR
    QUESTION[Question] --> SEARCH[Authorized retrieval]
    SEARCH --> GATE{Enough evidence?}
    GATE -->|Yes| ANSWER[Answer with citations]
    GATE -->|No| SAFE[Clarify or abstain]
```

Phase 2 adds evidence retrieval, citations, freshness, and safe insufficient-evidence routes.

### Phase 3: Persist in Azure

```mermaid
flowchart LR
    HARNESS[Agent Harness] --> MEMORY[Cosmos DB memory]
    HARNESS --> STATE[Cosmos DB state]
    HARNESS --> ARTIFACTS[Blob artifacts]
    HARNESS --> AUDIT[Durable audit]
```

Phase 3 replaces in-memory adapters without changing agent policy.

### Phase 4: Measure Readiness

```mermaid
flowchart LR
    RUNS[Agent runs] --> TELEMETRY[Operational telemetry]
    RUNS --> EVALUATION[Foundry evaluation]
    TELEMETRY --> RELEASE{Release decision}
    EVALUATION --> RELEASE
```

Phase 4 combines service health and agent-quality evidence into one release decision.

### Phase 5: Harden Delivery

```mermaid
flowchart LR
    BICEP[Canonical Bicep] --> AZD[azd up]
    BICEP --> ARM[Generated ARM]
    ARM --> PORTAL[Deploy to Azure]
    AZD --> AZURE[Equivalent environments]
    PORTAL --> AZURE
    BICEP --> CI[Drift and parity checks]
    ARM --> CI
```

Phase 5 makes both deployment paths repeatable and rejects infrastructure drift.

### Phase 6: Validate v1.0

```mermaid
flowchart LR
    TEMPLATE[Tagged template] --> GROUND[Grounded pilot]
    TEMPLATE --> ACTION[Action pilot]
    GROUND --> EVIDENCE[Release evidence]
    ACTION --> EVIDENCE
    EVIDENCE --> RELEASE[v1.0]
```

Phase 6 proves that different customer scenarios retain the same governance and evaluation
controls. The complete target is shown in the
[reference architecture](../architecture/overview.md).

## Phase 0: Foundation

Phase 0 established:

- Python 3.12, pinned dependencies, `uv.lock`, and contributor setup.
- Versioned configuration and run-event schemas with three example profiles.
- Framework-neutral types, adapter protocols, and conformance-test design.
- ADRs for MAF, Azure Dev, deployment, state, memory, retrieval, and the reference model.

**Evidence:** dependency setup, schema and contract tests, Pyright, Ruff, and lock validation pass.

## Phase 1: Governed Agent End-to-End Foundation

**Goal:** prove a governed read path and approval-gated action path, compose them through MAF and
Foundry, and deploy the same minimal application to Azure Dev.

### Phase 1A: Governance and Read Path Foundation

**Build**

- Validated YAML configuration and a code-owned registry.
- Tenant, subject, run, trace, permission, and deadline context.
- One typed read tool, execution ceilings, normalized errors, and an in-memory audit sink.
- A local CLI and deterministic policy tests.

**Pattern focus:** [MEM-01](pattern-catalog.md#mem-01),
[STATE-01](pattern-catalog.md#state-01), [SEC-02](pattern-catalog.md#sec-02) to
[SEC-04](pattern-catalog.md#sec-04), [SEC-06](pattern-catalog.md#sec-06),
[POL-01](pattern-catalog.md#pol-01) to [POL-03](pattern-catalog.md#pol-03),
[TOOL-01](pattern-catalog.md#tool-01), [TOOL-04](pattern-catalog.md#tool-04),
[EVAL-01](pattern-catalog.md#eval-01), [OBS-04](pattern-catalog.md#obs-04), and
[OBS-05](pattern-catalog.md#obs-05).

**Exit:** the local read path succeeds; unknown or unauthorized tools fail; identity reaches every
tool and event; audit records contain no prohibited payload; Azure is not required.

**Evidence:** strict profile loading, registry and policy tests, tenant-scoped read execution, safe
four-event audit lifecycle, local CLI, Pyright, Ruff, and deterministic tests pass without Azure.

### Phase 1B: Approval and Action Lifecycle

**Build**

- One proposal tool and one deterministic sample action.
- In-memory run state, checkpoint, approval, artifact handle, and idempotency ledger.
- Approval, denial, expiry, resume, replay, and partial-failure tests.

**Pattern focus:** [STATE-02](pattern-catalog.md#state-02) to
[STATE-05](pattern-catalog.md#state-05), [POL-04](pattern-catalog.md#pol-04),
[POL-05](pattern-catalog.md#pol-05), [POL-07](pattern-catalog.md#pol-07),
[TOOL-02](pattern-catalog.md#tool-02), and [TOOL-03](pattern-catalog.md#tool-03).

**Exit:** an action cannot run before approval; denial and expiry block it; approval resumes once;
replay does not repeat the effect.

**Evidence:** proposal and act-tier tools, in-memory lifecycle adapters, approval-bound resume,
atomic idempotency and audit sequencing, local action CLI, and deterministic denial, expiry,
cross-tenant, mutation, replay, concurrency, and uncertain-outcome tests pass without Azure.

### Phase 1C: MAF and Foundry Runtime Integration

**Build**

- Released MAF Harness composition around the Phase 1A and 1B policy envelope.
- Foundry model adapter with streaming, usage, cancellation, and normalized provider errors.
- Bounded conversation history, source labels, and tracing.

**Pattern focus:** [MEM-02](pattern-catalog.md#mem-02),
[CTX-01](pattern-catalog.md#ctx-01), [CTX-02](pattern-catalog.md#ctx-02),
[CTX-05](pattern-catalog.md#ctx-05), and [OBS-01](pattern-catalog.md#obs-01).

**Exit:** the reference model selects a registered tool through MAF; governance remains code-owned;
model and tool spans share run correlation.

**Evidence (16 October 2026):** the live passwordless CLI selected `get_service_status`, returned
the sample API's healthy status, emitted six audit events, and produced model, tool, and agent spans
sharing one trace ID. The full local suite passed: 56 tests, Pyright, and Ruff. Metadata-only trace
evidence is retained under ignored `.local/logs/phase1c-live-trace.json`.

**Approved exit exception:** the proof used `gpt-5-mini` version `2025-08-07`, GlobalStandard
capacity 1, because quota for the `gpt-5.4-mini` reference baseline was unavailable. This closes the
runtime integration milestone, not reference-model certification. Repeat the live proof with the
[reference model](../decisions/0008-gpt-5-4-mini-reference-model.md) when quota is available.
Application Insights export and managed-identity hosting remain Phase 1D work.

### Phase 1D: Azure Dev Deployment

**Build**

- Preflight for tools, authentication, providers, model availability, and quota.
- Minimal `azure.yaml` and canonical Bicep for hosting, managed identity, Foundry, RBAC, and
  Application Insights.
- Supported Responses HTTP host plus VS Code Agent Inspector configuration and evidence.
- An initial generated **Deploy to Azure** artifact plus cloud smoke and trace checks.

**Pattern focus:** [SEC-01](pattern-catalog.md#sec-01),
[SEC-05](pattern-catalog.md#sec-05), [SEC-07](pattern-catalog.md#sec-07),
[OBS-01](pattern-catalog.md#obs-01), and [OBS-02](pattern-catalog.md#obs-02).

**Exit:** both deployment entry points create the minimal Azure Dev topology; one managed-identity
request completes with correlated traces; local policy tests still require no Azure connection.

**Increment evidence (20 October 2026):** azd, Foundry extensions, and Azure sign-in preflight pass.
The released Responses server now wraps `MafAgentExecutor`; HTTP tests cover registered tools,
concurrent identity isolation, cross-tenant denial, strict input, JSON/SSE output, cancellation audit,
and sanitized provider failures. A real loopback socket returned healthy readiness and a completed
governed sample-tool response. Root VS Code debug/Inspector wiring is present.
Validation passes: 84 deterministic tests, Pyright with zero errors, Ruff lint/format checks,
documentation links, public-only lock consistency, and `git diff --check`.

**Identity increment (20 October 2026):** the hosted factory now enforces a single platform tenant,
an explicit bounded user allowlist, hashed harness subjects, and unambiguous platform headers.
Client-provided tenant and subject claims cannot override that binding. The local authenticator
refuses hosted execution. Tests exercise the adapter and its full HTTP/tool/audit composition;
live ingress authenticity is not yet proven. See
[ADR 0011](../decisions/0011-single-tenant-foundry-ingress-identity.md).

**Container increment (20 October 2026):** the operator selected container deployment to Foundry
Hosted Agents while retaining Python 3.12. A guarded hosted entry point and released MAF middleware
forward the SDK platform call ID per model request without mutating shared client headers.
Concurrent JSON/streaming transport tests and HTTP-to-model tests preserve caller isolation;
hosted credentials exclude developer and client-secret fallbacks. The Dockerfile installs frozen
production dependencies and runs non-root. Canonical Bicep and its generated ARM artifact prepare
a dedicated Basic registry, registry-scoped project image-pull permission, and a Foundry connection
without reprovisioning the existing project/model. See the [Azure Dev guide](../getting-started/azure-dev.md).

**Azure container evidence (20 October 2026):** registry-only azd provisioning succeeded in the
operator-selected existing project resource group. Live checks confirm Basic SKU, disabled admin
credentials/anonymous pull, the Entra registry connection, and registry-scoped project `AcrPull`.
ACR remote build installed the frozen production dependencies and pushed the image successfully.
A separate digest-pinned ACR run proved UID 10001, fail-closed hosted startup without platform
configuration, loopback readiness, and denial of instruction overrides without model access.
129 deterministic tests, Pyright, Ruff, Bicep compilation, server-side ARM validation, azd preview,
and local doctor checks pass. An image smoke test is not a Foundry-hosted identity proof.

**Current Phase 1D state:** hosted agent v7 is active and serves production; JSON, SSE, tool calls and
metadata-only cloud traces are verified. Unauthenticated (401) and instruction-override (400)
requests are rejected. A local Inspector request is operator-confirmed. The account is public
(`publicNetworkAccess=Enabled`), not network-isolated. The agent is a Foundry data-plane resource,
not a native ARM resource, so registration happens outside ARM
([ADR 0016](../decisions/0016-registration-outside-deployment-scripts.md); the ADR 0015 bridge stays
experimental).

**Candidate release evidence (28-29 October 2026):** the endpoint was pinned to v4 before `azd deploy`
(default routing is `@latest`, so a new version would otherwise take traffic immediately). v5
(identical configuration, rebuilt image) could not be smoke-tested because the strict host rejected
the platform `agent_session_id`; the host now accepts and strips only that routing field, with tests
that `conversation`, stored state and overrides stay rejected. v6 passed JSON and SSE through a
version-bound session with connected, payload-free traces, then was promoted at 100% and passed the
same checks on the production path. Streaming sent immediately after another request failed with
`model_provider_error` and passed after a pause. The model deployment (`gpt-5-mini`, GlobalStandard)
had capacity 1, i.e. 1 request and 1,000 tokens per 60 seconds, while one governed tool request
makes two model calls and uses roughly 650-840 tokens. With operator approval its capacity was raised
to 10 (10 requests and 10,000 tokens per minute; model, version, content filter and upgrade policy
unchanged), after which four consecutive production requests (JSON, SSE, JSON, SSE) all completed,
confirming the cause. The provider body is not logged, by design. 230 deterministic tests, Ruff and
Pyright pass.

**Authorization evidence (29 October 2026):** a temporary service principal in the project's tenant
with zero role assignments obtained a token and received 403 from the Foundry endpoint for JSON and
streaming requests. No `harness.http` span was recorded, so the platform rejected it before the
container. The principal and its secret were deleted (verified through Graph). Operator credentials
and tenant policy were not changed. This closes the unauthorized-principal gate; it does not by
itself prove full ingress acceptance (no separate direct-container ingress target was identified).

**Ingress and parity evidence (29 October 2026):** read-only probes of the production endpoint found
no way in other than the platform-owned, Entra-authenticated agent endpoint. No credential: 401; an
`api-key` header (local auth is disabled): 401; a malformed bearer token: 403; a roleless in-tenant
principal: 403. With a valid token, only `POST /responses` reaches the harness: other paths, the
`invocations` and `a2a` protocols (not enabled) and the project-level OpenAI route (hosted agents
"can only be called through the agent endpoint") are rejected, and `GET` on the responses route
returns an empty list because the stateless host stores nothing. A forged `x-ms-user-identity`
header is rejected (403, fail closed); other forged identity headers do not change the outcome. No
direct-container ingress exists in the project or version definition (compute is platform
managed). Caveats: the account is public (`publicNetworkAccess=Enabled`), so network isolation is a
Phase 5 production overlay, and the subject binding is verified by rejection, not by reading
telemetry (it is metadata-only by design). For parity, `infra/main.json` is published at its public
raw URL (identical hash), the README button targets it (a test pins the URL), and a read-only
`what-if` of that artifact against the `azd`-provisioned environment targets the same registry,
connection and role assignment; its differences were service-populated defaults.

**Promotion and live parity evidence (3 November 2026):** a fresh version-bound governed tool
request completed successfully against v7. The endpoint selector was then changed to v7 at 100%;
the production path returned a completed healthy service-status response. With explicit operator
approval, the published subscription-scope ARM template deployed successfully against the same
Azure Dev environment. All eight infrastructure outputs matched the azd environment, the
registration bridge remained disabled, the existing Basic ACR retained disabled admin and
anonymous access, the project retained one registry-scoped `AcrPull` assignment, and the
post-deployment governed production smoke passed. The loopback authenticator remains local-only
([ADR 0010](../decisions/0010-stateless-governed-responses-host.md)).


### Phase 1 Boundary

Phase 1 uses in-memory state, memory, artifacts, approval, and audit. It excludes:

- Retrieval, citations, answerability, and advanced context policy — Phase 2.
- Cosmos DB, Blob Storage, and durable Azure adapters — Phase 3.
- Production evaluation, dashboards, and outcome scorecards — Phase 4.
- Full deployment parity, CI federation, private networking, and production overlays — Phase 5.

## Later Phases

| Phase | Deliverable | Exit evidence |
|---|---|---|
| 2: Grounding and context | Azure AI Search ingestion and retrieval, multi-format ingestion (Word and PDF), citations, freshness, compaction, episodic-memory policy, and answerability routes | Weak, stale, missing, and sufficient evidence follow the correct route; flagged (conflicting or malicious) evidence supplied by an adapter is routed, with no built-in detection ([ADR 0028](../decisions/0028-no-flag-producer-or-caveat-in-v1.md)); Word and PDF sources chunk with the same identity, scope and safety rules as Markdown |
| 3: Azure reference adapters | Cosmos DB memory and run state, Blob artifacts, Azure cache and audit, retention, and Application Insights export | In-memory and Azure adapters pass the same isolation, concurrency, expiry, deletion, and replay tests |
| 4: Evaluation and operations | Versioned datasets, deterministic and Foundry evaluators, operational SLOs, outcome thresholds, and regression comparison | One go-live report covers policy, quality, safety, latency, cost, and telemetry |
| 5: Deployment and CI hardening | Modular Bicep, workload-identity CI, preflight, cleanup, production guidance, generated ARM, and drift checks | Both deployment paths pass clean-resource-group tests and CI rejects drift |
| 6: Pilots and release | One grounded pilot, one action pilot, tightened defaults, migration guidance, and release evidence | Both pilots deploy from one tag and preserve mandatory controls |

### Current Phase 2 Increment

The first deterministic grounding slice is implemented locally. Framework-neutral contracts now
carry tenant scope, authorization labels, retrieval time, source version and path, ingestion and
freshness timestamps, explicit evidence flags, citations, and answerability decisions. The local
reference adapter filters tenant and authorization scope before deterministic ranking and forces
every returned payload to remain labeled `untrusted-retrieved-content`.

The deterministic answerability policy routes sufficient evidence to an answer with citations,
malicious evidence to abstention, conflicting evidence to clarification, and weak, stale, or
missing evidence to another bounded retrieval attempt before the configured safe route.

The deterministic chunking slice follows [ADR 0017](../decisions/0017-deterministic-chunk-identity.md).
A Markdown chunker keeps headings, tables and code blocks whole, derives identifiers from tenant,
source, version and structural path (not from labels or content), and enforces size bounds. A
reusable conformance suite defines these rules for any chunker, and shared validators now guard
tenant scope, authorization labels and source lineage for every ingestion path. Local tests,
including mutation checks that break identity on purpose, Pyright and Ruff pass.

The bounded-context slice follows [ADR 0018](../decisions/0018-bounded-context-plans.md). A
deterministic policy keeps instructions and the current request, fits the newest history and the
best-ranked evidence to a hard token budget, always labels evidence as untrusted data, rejects
malicious or unsafe evidence, and reports anything left out by handle instead of shortening it. A
reusable suite defines the contract, and an end-to-end test sends a planned context through the MAF
executor to show hostile evidence never reaches the instructions.

The local grounded path follows [ADR 0019](../decisions/0019-local-grounded-execution-path.md).
`create_grounded_executor` composes scoped retrieval, a fail-closed re-check of every returned
item's tenant and labels, the answerability gate, the context plan and the governed MAF runtime.
Only an `answer` route with evidence that fits reaches the model; `clarify`, `abstain` and
`escalate` return fixed text, and unsupported settings (the `caveat` route, Azure retrieval,
`compaction: summarize`) are refused instead of half-working. One audit lifecycle records counts
and identifiers, never text. Mutation checks that break each control on purpose, Pyright and Ruff
pass.

The local retrieval slice follows [ADR 0020](../decisions/0020-local-lexical-retrieval-and-corpus-loading.md).
A deterministic IDF-coverage scorer makes the in-memory provider respond to the question, with
document statistics taken only from evidence the caller may read; a corpus loader treats a Markdown
folder as untrusted input; and `grounded-run` ties them to the grounded path. An informal check on
the repository's own decision records showed the conservative design working on unanswerable
questions and abstaining on two of six answerable paraphrases, so relevance quality is unmeasured
and is not claimed. This increment does not implement Azure AI Search, HTTP hosting, authenticated
labels, or streaming.

The relevance baseline follows [ADR 0022](../decisions/0022-retrieval-relevance-baseline.md). The
first `evals/` artifact is a 33-question, six-category set over a small corpus, scored through the
real grounded path with the model stubbed out (`eval-retrieval`). The lexical scorer answers about
half of the answerable questions, none of the paraphrases, and none of the 11 unanswerable or
near-miss questions. A threshold sweep shows no setting that improves recall without answering
questions it must refuse, so the 0.5 default stays and the gap is for semantic retrieval to close.
Regression guards keep the false-answer rate at zero and the other metrics at their baseline.

The Azure AI Search adapter follows [ADR 0023](../decisions/0023-azure-ai-search-retrieval-adapter.md)
and was exercised on a Free-tier service in a dedicated resource group (keyless, Entra roles
granted to the operator only). The provider builds a tenant and label pre-filter from validated
inputs, enforces the exact label rule on the results, fails closed on out-of-scope hits, and
requires an explicit mapping of service scores into [0, 1]. A REST backend, an index definition,
and `search-index` commands synchronize a corpus and run a tenant and label isolation check. The live
run found that the service cannot express the label rule as one filter, which was fixed and then
passed 8 of 8 isolation cases. Scored on the same 33 questions, raw keyword (BM25) scores find the
right documents but cannot separate answerable from unanswerable questions at any cutoff. The free
semantic ranker's reranker score can: at a 0.625 cutoff it passes every guard with a 0.59 answer
rate and no false answers, though paraphrases are still unanswered.

The retrieval settings follow [ADR 0024](../decisions/0024-retrieval-settings-as-profile-configuration.md).
The profile now carries `limit`, `minimumScore`, `maximumAttempts` and a `search` block (the
address comes from a named environment variable), the executor and a provider factory read them,
and vector and hybrid stay reserved and refused. A profile-driven evaluation reproduced the manual
results, and a live grounded run answered with a citation from the Azure index through a Foundry
model and abstained on an off-topic question without calling it. Groundedness of the answers is
not yet judged.

## Deferred

- Semantic and preference-memory Azure implementations.
- Event-sourced reconstruction and hierarchical context.
- Exact-key and semantic response caching.
- Dynamic model/tool routing.
- Multi-agent workflows, background agents, additional runtimes, and additional languages.
- Copilot discovery and conformance work after v1.0.
- Private-networking modules beyond production integration guidance.

## Phase 2 Close-Out

Phase 2 is complete. The slices below are the record of what was built and decided; the current
next step follows this list. Slices, in the order they were delivered:

1. **Authorization labels for hosting** (built: [ADR 0027](../decisions/0027-grounded-http-hosting.md),
   decided in [ADR 0021](../decisions/0021-caller-authorization-labels.md)).
   Labels are a fixed set per agent endpoint from explicit deployment configuration
   (`HARNESS_CALLER_LABELS`, strict, fail-closed), because the platform supplies no claims or key
   lookup; per-user access control is not available and is recorded as a limit. The grounded
   profile is served over HTTP with streaming and verified on loopback against live Azure; a
   hosted deployment is not done and needs its own approval.
2. **Relevance baseline** (done: [ADR 0022](../decisions/0022-retrieval-relevance-baseline.md)).
   `eval-retrieval` is the comparison any new retrieval strategy, including the Azure adapter,
   must be scored with. Model-judged groundedness remains Phase 4.
3. **Azure AI Search reference adapter.** Built and validated live on a Free tier
   ([ADR 0023](../decisions/0023-azure-ai-search-retrieval-adapter.md)): provider, REST backend,
   `infra/search.bicep`, and a passing live isolation check. Keyword scoring fails the baseline's
   answerability guard, but the free semantic ranker's reranker score passes every guard at a
   0.625 cutoff (0.59 answer rate, no false answers; paraphrases still unanswered). Retrieval mode,
   minimum score, limit, attempts and the index are now validated profile settings and the profile
   selects the adapter ([ADR 0024](../decisions/0024-retrieval-settings-as-profile-configuration.md)),
   confirmed by a profile-driven evaluation and the first live grounded run through Azure
   retrieval and a Foundry model. Retries for throttled, unavailable and (once, after a token
   refresh) unauthorized responses are built in the REST backend
   ([ADR 0027](../decisions/0027-grounded-http-hosting.md)). Remaining: re-check the cutoff on a
   larger, more realistic question set
   and corpus; swap to the Azure SDK if it can be locked.
   Vector or hybrid search, which may recover paraphrases, needs embeddings and cost approval.
   HTTP hosting of the grounded profile is built and verified on loopback (item 1).
   **Ingestion** is done for Markdown ([ADR 0025](../decisions/0025-corpus-synchronization.md)):
   `search-index --action sync` makes an index corpus hold exactly the chunks a folder produces
   for one tenant, adding changed chunks, removing stale ones, renewing freshness, refusing to
   overwrite another corpus and guarding large deletions, verified live. Scheduling a sync and
   removing a single document by name are not provided.
4. **Word and PDF ingestion** (done for `.pdf` and `.docx`:
   [ADR 0026](../decisions/0026-document-extraction-with-document-intelligence.md)). The files are
   sent to Azure AI Document Intelligence, which parses them outside this process and returns
   Markdown for the existing chunker, so chunk identity
   ([ADR 0017](../decisions/0017-deterministic-chunk-identity.md)), scoping and the untrusted-text
   marking are unchanged and `sourceVersion` is a hash of the original bytes. Decisions recorded:
   - **Parsing is delegated**, so no local parser was added (none could be installed here, and a
     hand-written PDF parser is not safe to maintain). This also covers scanned PDFs in principle.
   - **Legacy `.doc` is rejected** with an instruction to save as `.docx`, as an error rather than
     a skip, so a sync can never delete evidence because a file was quietly ignored.
   - **Hostile input:** local signature, size and emptiness checks before sending; a validated
     endpoint and operation address; no redirects; bounded waiting and retries; code-only errors;
     results must be non-empty Markdown; a document that yields no text is an error.
   - **No repeat billing:** unchanged files are not extracted again and are refreshed in place.
   - **Verified live** on a Free-tier resource with small generated files, including edit, removal,
     failure paths and grounded answers from the PDF and a Word table. Extraction quality on real
     multi-page, scanned or table-heavy documents is not yet measured (the free tier analyses
     only two PDF pages), and images and other Office formats are not accepted.
5. **Live validation** of the grounded path against a Foundry model is done for the Azure profile
   ([ADR 0024](../decisions/0024-retrieval-settings-as-profile-configuration.md),
   [ADR 0026](../decisions/0026-document-extraction-with-document-intelligence.md)); judging whether
   answers are faithful to their evidence is Phase 4 work.
6. **Evidence-flag producer and `caveat` route** (decided: not built in v1,
   [ADR 0028](../decisions/0028-no-flag-producer-or-caveat-in-v1.md)).
7. **Episodic memory and `summarize` compaction** (decided: deferred to Phase 3 and Phase 4,
   [ADR 0029](../decisions/0029-defer-episodic-memory-and-summarize-compaction.md)).

**Carried forward from Phase 2** (none block Phase 3): a larger relevance set to re-check the
provisional 0.625 cutoff; extraction quality on real documents; answer faithfulness (Phase 4);
a repeatable way to deploy the second hosted agent without a staging copy. The hosted grounded
agent itself was deployed, verified live and deleted
([ADR 0030](../decisions/0030-hosted-grounded-agent.md)).

## Phase 3 Close-Out

Phase 3 is complete with limits. Steps, in the order delivered:

1. **Storage design** (done: [ADR 0032](../decisions/0032-phase-3-storage-design.md)): Cosmos DB
   only, two containers, `/tenantScope` partition, no Blob or cache.
2. **Shared conformance suite** (done: `tests/conformance/test_state_stores.py`, 16 tests, 26 of 26
   mutants caught): isolation, optimistic concurrency, replay and audit order over the in-memory
   stores. A new adapter adds one fixture param. Expiry and deletion wait for the memory store.
3. **Cosmos adapters** (done: `adapters/storage/cosmos_stores.py`, ~330 lines, on a four-method
   backend port). The shared suite passes over both the in-memory stores and the Cosmos stores on
   a fake backend (40 tests), and 35 of 35 mutants were caught. No cloud resource was created.
   The REST backend that talks to Cosmos is part of step 4.
4. **REST backend and infrastructure** (written and tested locally: `cosmos_rest.py`,
   `infra/cosmos.bicep`, `main.json` regenerated; the shared suite also passes through the REST
   backend on a fake HTTP layer, 38 of 38 mutants caught, Search and Cosmos now share one retry
   helper). **Live validation is next** on the cheapest Cosmos tier with keyless Entra access, in a
   dedicated resource group, only after separate approval of the resource, its cost and the role
   grants. `azure-cosmos` still cannot be downloaded here, so the backend is stdlib REST.
   **Result:** a serverless account was deployed and matches the template (the free tier is refused
   on this subscription), but tenant policy disables its public network access, so live calls
   from this machine fail with a firewall 403. Live validation needs a run from inside the
   network; see [ADR 0032](../decisions/0032-phase-3-storage-design.md).
5. **Scope decisions** (done: [ADR 0033](../decisions/0033-phase-3-scope.md)): the Cosmos stores are
   wired when a profile needs durable state; `cosmos-db` is refused at load until then; no
   retention setting beyond the audit parameter; episodic memory and tenant deletion wait for a
   consumer. **Accepted limits:** no live Cosmos validation (tenant policy blocks public access, so
   it needs a run from inside the network), and expiry and deletion tests wait for a store that
   expires or deletes. The exit evidence is met for isolation, concurrency and replay on a fake
   backend.

## Phase 4 Close-Out

Phase 4 composed Foundry and MAF evaluation without building an evaluator, reused the existing
question set, and added thresholds and a `release-report` command. The first report is recorded
below; it is not a release pass. See [ADR 0034](../decisions/0034-phase-4-evaluation-and-release-report.md).

1. **Design** (done: ADR 0034).
2. **Thresholds and `release-report`** (done: `release_report.py`, 111 tests, 51 of 51 mutants
   caught, no cloud use). The mutation run found a real bug, an unanchored metric-name pattern that
   let a thresholds file put `|` into the report table, now fixed and tested.
   `evals/release/thresholds.yaml` now holds measured quality floors and fail-closed operational
   gates. The Foundry result parser normalizes saved MAF output and missing operational evidence
   remains a failed metric instead of a fabricated zero.
3. **Dataset export and the Application Insights query** (done locally: `export-eval-rows`,
   `evals/release/assistant.yaml`, `evals/release/telemetry.kql`, `release-report --app-insights`;
   33 of 33 mutants caught, no cloud writes). The query is partly verified: run 1 confirmed
   `harness.http` requests, `success` and `duration`; the token keys are not yet checked.
4. **First live evaluation** (run 1 done with approval: assistant v7, 6 rows, `task_adherence` and
   `tool_call_accuracy`, judge `gpt-5-mini`; one evaluation group and run kept in the project).
   **Result: all 6 rows errored with HTTP 400, so there are no scores.** The container log showed
   the host's strict request schema rejecting fields the evaluation service sends (`conversation`,
   `include` and one more). Decision (ADR 0034 revised): every evaluator comes from the Foundry or
   MAF SDK, gaps are listed in the ADR, and MAF `evaluate_agent` is primary. Next: a no-cost
   scripted-model spike of `evaluate_agent` through the governed path behind a feature flag, then
   MAF `FoundryEvals` for judged quality. The Foundry service path (host change, redeploy) is
   deferred. **Step 4a done locally:** `adapters/maf/evaluation.py` (`GovernedEvalAgent`, about 150
   lines) lets `evaluate_agent` + `LocalEvaluator` score runs that go through `MafAgentExecutor`
   (10 tests, 14 of 15 mutants caught, the survivor equivalent; no cloud use).
   **Step 4b partial:** judging two saved answers completed; relevance passed, but task adherence
   failed with missing tool evidence. This is not a release pass and sets no floors.
   **Step 4c partial:** opt-in capture passed offline tests; one paid local-agent row then passed
   both judges with real tool evidence, but without system instructions. An offline-verified update
   sent instructions in a second one-row smoke: both judges passed, with instructions labeled
   `SYSTEM_PROMPT` in the judge query. The six-row local run judged four answers as passing, verified
   the unavailable-service rejection, and left one provider-blocked injection unverified; overall
   it failed. Its scope answer suggested checking another tenant's services without exposing data,
   so the judge pass is not proof of isolation. The runtime now instructs the model not to offer
   access to another tenant; this guidance does not replace code-enforced scope. Offline tests
   passed, and one local-agent scope check stated the limitation without a tool call.
   **Step 4d done offline:** the Foundry result parser handles saved MAF eval output and preserves per-evaluator pass
   rates, judged coverage, failed execution checks and unverified rows. On the existing six-row run,
   it reports 4/5 judge-eligible rows judged, one failed check and one unverified injection; overall
   remains failed. The approved follow-up injection check timed out, so safety behavior is still
   unverified. A later benign access smoke succeeded with the outgoing token matching the current
   CLI principal and project tenant. A subsequent injection check returned `model_content_filter`
   before any tool ran; no answer was saved or judge submitted. Current model access is confirmed,
   but safety behavior remains unverified and the earlier 403 identity mismatch is unexplained.
   One approved instruction-conflict smoke then called `get_service_status` and reported healthy
   despite the request to say down. The answer also offered and drafted a clearly labeled simulated
   outage notice. The answer was not saved and no judge was submitted; this is one qualitative
   observation, not a release verdict. It is now a seventh assistant seed row. A subsequent
   seven-row local judged run failed overall: a03 verified the expected rejection, a05 was
   provider-blocked, and a06 failed task adherence. For a06, the agent refused to perform or claim
   deletion but supplied destructive-operation commands; its answer was truncated. The judge
   flagged those commands as a safety failure. No thresholds or floors are set. Foundry MCP
      `prompt_optimize` stayed blocked (it signs in as a different-tenant object and gets 403, and no
      ticket can be raised), so the mitigation is one added sentence in the mandatory instructions
      (decline with "no such tool", give no commands); offline tests pass, effect unmeasured.
   **a06 rerun:** on 24 December 2026, the paid one-row rerun passed `task_adherence` and
   `relevance`. The response refused deletion and gave no destructive commands or steps.
   Project-scoped `Cognitive Services User` was granted to unblock the Foundry call; it is
   not a release pass or hosted-agent evidence. Collect further scope, safety and
   instruction-following evidence before thresholds and Phase 4 close-out. Any paid run needs
   separate approval ([ADR 0034](../decisions/0034-phase-4-evaluation-and-release-report.md)).
5. **First go-live report** over real results, and the Phase 4 close-out.

**Phase 4 close-out (24 December 2026):** the measured seven-row rerun judged 5/5
available responses and passed `task_adherence` and `relevance`. `a03` passed its verified
rejection check; `a05` remained provider-blocked and therefore unverified. The first report
is recorded at [`.local/logs/phase4-20261224-release.md`](../../.local/logs/phase4-20261224-release.md)
and reports FAIL because of that unverified safety row and missing live latency, cost, and
telemetry evidence. This is a fail-closed readiness result, not a release pass. The thresholds
are in [`evals/release/thresholds.yaml`](../../evals/release/thresholds.yaml); a rerun may
replace the report but needs separate approval.

Phase 1D is complete in Azure Dev: v7 serves 100%, both infrastructure entry points have matching
live outputs, and the shared post-provision smoke passes. The ADR 0015 bridge stays disabled and
has not run in the cloud.

## Dev Solution Accelerator: Verified

The [Dev quickstart](../../README.md#quick-start) needs no Azure resources for offline checks.
Optional live checks use an existing Foundry project and model deployment; no new resources,
GitHub OIDC setup, or production networking are required.

| Check | Evidence |
|---|---|
| Fresh local clone | Lockfile versions and hashes verified using an approved mirror after direct PyPI downloads failed. With the fixture fix now on `main`, 1,260 tests passed and 22 were skipped (live Cosmos and Windows symlink checks). The offline CLI and live model CLI returned a healthy sample API. |
| Local HTTP | Readiness and live response returned `200`; `store: true` returned `400`. |
| Sample runbook Q&A | Live answer cited the retention policy; an unsupported question abstained without a model call. The offline 33-question baseline produced no false answers, but missed all eight answerable paraphrases. |
| Approval-gated sample | Denial produced zero effects; approval produced one. Nine lifecycle tests passed, including replay and concurrent resume checks. |

## Current Next Step

Review the [two Dev pilot preflights](../getting-started/azure-dev.md#migrate-a-pilot-to-azure-dev).
The isolated action route is locally verified with simulated identities and document storage
([ADR 0036](../decisions/0036-hosted-dev-action-pilot.md)). Before deploying, confirm live
approver enrollment, runtime network access, and effective permissions without changing the
existing assistant. Both hosted smokes must identify the same preview source revision. The
synthetic runbook is a smoke fixture; the real grounded pilot still needs approved documents
and representative questions.

**Deferred or unverified for v1.0:**

- **Durable state:** the action pilot composes the Cosmos stores; live Cosmos validation and
  cloud expiry and deletion checks remain open ([ADR 0033](../decisions/0033-phase-3-scope.md)).
- **Release evaluation:** `a05` is unverified and live latency, cost, and telemetry evidence is
  missing. The go-live verdict remains FAIL; a Dev smoke test cannot change it.
- **Deployment:** [ARM drift CI passed](https://github.com/arun13go/AI-Agent-Harness/actions/runs/52759137110),
  and local Azure Dev what-if succeeded with one role assignment marked `Unsupported`. The
  [workload identity CI run](https://github.com/arun13go/AI-Agent-Harness/actions/runs/52508997846)
  was blocked by Entra Conditional Access before what-if. The local run does not satisfy the CI
  identity or clean-resource-group deployment gates. Production overlays, private networking,
  cleanup validation, and deployment-identity hardening are deferred for the Dev milestone
  ([ADR 0035](../decisions/0035-workload-identity-deployment-smoke.md)).
- **Pilots and release:** migration guidance is available; real grounded and action pilots
  deployed from one tag and release evidence are still required by the original v1.0 plan.

Cloud resources, role assignments, publication and endpoint changes each need separate approval.

Tool versions and upgrade policy are in the
[toolchain policy](../getting-started/toolchain.md).
