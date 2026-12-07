"""Corps JSON des commandes az rest. Les valeurs du compte viennent de deploy.sh."""
import json
import os
import sys
from datetime import date

e = os.environ
kind = sys.argv[1]
rg = "/subscriptions/" + e["AZURE_SUBSCRIPTION_ID"] + "/resourceGroups/" + e["RG"]
loc = e["LOCATION"]
tags = {"projet": "dscc", "equipe": e["TEAM"]}
base = {"location": loc, "tags": tags}
ai = rg + "/providers/Microsoft.Insights/components/" + e["AI"]
law = rg + "/providers/Microsoft.OperationalInsights/workspaces/" + e["LAW"]
if kind == "budget":
    notifications = {f"seuil{n}": {"enabled": True, "operator": "GreaterThanOrEqualTo", "threshold": n,
                                   "thresholdType": "Actual", "contactEmails": [e["ALERT_EMAIL"]]}
                     for n in (20, 50, 80)}
    body = {"properties": {"category": "Cost", "amount": float(e.get("BUDGET_AMOUNT", "25")),
            "timeGrain": "Monthly", "timePeriod": {"startDate": date.today().replace(day=1).isoformat()},
            "notifications": notifications}}
elif kind == "insights":
    body = {**base, "kind": "web", "properties": {"Application_Type": "web", "WorkspaceResourceId": law}}
elif kind == "plan":
    body = {**base, "kind": "functionapp", "sku": {"tier": "FlexConsumption", "name": "FC1"},
            "properties": {"reserved": True}}
elif kind == "functions":
    settings = {"AzureWebJobsStorage__accountName": e["ST"], "AzureWebJobsStorage__credential": "managedidentity",
                "STORAGE_NAME": e["ST"], "API_URL": e["API_URL"],
                "APPLICATIONINSIGHTS_CONNECTION_STRING": e["AI_CONNECTION"]}
    if e.get("COSMOS_ENDPOINT"):
        settings["COSMOS_ENDPOINT"] = e["COSMOS_ENDPOINT"]
    config = {"runtime": {"name": "python", "version": "3.12"},
              "scaleAndConcurrency": {"maximumInstanceCount": 40, "instanceMemoryMB": 512},
              "deployment": {"storage": {"type": "blobContainer",
                  "value": "https://" + e["ST"] + ".blob.core.windows.net/packages",
                  "authentication": {"type": "SystemAssignedIdentity"}}}}
    body = {**base, "kind": "functionapp,linux", "identity": {"type": "SystemAssigned"}, "properties": {
        "serverFarmId": rg + "/providers/Microsoft.Web/serverfarms/" + e["PLAN"],
        "httpsOnly": True, "functionAppConfig": config, "siteConfig": {
            "minTlsVersion": "1.2", "ftpsState": "Disabled", "cors": {"allowedOrigins": [e["WEB_URL"].rstrip("/")]},
            "appSettings": [{"name": k, "value": v} for k, v in settings.items()]}}}
elif kind == "container":
    probes = [{"type": probe, "httpGet": {"path": "/health", "port": 8000, "scheme": "HTTP"},
               "periodSeconds": 10, "failureThreshold": 6} for probe in ("Liveness", "Readiness")]
    container = {"name": "api", "image": e["IMAGE"], "resources": {"cpu": 0.25, "memory": "0.5Gi"},
                 "probes": probes, "env": [
                     {"name": "APP_VERSION", "value": e["IMAGE"].rsplit(":", 1)[-1]},
                     {"name": "OTEL_SERVICE_NAME", "value": "iris-api"},
                     {"name": "APPLICATIONINSIGHTS_CONNECTION_STRING", "secretRef": "telemetry"}]}
    body = {**base, "properties": {"managedEnvironmentId": rg + "/providers/Microsoft.App/managedEnvironments/" + e["ENV_NAME"],
            "configuration": {"activeRevisionsMode": "Single",
                "secrets": [{"name": "telemetry", "value": e["AI_CONNECTION"]}],
                "ingress": {"external": True, "targetPort": 8000, "allowInsecure": False}},
            "template": {"scale": {"minReplicas": 0, "maxReplicas": 2}, "containers": [container]}}}
elif kind == "alert":
    # Pour la démo, des mesures invalides donnent volontairement des HTTP 422.
    query = ('AppRequests | where AppRoleName == "iris-api" and Url endswith "/predict" '
             '| summarize total=count(), bad=countif(toint(ResultCode) >= 400) '
             '| where total >= 3 and 100.0 * bad / total > 20')
    body = {**base, "kind": "LogAlert", "properties": {"enabled": True, "severity": 3,
            "displayName": "Iris - taux erreurs predict > 20 %",
            "evaluationFrequency": "PT15M", "windowSize": "PT30M", "scopes": [law],
            "skipQueryValidation": True, "autoMitigate": True,
            "criteria": {"allOf": [{"query": query, "timeAggregation": "Count", "operator": "GreaterThan",
                "threshold": 0, "failingPeriods": {"numberOfEvaluationPeriods": 1, "minFailingPeriodsToAlert": 1}}]},
            "actions": {"actionGroups": [rg + "/providers/Microsoft.Insights/actionGroups/mail-" + e["TEAM"]]}}}
else:
    raise ValueError(kind)
print(json.dumps(body))
