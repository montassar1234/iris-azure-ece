# Iris · Pipeline de machine learning événementiel sur Azure

Une mesure de fleur arrive sous forme de fichier JSON. Le pipeline vérifie les quatre valeurs, prédit l’espèce, archive la réponse et actualise un tableau de bord. Le même fichier peut être livré deux fois par Event Grid : une seule inférence apparaît dans le tableau pour un même nom et un même ETag.

[Schéma et flux](docs/architecture.md) · [Rapport de coûts](docs/couts.md) · [Journal de temps](docs/journal.md) · [Vidéo et soutenance](docs/demonstration.md)

## Architecture et choix

```mermaid
flowchart LR
  A["Blob input/"] --> E[Event Grid] --> D[dispatcher]
  D -->|invalide| R["Blob rejected/"]
  D -->|valide| Q[Storage Queue] --> W[worker]
  Q -. cinq échecs .-> P[File poison]
  W <-->|HTTPS| M["FastAPI sur Container Apps"]
  W --> O["Blob output/"]
  W --> T["Table Storage"] --> H["recent"] --> S["Site statique"]
```

| Brique | Choix et justification |
|---|---|
| Azure Storage | Un compte Standard LRS chaud, avec versionnage. Blob conserve les fichiers, Queue découple le traitement, Table conserve les métadonnées et le site statique utilise `$web`. Table est le repli expressément admis par le sujet et limite le projet solo à cinq familles de services Azure. Le script prend aussi en charge Cosmos DB NoSQL Free Tier, à 400 RU/s partagés, partition `/fileName`. |
| Event Grid | Un topic système écoute uniquement `BlobCreated` sous `input/`. Écrire un résultat dans `output/` ne redéclenche pas le traitement. |
| Azure Functions | Une application Python 3.12 Flex Consumption de 512 Mo réunit trois fonctions. Le dispatcher contrôle le type, les 64 Kio maximum et le schéma. Le worker appelle l’API avec un délai limite, puis écrit le résultat. La fonction HTTP renvoie les 20 observations les plus récentes. |
| Azure Container Apps | Une image FastAPI non-root contient le modèle CPU. L’API dispose de 0,25 vCPU et 0,5 Gio. Deux sondes interrogent `/health`. Elle passe à zéro réplica au repos et peut monter jusqu’à deux. |
| Azure Monitor | Application Insights reçoit les traces des Functions et la télémétrie OpenTelemetry de l’API. Log Analytics limite l’ingestion à 0,2 Go/jour. Une règle de journal envoie un e-mail au-delà de 20 % de réponses en erreur sur `/predict`, dès trois appels. |

**Région.** France Central figure dans la politique de l’abonnement étudiant consulté et dans la liste des régions Flex Consumption. Le fournisseur Container Apps y annonce ses environnements managés. L’acceptation effective d’une création dépend ensuite de la capacité disponible. Toutes les ressources régionales du projet utilisent cette région.

