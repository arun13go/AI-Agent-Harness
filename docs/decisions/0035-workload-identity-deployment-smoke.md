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

## Configure and troubleshoot OIDC

In the GitHub `azure-dev` environment, set secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and
`AZURE_SUBSCRIPTION_ID`, and variables `AZURE_LOCATION`, `AZURE_RESOURCE_GROUP`,
`AZURE_AI_ACCOUNT_NAME`, `AZURE_AI_PROJECT_NAME` and `AZURE_AI_MODEL_DEPLOYMENT_NAME`.
Grant the selected identity the Azure permissions needed for the subscription what-if.

On the Entra application or user-assigned managed identity identified by `AZURE_CLIENT_ID`,
configure a federated identity credential with issuer `https://token.actions.githubusercontent.com`,
audience `api://AzureADTokenExchange`, and the **exact** subject shown in the Azure login
step's `subject claim` log. For an environment job it ends in `:environment:azure-dev`; GitHub
may include immutable owner and repository IDs in the subject, so do not assume the older
name-only format. Restrict the `azure-dev` environment to trusted branches and reviewers.

`AADSTS700213` means the presented assertion did not match a credential. Compare all three
fields on the correct identity, add or correct the credential, and rerun the workflow.
This requires an Azure administrator; changing the workflow alone cannot update Entra trust.
