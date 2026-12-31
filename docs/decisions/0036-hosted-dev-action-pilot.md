# ADR 0036: Isolated hosted Dev action pilot

- **Status:** Accepted for local verification; cloud proof pending
- **Builds on:** [ADR 0031](0031-lightweight-by-design.md) and [ADR 0033](0033-phase-3-scope.md)

## Decision

Use the released Foundry Invocations adapter in a separate, opt-in image target. Version 1.2.0
works with the existing Core pin; include it in development tests but not the default runtime
image. The pilot exposes `propose`, `decide`, and `resume`, with no model or arbitrary tool selection.

Reuse Foundry ingress identity and the existing action lifecycle. Match an independent approver
against a deployment-owned subject allowlist. Reject self-decisions and decisions without the
reviewed proposal digest. Only the original requester can resume, and only after the approval
decision is durably audited. Trust Foundry headers only inside the isolated container; never
publish the container port independently.

For a one-person Dev smoke, proposal-only mode stores proposals and audit events but rejects
every decision and resume. It requires an empty approver allowlist and should be deployed without
marker-write permissions. Full action mode still requires a separate allowlisted approver.

Use one Dev Cosmos database with three tenant-partitioned containers: lifecycle state, append-only
audit, and removable marker effects. The fixed tool creates a payload-free marker keyed by the
lifecycle idempotency key; a failed or ambiguous marker write is not retried. Use Entra runtime
identity. Keep audit and marker permissions separate from state permissions.

## Evidence and limits

Exercise the SDK routes with simulated platform identities and the Cosmos adapters backed by
fake documents. Local verification does not establish Foundry identity forwarding, Cosmos
network access or RBAC, or container deployment. Do not deploy until these gates and the
independent approver's enrollment are reviewed.

Not built: a generic action API, approval UI, automated reconciliation, production topology,
or changes to the default assistant and its deployment.
