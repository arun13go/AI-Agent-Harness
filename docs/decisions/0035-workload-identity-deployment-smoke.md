# ADR 0035: Manual Workload Identity Deployment Smoke

## Status

Accepted

## Decision

Add a manual GitHub Actions deployment-smoke job that authenticates to Azure with GitHub OIDC
workload identity. The job compares the generated ARM artifact to canonical Bicep and runs a
subscription-scoped `az deployment sub what-if` against an existing resource group. It provisions
nothing and explicitly passes `registrationConfig` as JSON null.

## Reason

Phase 5 needs CI evidence without client secrets or reusable cloud credentials in the repository.
OIDC and what-if provide a bounded first slice: identity, ARM parity, parameter binding and planned
changes can be checked before a real deployment.

## Evidence

- The workflow uses `id-token: write` and the Azure login OIDC inputs.
- All customer resource names and locations come from GitHub environment variables.
- Subscription, tenant and client identifiers remain GitHub secrets.
- A static test rejects embedded credentials and registration-bridge invocation.

## Limits

- This does not create or update Azure resources.
- Private networking, workload-identity application deployment, cleanup and production overlays
  remain separate approved slices.
- OIDC federation and repository environment variables must be configured outside this template.
