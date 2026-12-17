#!/usr/bin/env bash
# À lancer depuis le dépôt avec Bash. Le propriétaire fait l'amorçage une fois.
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS2_ARG_CONV_EXCL='*' AZURE_CORE_ONLY_SHOW_ERRORS=true
export TEAM=${TEAM:-iris} LOCATION=${LOCATION:-francecentral}
: "${AZURE_SUBSCRIPTION_ID:?Identifiant de l abonnement étudiant requis}"
: "${REPOSITORY:?Format compte/depot}" "${ALERT_EMAIL:?Adresse de notification requise}"
[[ "$TEAM" =~ ^[a-z][a-z0-9]{1,10}$ ]] || { echo "TEAM : 2 à 11 minuscules/chiffres"; exit 1; }
MODE=${1:-bootstrap}
az account set --subscription "$AZURE_SUBSCRIPTION_ID"
PY=${PYTHON:-python3}
command -v "$PY" >/dev/null || PY=python
SUFFIX=$( "$PY" -c 'import hashlib,sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest()[:8])' "$AZURE_SUBSCRIPTION_ID-$TEAM")
export RG="rg-projet-$TEAM" ST="st${TEAM}${SUFFIX}" FUNC="func-$TEAM-$SUFFIX" ACA="api-$TEAM-$SUFFIX"
export LAW="log-$TEAM" AI="appi-$TEAM" PLAN="flex-$TEAM" ENV_NAME="cae-$TEAM"
export RG_ID="/subscriptions/$AZURE_SUBSCRIPTION_ID/resourceGroups/$RG"
ARM="https://management.azure.com$RG_ID/providers"
export IMAGE=${IMAGE:-ghcr.io/${REPOSITORY,,}/api:1.0.0}
mkdir -p .deploy
# Les fichiers temporaires et les détails de compte sont exclus de Git.
put() {
  "$PY" infra/resources.py "$1" > ".deploy/$1.json"
  az rest --method put --url "$2" --body "@.deploy/$1.json" -o none
}
role() {
  local principal=$1 type=$2 name=$3 scope=$4
  if [[ -z "$(az role assignment list --scope "$scope" --query "[?principalId=='$principal' && roleDefinitionName=='$name'].id | [0]" -o tsv)" ]]; then
    az role assignment create --assignee-object-id "$principal" --assignee-principal-type "$type" --role "$name" --scope "$scope" -o none
  fi
}
storage_args=(--account-name "$ST" --auth-mode login)
if [[ "$MODE" == "finish" ]]; then
  # Azure valide l'existence du dispatcher à la création de l'abonnement.
  ST_ID="$RG_ID/providers/Microsoft.Storage/storageAccounts/$ST"
  FUNC_ID="$RG_ID/providers/Microsoft.Web/sites/$FUNC"
  az eventgrid system-topic create -g "$RG" -n "events-$TEAM" -l "$LOCATION" --source "$ST_ID" --topic-type Microsoft.Storage.StorageAccounts --tags projet=dscc equipe="$TEAM" -o none
  az eventgrid system-topic event-subscription create -g "$RG" --system-topic-name "events-$TEAM" -n input-created \
    --endpoint-type azurefunction --endpoint "$FUNC_ID/functions/dispatcher" \
    --included-event-types Microsoft.Storage.BlobCreated --subject-begins-with /blobServices/default/containers/input/blobs/ -o none
  FUNC_HOST=$(az functionapp show -g "$RG" -n "$FUNC" --query defaultHostName -o tsv)
  "$PY" -c 'from pathlib import Path; import sys; p=Path("web/index.html"); Path(".deploy/index.html").write_text(p.read_text(encoding="utf-8").replace("http://localhost:7071/api/recent", "https://" + sys.argv[1] + "/api/recent"), encoding="utf-8")' "$FUNC_HOST"
  az storage blob upload-batch "${storage_args[@]}" -d '$web' -s web --pattern '*' --overwrite -o none
  az storage blob upload "${storage_args[@]}" -c '$web' -n index.html -f .deploy/index.html --content-type text/html --overwrite -o none
  echo "Tableau de bord : $(az storage account show -g "$RG" -n "$ST" --query primaryEndpoints.web -o tsv)"
  exit 0
