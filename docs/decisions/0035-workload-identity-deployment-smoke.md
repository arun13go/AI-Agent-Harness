# ADR 0035: Manual Workload Identity Deployment Smoke

## Status

Accepted

## Decision

Add a manual GitHub Actions deployment-smoke job that authenticates to Azure with GitHub OIDC
workload identity. The job compares the generated ARM artifact to canonical Bicep and runs a
subscription-scoped `az deployment sub what-if` against an existing resource group. It provisions
nothing and explicitly passes `registrationConfig` as JSON null.

Runner selection uses the repository Actions variable `DEPLOYMENT_SMOKE_RUNNER`, defaulting to
`ubuntu-latest`. Tenants that restrict hosted-runner access can select a policy-approved Linux
runner with Azure CLI installed, without changing OIDC or Conditional Access.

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
- Set `DEPLOYMENT_SMOKE_RUNNER` under repository **Settings → Secrets and variables → Actions →
  Variables**, not under `azure-dev`: environment variables are unavailable during runner selection.
  Use a unique label for a trusted runner with tenant-approved outbound access.
- `AADSTS53003` during Azure login means Entra Conditional Access denied token issuance; what-if
  has not run. A tenant administrator must inspect the workload-identity sign-in logs and blocking
  policy, then approve the runner/identity configuration. Selecting a runner alone does not
  authorize access. Do not disable the policy, switch to client secrets, or retry unchanged.
