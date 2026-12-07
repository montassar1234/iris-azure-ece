# Architecture du pipeline Iris

```mermaid
flowchart LR
  A["Blob input/ · dépôt JSON"] -->|BlobCreated| E[Event Grid]
  E --> D["Function dispatcher"]
  D -->|rejet avec motif| R["Blob rejected/"]
  D -->|mesures validées + ETag| Q[Storage Queue]
  Q --> W["Function worker"]
  Q -. après 5 échecs .-> P[File poison]
  W -->|HTTPS /predict| M["FastAPI · Container Apps"]
  M -->|espèce + confiance + durée| W
  W --> O["Blob output/ · JSON complet"]
  W --> B["Table Storage ou Cosmos DB · métadonnées"]
  B --> H["Function recent"]
  H -->|20 résultats| S["Site statique Blob · tableau + graphique"]
  G[GitHub Actions] -->|OIDC| W
  G -->|image GHCR| M
  M -. télémétrie .-> I["Application Insights / Log Analytics"]
  W -. journaux .-> I
```

Le compte StorageV2 Standard LRS héberge les conteneurs, les files et le site. Les trois déclencheurs partagent une Function App. Le site lit les métadonnées toutes les 30 secondes. Le modèle ONNX est embarqué dans l’image pour lier une version de code à une version de modèle. Une copie est archivée dans `models/`.

Le tableau de bord demande l’heure du dépôt. Le worker mesure le temps du modèle et conserve la réponse complète. Le temps de bout en bout inclut aussi Event Grid, l’attente dans la file et le réveil éventuel de l’API. Un nouvel ETag correspond à une nouvelle observation, même pour un nom déjà utilisé.