fi
[[ "$MODE" == "bootstrap" ]] || { echo "Usage : deploy.sh bootstrap|finish"; exit 2; }
# Garde-fou : une relance ne doit pas adopter un groupe d'un autre projet.
if [[ "$(az group exists -n "$RG")" == "true" ]]; then
  [[ "$(az group show -n "$RG" --query tags.projet -o tsv)" == dscc && "$(az group show -n "$RG" --query location -o tsv)" == "$LOCATION" ]] || { echo "Groupe existant incompatible"; exit 1; }
fi
az group create -g "$RG" -l "$LOCATION" --tags projet=dscc equipe="$TEAM" -o none
put budget "$ARM/Microsoft.Consumption/budgets/budget-$TEAM?api-version=2023-11-01"
for ns in Microsoft.Web Microsoft.App Microsoft.EventGrid Microsoft.Insights Microsoft.OperationalInsights Microsoft.ManagedIdentity Microsoft.Storage; do
  az provider register -n "$ns" --wait -o none
done
# Cinq familles de services avec Table ; Cosmos Free Tier est un second mode explicite.
export COSMOS_ENDPOINT=""
if [[ "${DATABASE:-table}" == "cosmos" ]]; then
  az provider register -n Microsoft.DocumentDB --wait -o none
  COSMOS="cosmos-$TEAM-$SUFFIX"
  az cosmosdb create -g "$RG" -n "$COSMOS" --enable-free-tier true --locations regionName="$LOCATION" failoverPriority=0 isZoneRedundant=False --tags projet=dscc equipe="$TEAM" -o none
  az cosmosdb sql database create -g "$RG" -a "$COSMOS" -n pipeline --throughput 400 -o none
  az cosmosdb sql container create -g "$RG" -a "$COSMOS" -d pipeline -n inferences --partition-key-path /fileName -o none
  COSMOS_ENDPOINT=$(az cosmosdb show -g "$RG" -n "$COSMOS" --query documentEndpoint -o tsv)
fi
az storage account create -g "$RG" -n "$ST" -l "$LOCATION" --sku Standard_LRS --kind StorageV2 --access-tier Hot \
  --min-tls-version TLS1_2 --allow-blob-public-access false --tags projet=dscc equipe="$TEAM" -o none
ST_ID=$(az storage account show -g "$RG" -n "$ST" --query id -o tsv)
# oid du propriétaire connecté : lecture locale du jeton ARM, aucun appel Graph dans le tenant école.
OWNER=$(az account get-access-token --query accessToken -o tsv | "$PY" -c 'import sys,json,base64; s=sys.stdin.read().strip().split(".")[1]; print(json.loads(base64.urlsafe_b64decode(s+"==="))["oid"])')
for data_role in "Storage Blob Data Contributor" "Storage Queue Data Contributor" "Storage Table Data Contributor"; do role "$OWNER" User "$data_role" "$ST_ID"; done
az storage account blob-service-properties update -g "$RG" -n "$ST" --enable-versioning true -o none
# L'attribution de rôle peut mettre quelques minutes à atteindre le plan de données.
for attempt in {1..30}; do
  if az storage container create "${storage_args[@]}" -n input -o none 2>/dev/null; then break; fi
  sleep 10
done
for c in input output rejected models packages; do az storage container create "${storage_args[@]}" -n "$c" -o none; done
az storage queue create "${storage_args[@]}" -n inference-requests -o none
if [[ -z "$COSMOS_ENDPOINT" ]]; then az storage table create "${storage_args[@]}" -n inferences -o none; fi
az storage blob service-properties update --account-name "$ST" --auth-mode login --static-website --index-document index.html -o none
az storage blob upload "${storage_args[@]}" -c models -n model-1.0.0.onnx -f model/model-1.0.0.onnx --overwrite -o none
export WEB_URL=$(az storage account show -g "$RG" -n "$ST" --query primaryEndpoints.web -o tsv)
# Un seul espace explicitement plafonné, commun à l'API et aux Functions.
az monitor log-analytics workspace create -g "$RG" -n "$LAW" -l "$LOCATION" --quota 0.2 --tags projet=dscc equipe="$TEAM" -o none
put insights "$ARM/Microsoft.Insights/components/$AI?api-version=2020-02-02"
AI_CONNECTION=$(az rest --url "$ARM/Microsoft.Insights/components/$AI?api-version=2020-02-02" --query properties.ConnectionString -o tsv)
export AI_CONNECTION
LAW_CUSTOMER=$(az monitor log-analytics workspace show -g "$RG" -n "$LAW" --query customerId -o tsv)
LAW_KEY=$(az monitor log-analytics workspace get-shared-keys -g "$RG" -n "$LAW" --query primarySharedKey -o tsv)
az containerapp env create -g "$RG" -n "$ENV_NAME" -l "$LOCATION" --logs-destination log-analytics --logs-workspace-id "$LAW_CUSTOMER" --logs-workspace-key "$LAW_KEY" --tags projet=dscc equipe="$TEAM" -o none
unset LAW_KEY
export ENV_ID="$RG_ID/providers/Microsoft.App/managedEnvironments/$ENV_NAME"
put container "$ARM/Microsoft.App/containerApps/$ACA?api-version=2024-03-01"
for attempt in {1..45}; do
  fqdn=$(az containerapp show -g "$RG" -n "$ACA" --query properties.configuration.ingress.fqdn -o tsv)
  [[ -n "$fqdn" ]] && break
  sleep 5