[INSÉRER CAPTURE D'ÉCRAN : portail Azure → Policy → Assignments → régions autorisées, puis vue d’ensemble du groupe du projet en France Central]

## Modèle et résultats locaux

Iris comporte 150 fleurs réparties également entre trois espèces. Chaque fichier contient, en centimètres, la longueur puis la largeur du sépale, puis la longueur et la largeur du pétale. Les données distribuées avec scikit-learn proviennent du jeu Iris de Fisher, publié dans le dépôt UCI sous licence CC BY 4.0. [Fiche et licence UCI](https://archive.ics.uci.edu/dataset/53/iris) · [Version des données scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_iris.html)

Une régression logistique travaille sur les quatre mesures standardisées. La séparation stratifiée (graine 42) réserve 120 fleurs à l’entraînement et 30 au test. Le classifieur de référence choisit toujours une classe majoritaire du jeu d’entraînement. Les trois classes y sont à égalité. L’exactitude mesure la proportion de réponses correctes, le F1 macro donne le même poids à chaque espèce.

| Sur les 30 fleurs de test | Exactitude | F1 macro |
|---|---:|---:|
| Référence naïve | 33,33 % | 0,167 |
| Régression logistique | 93,33 % (28/30) | 0,933 |

Le modèle déployé est `model/model-1.0.0.onnx`, **681 octets**. Il inclut la normalisation et les noms de classes. Ces résultats portent sur un petit échantillon de test. [Mesures reproductibles](model/metrics.json)

## Reproduire en local

Depuis la racine du dépôt, avec Python 3.12. Sous Windows PowerShell :

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r model/requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python model/train.py
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m uvicorn api.main:app --port 8000
```

Depuis un deuxième terminal, utiliser Bash (Git Bash sous Windows). Les quatre routes sont `GET /health`, `GET /version`, `POST /predict`, `GET /metrics`.

```bash
API=http://127.0.0.1:8000
curl -fsS "$API/health"
curl -fsS --json @examples/valide.json "$API/predict"
curl -s -o /dev/null -w '%{http_code}\n' --json @examples/invalide.json "$API/predict"
curl -fsS "$API/metrics"
```

La fleur valide donne `setosa`. Une entrée invalide ou un corps absent donne HTTP 422. La confiance est la probabilité estimée de la classe retenue. `modelMs` mesure uniquement le calcul ONNX. Les compteurs de `/metrics` concernent le réplica actif ; les métriques Azure réunissent les réplicas.

## Déploiement pas à pas

1. **Préparer le dépôt GitHub public** et y pousser ce dossier sur `main`. Dans *Actions → CI*, vérifier le lint, les tests, le contrôle d’image < 500 Mo et les deux tags GHCR (version + SHA). Ouvrir le paquet depuis le profil GitHub → Packages → paquet API → Package settings → visibilité **Public**. Tester le manifeste depuis une session Docker non authentifiée. L’environnement `production` se configure dans *Settings → Environments* avec un relecteur obligatoire. Pour une soutenance solo, autoriser l’approbation par le propriétaire si l’enseignante accepte cette modalité.
2. **Choisir l’abonnement et la région** dans Bash, depuis le dépôt. Prévoir Azure CLI, Python 3 et un compte Owner pour l’amorçage. Dans Cloud Shell, cloner le dépôt public avant de commencer. Utiliser la valeur réelle pour chaque champ demandé. Le script conserve sa sortie dans le terminal, les identifiants GitHub sont des identifiants publics de routage.

```bash
az account list -o table
read -rp "ID de l’abonnement étudiant : " AZURE_SUBSCRIPTION_ID
export AZURE_SUBSCRIPTION_ID
az account set --subscription "$AZURE_SUBSCRIPTION_ID"
az policy assignment list --disable-scope-strict-match --query "[?parameters.listOfAllowedLocations].parameters.listOfAllowedLocations.value" -o json
az functionapp list-flexconsumption-locations -o table
export TEAM=iris LOCATION=francecentral DATABASE=table
export BUDGET_AMOUNT=18  # Abonnement de la démo facturé en EUR, marge sous les 25 USD
export REPOSITORY=montassar1234/iris-azure-ece
read -rp "Adresse des alertes : " ALERT_EMAIL
export ALERT_EMAIL
bash infra/deploy.sh bootstrap
```

3. **Vérifier l’amorçage** dans le portail : groupe `rg-projet-iris`, tags, compte LRS avec versionnage, budget et seuils 20/50/80 %, workspace et plafond journalier. Les alertes du budget utilisent la devise de facturation du compte : si elle diffère de l’USD, préciser la conversion et fournir `BUDGET_AMOUNT` avant l’amorçage pour conserver l’enveloppe de 25 $. Le plafond d’ingestion et le budget réduisent les dépenses ; un budget reste un mécanisme d’alerte.
   
   [INSÉRER CAPTURE D'ÉCRAN : groupe et étiquettes, budget avec les trois seuils, plafond journalier du workspace]
4. **Configurer GitHub** sous *Settings → Secrets and variables → Actions → Variables*. Créer les variables de dépôt `RG`, `ACA`, `FUNC`, `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` avec les valeurs imprimées, puis `AZURE_READY=true`. *Actions → Déploiement Azure → Run workflow → main*. Approuver le job de production. Les pushes suivants déploient le SHA dont la CI vient de réussir. Le propriétaire fait les affectations RBAC à l’amorçage ; GitHub reçoit Contributor sur le seul groupe dédié. La Function utilise sa propre identité pour les données.

   Si `azure/login` signale un `subject claim` différent, relever **exactement** la valeur dans son journal, puis relancer `bootstrap` avec `GITHUB_SUBJECT` égal à cette valeur. Le script actualise l’identifiant fédéré existant. Sur ce dépôt, GitHub émet `repo:montassar1234@50199296/iris-azure-ece@1486870293:environment:production`.
   
   [INSÉRER CAPTURE D'ÉCRAN : CI verte, approbation production, job OIDC terminé et même SHA visible sur /version]
5. **Relier l’événement au code déployé et publier le site**. Dans le même terminal avec les mêmes variables :

```bash
bash infra/deploy.sh finish
RG="rg-projet-$TEAM"
ST=$(az storage account list -g "$RG" --query '[0].name' -o tsv)
ACA=$(az containerapp list -g "$RG" --query '[0].name' -o tsv)
FUNC=$(az functionapp list -g "$RG" --query '[0].name' -o tsv)
API="https://$(az containerapp show -g "$RG" -n "$ACA" --query properties.configuration.ingress.fqdn -o tsv)"
RECENT="https://$(az functionapp show -g "$RG" -n "$FUNC" --query defaultHostName -o tsv)/api/recent"
curl -fsS "$API/version"
curl -fsS --json @examples/valide.json "$API/predict"
curl -fsS "$RECENT"
```

Le script `finish` peut être relancé après une modification du site. Il nécessite le déploiement préalable de `dispatcher`. L’origine CORS autorisée est l’URL exacte du site statique. Le site et l’API servent uniquement des mesures botaniques de démonstration. Les entrées, sorties et modèles restent dans des conteneurs privés.

## Recette cloud et captures

### Résultats observés le 7 décembre 2026

Le site statique est disponible à [son adresse Azure](https://stiris3b6dc9fa.z28.web.core.windows.net/), l’API à [son adresse Azure](https://api-iris-3b6dc9fa.greencoast-7a7328c7.francecentral.azurecontainerapps.io/version) et la fonction de lecture à [son adresse Azure](https://func-iris-3b6dc9fa.azurewebsites.net/api/recent). Le groupe `rg-projet-iris` est situé en France Central. Le budget de 18 € et ses alertes à 20, 50 et 80 % sont créés. La CI a réussi les contrôles de code, les tests et la publication de l’image dans GHCR. Le [déploiement GitHub Actions](https://github.com/montassar1234/iris-azure-ece/actions/runs/47800101155) du commit `3668b03` a réussi, de la connexion OIDC jusqu’à la vérification de `/version`.

Le fichier `fleur-20261207112503.json` a traversé Blob → Event Grid → Queue → worker → API → Blob `output/` et Table Storage. La réponse `setosa` contenait une confiance de `0.98081` et un temps de calcul ONNX de `1.4545 ms`. Le fichier invalide a été placé dans `rejected/` avec le motif `four_measures_required`. Un message volontairement incomplet a atteint `inference-requests-poison` après les reprises du worker.

La version instrumentée `cb24fda` a passé la [CI](https://github.com/montassar1234/iris-azure-ece/actions/runs/47801697987) et le [déploiement Azure](https://github.com/montassar1234/iris-azure-ece/actions/runs/47801887514). La requête KQL 3 a donné **1 appel HTTP 200 et 10 appels HTTP 422**. Sa fenêtre d’alerte de 30 minutes renvoie `total=11` et `bad=10`, soit 90,9 % d’erreurs, au-dessus du seuil de 20 %. Un second message portant le même nom et ETag a produit deux traces d’exécution pour **un seul identifiant** ; `output/` et le tableau conservent chacun une seule entrée. La métrique Container Apps `Replicas` est descendue à **0 à 10:46 et 10:47 UTC**. L’alerte `erreurs-iris` est passée à **Fired le 7 décembre à 10:52:56 UTC**. Pour obtenir cette preuve sans attendre le cycle normal, la fréquence a été temporairement ramenée à une minute, puis restaurée à **15 minutes** ; la requête et le seuil sont restés identiques.

**Dépôt valide et rejet.** Utiliser un nom neuf à chaque démonstration. Ouvrir le site avant le dépôt. Comparer l’heure de dépôt, le résultat de sortie et le tableau actualisé. Pour la cible d’une minute, distinguer la mesure obtenue d’une simple attente théorique.

```bash
RUN=$(date -u +%Y%m%dT%H%M%SZ)
az storage blob upload --account-name "$ST" --auth-mode login -c input -n "fleur-$RUN.json" -f examples/valide.json -o none
az storage blob upload --account-name "$ST" --auth-mode login -c input -n "rejet-$RUN.json" -f examples/invalide.json -o none
curl -fsS "$RECENT"
```

[INSÉRER CAPTURE D'ÉCRAN : Storage → Containers → output, JSON avec prédiction, confiance, version et durée ; site affichant le même fichier]

[INSÉRER CAPTURE D'ÉCRAN : Storage → Containers → rejected → blob → Metadata, motif du rejet]

**Exemples de contrats.** Pour un événement `Microsoft.Storage.BlobCreated`, le sujet ressemble à `/blobServices/default/containers/input/blobs/fleur.json`. Le dispatcher utilise le nom et l’ETag pour accéder à la bonne version. Exemples abrégés, valeurs illustratives :

```json
{"eventType":"Microsoft.Storage.BlobCreated","subject":"/blobServices/default/containers/input/blobs/fleur.json","eventTime":"2026-12-06T12:00:00Z","data":{"eTag":"0xA1","contentLength":38}}
```

```json
{"fileName":"fleur.json","etag":"\"0xA1\"","size":38,"timestamp":"2026-12-06T12:00:00+00:00","features":[5.1,3.5,1.4,0.2]}
```

**Doublon.** Dans Azure Portal → Storage browser → Blob containers → output, télécharger le JSON du dépôt valide. Garder `fileName`, `etag`, `timestamp`, `size`, `features` et les remettre dans un message de la file (option d’encodage Base64). Vérifier que le tableau conserve une seule ligne et que le conteneur conserve une seule sortie pour cet identifiant. Le worker reprend aussi l’écriture des métadonnées si la persistance a échoué la première fois.

**Poison.** Injecter un message de démonstration valide pour la file mais incomplet pour le worker. Le runtime conserve l’exception, réessaie jusqu’à cinq réceptions et isole le message. Consulter Storage browser → Queues → `inference-requests-poison` → Peek. Le message ajouté ici n’affecte aucune donnée métier.

```bash
POISON=$(printf '{"scenario":"preuve-poison"}' | base64 | tr -d '\r\n')
az storage message put --account-name "$ST" --auth-mode login -q inference-requests --content "$POISON" -o none
```

[INSÉRER CAPTURE D'ÉCRAN : traces des tentatives et message de démonstration dans la file poison]

**Alerte et passage à zéro.** Faire trois à dix appels invalides à l’API. Ils produisent volontairement des réponses 422. Attendre l’évaluation de la fenêtre de 30 min (fréquence 15 min). Dans *Monitor → Alerts*, ouvrir le déclenchement, puis le groupe d’actions e-mail. Fermer le tableau et arrêter les appels à l’API avant de vérifier *Container App → Metrics → Replica Count*. Choisir la période et l’agrégation permettant de voir la descente à zéro.

```bash
for i in {1..10}; do curl -s -o /dev/null -w '%{http_code}\n' --json @examples/invalide.json "$API/predict"; done
```

[INSÉRER CAPTURE D'ÉCRAN : alerte réellement déclenchée et historique ; masquer l’adresse de notification]
[INSÉRER CAPTURE D'ÉCRAN : Container Apps, courbe de réplicas au repos à zéro après un appel]

## Trois requêtes KQL à exécuter

Ouvrir **Log Analytics workspace → Logs → KQL mode** et sélectionner les dernières 24 heures. Les noms `AppTraces`, `AppRequests` et `AppMetrics` correspondent au contexte du workspace. Le compteur `iris.inferences` et l’histogramme `iris.model.duration` mesurent les appels et leur latence CPU. Les requêtes sur les traces dédupliquent les reprises par identifiant.

**1. Inférences distinctes par heure**

```kusto
AppTraces
| where Message startswith "IRIS_DONE "
| extend r=parse_json(substring(Message,10))
| summarize Premiere=min(TimeGenerated) by Id=tostring(r.id)
| summarize Inferences=count() by bin(Premiere,1h)
| order by Premiere asc
```

[INSÉRER CAPTURE D'ÉCRAN : requête 1 et nombre d’inférences par heure]

**2. Les cinq fichiers aux calculs de modèle les plus lents**

```kusto
AppTraces
| where Message startswith "IRIS_DONE "
| extend r=parse_json(substring(Message,10))
| summarize DureeMs=max(todouble(r.modelMs)) by Fichier=tostring(r.fileName)
| top 5 by DureeMs desc
```

[INSÉRER CAPTURE D'ÉCRAN : requête 2 et durées en millisecondes après plusieurs dépôts]

**3. Répartition des codes HTTP de prédiction**

```kusto
AppRequests
| where AppRoleName == "iris-api" and Url endswith "/predict"
| summarize Appels=count() by ResultCode
| order by Appels desc
```

[INSÉRER CAPTURE D'ÉCRAN : requête 3, réponses 200 et 422 après les tests]

## Restrictions étudiantes et solutions

| Contrainte | Solution retenue et contrôle |
|---|---|
| Régions imposées | Politique consultée ; France Central autorisée et présente dans la liste Flex. Si un quota régional est refusé, consigner le message exact et essayer une autre région autorisée. |
| Taille d’équipe | Un opérateur réalise les dépôts, vérifie les preuves et présente le pipeline. L’énoncé prévoit trois ou quatre étudiants ; faire valider la modalité individuelle par l’enseignante. |
| Entra ID scolaire | Fédération OIDC sur une identité managée attribuée par l’utilisateur, sans créer d’application dans l’annuaire. |
| Crédit limité | Table Storage mutualisé, API à zéro réplica, GHCR public, plafond Log Analytics et un seul environnement Container Apps. |
| Approbation GitHub | Dépôt public et environnement protégé. En dépôt privé sans environnement, configurer `PRIVATE_REPO=true`, retirer la ligne `environment: production` et le déclencheur `workflow_run` de deploy.yml, puis utiliser le déclenchement manuel sur `main`. |
| Groupes de TPs existants | Lors de l’inventaire initial, le compte contenait un groupe de TP et un groupe par défaut préexistant. Conserver cette distinction lorsque le jury vérifie le nettoyage. |

## Nettoyage après la soutenance

Avant suppression, enregistrer les résultats, la vidéo, les captures et le coût disponible. Relever le coût à J15 dans Cost Management, même si le groupe a été supprimé entre-temps (utiliser alors la portée abonnement et les filtres de dates et de tags). Vérifier le groupe cible, puis accepter la confirmation interactive d’Azure CLI.

```bash
az account show --query name -o tsv
az group show -n rg-projet-iris --query '{nom:name,etiquettes:tags}'
az group delete -n rg-projet-iris
az group exists -n rg-projet-iris
az group list -o table
```

Attendu : `false` pour le groupe dédié. Documenter les groupes préexistants. Un groupe d’un autre TP ne se supprime qu’après identification de ses ressources et accord de son propriétaire.

[INSÉRER CAPTURE D'ÉCRAN : sortie des deux dernières commandes après la suppression]

[Documentation Functions Flex](https://learn.microsoft.com/azure/azure-functions/flex-consumption-how-to) · [Déclencheur Event Grid](https://learn.microsoft.com/azure/azure-functions/event-grid-how-tos) · [Métriques OpenTelemetry](https://learn.microsoft.com/azure/azure-monitor/app/opentelemetry-add-modify)
