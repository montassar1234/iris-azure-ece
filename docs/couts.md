# Rapport de coûts · Pipeline Iris

| Poste, sur 15 jours | Hypothèse de travail | Estimation initiale |
|---|---|---:|
| Functions, Event Grid, Container Apps | Quelques dizaines de fichiers, API à zéro réplica au repos | 0 à 0,50 $ |
| Blob, Queue et Table Storage | Standard LRS, fichiers de quelques Ko, versions conservées pendant le projet | < 0,20 $ |
| Application Insights et Log Analytics | Quelques Mo, ingestion plafonnée à 0,2 Go/jour | 0 à 1 $ |
| Alerte de journal | Une règle évaluée toutes les 15 minutes | 0 à 1 $ |
| GitHub Actions et GHCR | Dépôt et image publics | 0 $ |

**Prévision totale pour la démo : moins de 3 $**, objectif du sujet inférieur à 5 $, plafond 25 $. Estimation pédagogique en USD, dépendante de la région, des franchises restantes et du volume. Les alertes à 20, 50 et 80 % préviennent par e-mail. Un budget Azure ne coupe pas les ressources.

**Devise du compte.** Azure affiche l’euro pour cet abonnement. Le budget opérationnel est fixé à 18 € avec alertes à 3,60 €, 9 € et 14,40 €, en conservant une marge sous l’enveloppe pédagogique en dollars. Pour la comparaison à J15, noter le cours EUR/USD du jour.

**Coût réel à J15** — À relever dans le portail, groupe du projet → Cost Management → Cost analysis → Actual cost. Choisir la période du projet et le filtre Tag `projet = dscc`. Relever la devise affichée et le détail par service. Si le projet traverse deux mois, additionner les deux périodes.

[INSÉRER CAPTURE D'ÉCRAN : Cost Analysis à J15, dates, filtre projet=dscc, devise, total et détail par service]

**Écart** — Réel : ___ ; estimation de référence retenue : ___ ; différence : ___. Expliquer par les heures actives, les transactions de stockage ou l’ingestion effectivement observée.

**Nettoyage après la soutenance** — Conserver les preuves, puis supprimer le groupe dédié. Vérifier les autres groupes avec la procédure du README.

[INSÉRER CAPTURE D'ÉCRAN : az group exists renvoie false et inventaire des groupes restants, avec justification de tout groupe préexistant]

[Calculateur Azure](https://azure.microsoft.com/pricing/calculator/) · [Fonctionnement des budgets](https://learn.microsoft.com/azure/cost-management-billing/costs/tutorial-acm-create-budgets)
