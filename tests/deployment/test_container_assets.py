"""Check the container contract and default registry-only deployment boundary."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from urllib.parse import unquote

import yaml

ROOT = Path(__file__).parents[2]


def test_manual_workload_identity_workflow_is_secretless_and_drift_checked() -> None:
    workflow = (ROOT / ".github/workflows/deployment-smoke.yml").read_text()
    assert "workflow_dispatch:" in workflow
    assert "id-token: write" in workflow
    assert "azure/login@514eba5804f0f7e4d1ff10eb33856fe14bc5f3f2" in workflow
    assert "client-id: ${{ secrets.AZURE_CLIENT_ID }}" in workflow
    assert "tenant-id: ${{ secrets.AZURE_TENANT_ID }}" in workflow
    assert "subscription-id: ${{ secrets.AZURE_SUBSCRIPTION_ID }}" in workflow
    assert "az deployment sub what-if" in workflow
    assert "az bicep build" in workflow
    assert "mkdir -p .local" in workflow
    assert "cmp .local/main.json infra/main.json" in workflow


def test_what_if_passes_registration_config_as_json_null() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/deployment-smoke.yml").read_text())
    steps = workflow["jobs"]["workload-identity-what-if"]["steps"]
    script = next(step["run"] for step in steps if step.get("name") == "Run subscription what-if")
    args = shlex.split(script.split("az deployment sub what-if", 1)[1].replace("\\\n", " "))
    parameters = args[args.index("--parameters") + 1 :]

    assert json.loads(parameters[0]) == {"registrationConfig": {"value": None}}
    assert not any(arg.startswith("registrationConfig=") for arg in parameters[1:])


def test_workload_identity_login_failure_points_to_trust_setup() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/deployment-smoke.yml").read_text())
    steps = workflow["jobs"]["workload-identity-what-if"]["steps"]
    login = next(step for step in steps if step.get("name") == "Authenticate with GitHub OIDC")
    diagnostic = next(step for step in steps if step.get("name") == "Explain Azure login failure")

    assert login["id"] == "azure-login"
    assert diagnostic["if"] == "${{ failure() && steps.azure-login.outcome == 'failure' }}"
    assert "AADSTS700213" in diagnostic["run"]
    assert "docs/decisions/0035-workload-identity-deployment-smoke.md" in diagnostic["run"]


def test_manifest_selects_foundry_container_protocol_and_runtime_environment() -> None:
    manifest = yaml.safe_load((ROOT / "azure.yaml").read_text())
    assert manifest["infra"]["provider"] == "bicep"
    assert set(manifest["services"]) == {"harness"}
    service = manifest["services"]["harness"]
    assert service["host"] == "azure.ai.agent"
    assert service["kind"] == "hosted"
    assert service["language"] == "docker"
    assert "codeConfiguration" not in service
    assert service["docker"] == {
        "path": "Dockerfile",
        "context": ".",
        "remoteBuild": True,
    }
    assert service["protocols"] == [{"protocol": "responses", "version": "2.0.0"}]
    assert service["agentEndpoint"] == {
        "versionSelector": {
            "versionSelectionRules": [
                {
                    "type": "FixedRatio",
                    "agentVersion": "7",
                    "trafficPercentage": 100,
                }
            ]
        }
    }
    variables = {item["name"]: item["value"] for item in service["environmentVariables"]}
    assert "HARNESS_ALLOWED_FOUNDRY_USERS" not in variables
    assert variables["AZURE_AI_MODEL_DEPLOYMENT_NAME"] == "${AZURE_AI_MODEL_DEPLOYMENT_NAME}"
    assert "FOUNDRY_PROJECT_ENDPOINT" not in variables
    assert "APPLICATIONINSIGHTS_CONNECTION_STRING" not in variables
    assert not any(name.startswith(("FOUNDRY_", "AGENT_")) for name in variables)
    assert "FOUNDRY_HOSTING_ENVIRONMENT" not in variables
    assert "FOUNDRY_AGENT_TENANT_ID" not in variables


def test_image_carries_every_shipped_profile_a_second_hosted_agent_may_select() -> None:
    allowed = (ROOT / ".dockerignore").read_text().splitlines()
    for profile in ("assistant.yaml", "grounded-assistant.yaml"):
        assert (ROOT / "config" / "profiles" / profile).is_file()
        assert f"!config/profiles/{profile}" in allowed


def test_container_defaults_to_guarded_nonroot_production_runtime() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "python:3.12.13-slim-bookworm" in dockerfile
    assert "ghcr.io/astral-sh/uv:0.11.15" in dockerfile
    assert "uv sync --frozen --no-dev --no-editable" in dockerfile
    assert "USER 10001:10001" in dockerfile
    assert 'CMD ["--hosted", "--telemetry-exporter", "application-insights"]' in dockerfile
    assert (
        'ENTRYPOINT ["/app/.venv/bin/python", "-m", "agent_harness.app.agent_http_server"]'
        in dockerfile
    )
    assert "EXPOSE 8088" in dockerfile
    assert "/readiness" in dockerfile
    assert "COPY . ." not in dockerfile


def test_generated_template_preserves_existing_project_and_limits_new_resources() -> None:
    template = json.loads((ROOT / "infra/main.json").read_text())
    assert template["$schema"].endswith("subscriptionDeploymentTemplate.json#")
    assert set(template["parameters"]) == {
        "environmentName",
        "location",
        "resourceGroupName",
        "foundryAccountName",
        "foundryProjectName",
        "modelDeploymentName",
        "registrationConfig",
        "searchServiceSku",
        "searchResourceGroupName",
        "searchSemanticSearch",
        "documentIntelligenceSku",
        "cosmosSku",
        "cosmosAuditRetentionDays",
    }

    assert set(template["resources"]) == {
        "existingGroup",
        "registry",
        "registration",
        "search",
        "searchGroup",
        "searchInOwnGroup",
        "documentIntelligence",
        "documentIntelligenceInOwnGroup",
        "cosmos",
    }
    assert template["parameters"]["cosmosSku"]["defaultValue"] == "none"
    assert template["parameters"]["cosmosSku"]["allowedValues"] == ["none", "free", "serverless"]
    assert template["resources"]["cosmos"]["condition"] == (
        "[not(equals(parameters('cosmosSku'), 'none'))]"
    )
    cosmos = template["resources"]["cosmos"]["properties"]["template"]["resources"]
    [account] = [r for r in cosmos if r["type"] == "Microsoft.DocumentDB/databaseAccounts"]
    assert account["properties"]["disableLocalAuth"] is True
    containers = {
        c["properties"]["resource"]["id"]: c["properties"]["resource"]
        for c in cosmos
        if c["type"].endswith("/containers")
    }
    assert set(containers) == {"records", "audit"}
    for container in containers.values():
        assert container["partitionKey"]["paths"] == ["/tenantScope"]
    assert containers["audit"]["uniqueKeyPolicy"]["uniqueKeys"] == [{"paths": ["/eventId"]}]
    audit_role = next(r for r in cosmos if r["type"].endswith("/sqlRoleDefinitions"))
    actions = audit_role["properties"]["permissions"][0]["dataActions"]
    assert not any(action.endswith(("replace", "upsert", "delete", "*")) for action in actions)
    assert {"AZURE_COSMOS_ENDPOINT", "AZURE_COSMOS_NAME"} <= set(template["outputs"])
    assert template["parameters"]["searchServiceSku"]["defaultValue"] == "none"
    assert template["parameters"]["documentIntelligenceSku"]["defaultValue"] == "none"
    assert template["parameters"]["documentIntelligenceSku"]["allowedValues"] == [
        "none",
        "F0",
        "S0",
    ]
    assert template["parameters"]["searchResourceGroupName"]["defaultValue"] == ""
    assert template["parameters"]["searchSemanticSearch"]["defaultValue"] == "disabled"
    assert "useOwnGroup" in template["variables"]
    assert template["resources"]["searchGroup"]["condition"] == "[variables('useOwnGroup')]"
    assert template["resources"]["searchInOwnGroup"]["condition"] == (
        "[and(not(equals(parameters('searchServiceSku'), 'none')), variables('useOwnGroup'))]"
    )
    assert template["resources"]["search"]["condition"] == (
        "[and(not(equals(parameters('searchServiceSku'), 'none')), not(variables('useOwnGroup')))]"
    )
    assert template["resources"]["documentIntelligence"]["condition"] == (
        "[and(not(equals(parameters('documentIntelligenceSku'), 'none')), "
        "not(variables('useOwnGroup')))]"
    )
    assert template["resources"]["documentIntelligenceInOwnGroup"]["condition"] == (
        "[and(not(equals(parameters('documentIntelligenceSku'), 'none')), "
        "variables('useOwnGroup'))]"
    )
    document_template = template["resources"]["documentIntelligence"]["properties"]["template"]
    [document_account] = document_template["resources"]
    assert document_account["type"] == "Microsoft.CognitiveServices/accounts"
    assert document_account["kind"] == "FormRecognizer"
    assert document_account["properties"]["disableLocalAuth"] is True
    assert document_account["properties"]["customSubDomainName"] == "[parameters('name')]"
    assert document_template["parameters"]["sku"]["allowedValues"] == ["F0", "S0"]
    assert {"AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT", "AZURE_DOCUMENT_INTELLIGENCE_NAME"} <= set(
        template["outputs"]
    )
    nested = template["resources"]["search"]["properties"]["template"]["resources"]
    [search] = [entry for entry in nested if entry["type"] == "Microsoft.Search/searchServices"]
    assert search["type"] == "Microsoft.Search/searchServices"
    assert search["properties"]["disableLocalAuth"] is True
    assert search["properties"]["semanticSearch"] == "[parameters('semanticSearch')]"
    nested_parameters = template["resources"]["search"]["properties"]["template"]["parameters"]
    assert nested_parameters["semanticSearch"]["defaultValue"] == "disabled"
    assert nested_parameters["semanticSearch"]["allowedValues"] == ["disabled", "free"]
    assert search["properties"]["replicaCount"] == 1
    assert search["properties"]["partitionCount"] == 1
    assert template["parameters"]["registrationConfig"]["nullable"] is True
    assert template["resources"]["registration"]["condition"] == (
        "[not(equals(parameters('registrationConfig'), null()))]"
    )
    assert template["resources"]["existingGroup"]["existing"] is True
    resources = template["resources"]["registry"]["properties"]["template"]["resources"]
    assert set(resources) == {"account", "project", "connection", "registry"}
    assert resources["account"]["existing"] is True
    assert resources["project"]["existing"] is True
    assert resources["connection"]["properties"]["authType"] == "AAD"
    parameters = resources["registry"]["properties"]["parameters"]
    assert parameters["acrSku"]["value"] == "Basic"
    assert parameters["acrAdminUserEnabled"]["value"] is False
    assert parameters["anonymousPullEnabled"]["value"] is False
    assert parameters["roleAssignments"]["value"] == [
        {
            "principalId": "[reference('project', '2025-06-01', 'full').identity.principalId]",
            "principalType": "ServicePrincipal",
            "roleDefinitionIdOrName": "AcrPull",
        }
    ]
    assert template["outputs"]["AZURE_AI_MODEL_DEPLOYMENT_NAME"]["value"] == (
        "[parameters('modelDeploymentName')]"
    )


def test_template_exposes_outputs_needed_by_shared_registration_step() -> None:
    template = json.loads((ROOT / "infra/main.json").read_text())
    required = {
        "AZURE_RESOURCE_GROUP",
        "AZURE_CONTAINER_REGISTRY_NAME",
        "AZURE_CONTAINER_REGISTRY_ENDPOINT",
        "AZURE_AI_PROJECT_ID",
        "AZURE_AI_PROJECT_ENDPOINT",
        "FOUNDRY_PROJECT_ENDPOINT",
        "AZURE_AI_MODEL_DEPLOYMENT_NAME",
    }
    assert required <= set(template["outputs"])


def test_deploy_to_azure_button_targets_the_generated_subscription_template() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    prefix = "https://portal.azure.com/#create/Microsoft.Template/uri/"
    buttons = re.findall(re.escape(prefix) + r"([^)\s]+)\)", readme)
    assert len(buttons) == 1
    target = unquote(buttons[0])
    assert target == (
        "https://raw.githubusercontent.com/arun13go/AI-Agent-Harness/main/infra/main.json"
    )
    assert (ROOT / target.rsplit("/main/", 1)[1]).is_file()
    template = json.loads((ROOT / "infra/main.json").read_text())
    assert template["$schema"].endswith("subscriptionDeploymentTemplate.json#")