done
: "${fqdn:?Vérifier la visibilité publique de l image GHCR}"
export API_URL="https://$fqdn"
put plan "$ARM/Microsoft.Web/serverfarms/$PLAN?api-version=2024-04-01"
put functions "$ARM/Microsoft.Web/sites/$FUNC?api-version=2024-04-01"
FUNC_PID=$(az functionapp identity show -g "$RG" -n "$FUNC" --query principalId -o tsv)
role "$FUNC_PID" ServicePrincipal "Storage Blob Data Owner" "$ST_ID"
role "$FUNC_PID" ServicePrincipal "Storage Queue Data Contributor" "$ST_ID"
if [[ -z "$COSMOS_ENDPOINT" ]]; then role "$FUNC_PID" ServicePrincipal "Storage Table Data Contributor" "$ST_ID"
else
  CROLE=00000000-0000-0000-0000-000000000002
  if [[ -z "$(az cosmosdb sql role assignment list -g "$RG" -a "$COSMOS" --query "[?principalId=='$FUNC_PID'].id | [0]" -o tsv)" ]]; then
    az cosmosdb sql role assignment create -g "$RG" -a "$COSMOS" --scope / --principal-id "$FUNC_PID" --role-definition-id "$CROLE" -o none
  fi
fi
# L'identité fédérée de GitHub ne reçoit aucun droit d'attribution de rôles.
IDENTITY="id-github-$TEAM"
az identity create -g "$RG" -n "$IDENTITY" -l "$LOCATION" --tags projet=dscc equipe="$TEAM" -o none
GIT_PID=$(az identity show -g "$RG" -n "$IDENTITY" --query principalId -o tsv)
role "$GIT_PID" ServicePrincipal Contributor "$RG_ID"
SUBJECT="repo:$REPOSITORY:environment:production"
if [[ "${PRIVATE_REPO:-false}" == true ]]; then SUBJECT="repo:$REPOSITORY:ref:refs/heads/main"; fi
SUBJECT="${GITHUB_SUBJECT:-$SUBJECT}"
if az identity federated-credential show -g "$RG" --identity-name "$IDENTITY" -n github-main -o none 2>/dev/null; then
  az identity federated-credential update -g "$RG" --identity-name "$IDENTITY" -n github-main \
    --issuer https://token.actions.githubusercontent.com --subject "$SUBJECT" --audiences api://AzureADTokenExchange -o none
else
  az identity federated-credential create -g "$RG" --identity-name "$IDENTITY" -n github-main \
    --issuer https://token.actions.githubusercontent.com --subject "$SUBJECT" --audiences api://AzureADTokenExchange -o none
fi
az monitor action-group create -g "$RG" -n "mail-$TEAM" --short-name iris --action email etudiant "$ALERT_EMAIL" --tags projet=dscc equipe="$TEAM" -o none
export ACTION_ID="$RG_ID/providers/Microsoft.Insights/actionGroups/mail-$TEAM"
put alert "$ARM/Microsoft.Insights/scheduledQueryRules/erreurs-$TEAM?api-version=2023-12-01"
echo "Variables GitHub : RG=$RG  ACA=$ACA  FUNC=$FUNC"
echo "AZURE_CLIENT_ID=$(az identity show -g "$RG" -n "$IDENTITY" --query clientId -o tsv)"
echo "AZURE_TENANT_ID=$(az account show --query tenantId -o tsv)"
echo "AZURE_SUBSCRIPTION_ID=$AZURE_SUBSCRIPTION_ID"
echo "API=$API_URL  SITE=$WEB_URL  STOCKAGE=$ST"
