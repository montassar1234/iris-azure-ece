# Démonstration et captures

Préparer deux fenêtres Edge, l’une avec le stockage et l’autre avec le tableau de bord. Pour filmer, utiliser la capture vidéo de l’Outil Capture d’écran Windows, puis vérifier que les identifiants, les notifications privées et les clés sont hors champ. Les preuves peuvent être préparées sur plusieurs séquences : le passage à zéro réplica et l’alerte Azure sont asynchrones.

| Dans la vidéo | Manipulation visible | Preuve |
|---|---|---|
| 0:00–0:45 | GitHub → Actions → Déploiement Azure. Montrer la CI verte, le déploiement OIDC et le SHA sur `/version`. | La révision servie correspond au commit. |
| 0:45–1:45 | Portail → compte de stockage → Containers → input → Upload → `examples/valide.json` sous un nom neuf. Démarrer le chronomètre. | Relever l’arrivée dans `output` en moins d’une minute et l’apparition au prochain rafraîchissement du site. |
| 1:45–2:25 | Déposer `examples/invalide.json`, puis ouvrir `rejected` et les métadonnées du blob. | Motif du rejet. Aucune inférence supplémentaire pour ce fichier. |
| 2:25–3:10 | Montrer le message envoyé pour le test de panne puis la file `inference-requests-poison`. Dans le portail, choisir **Peek** pour conserver le message. | Le message est isolé après cinq réceptions infructueuses. |
| 3:10–4:20 | Application Insights → Logs ; afficher les trois requêtes du README et leurs résultats. Azure Monitor → Alerts → alerte Iris → historique. | Dernières inférences, fichiers lents, codes HTTP et déclenchement réel. |
| 4:20–4:55 | Afficher Container Apps → Metrics → Replica Count au repos, puis le budget et ses seuils. | Zéro réplica, gestion des coûts. |

**Soutenance de 10 minutes** — 1 min pour le problème et les quatre mesures, 2 min pour le modèle et la référence naïve, 2 min pour suivre le fichier sur le schéma, 3 min pour la démonstration en direct, 1 min pour l’identité et les coûts, 1 min pour expliquer une difficulté réellement rencontrée.

**Questions probables.** Pourquoi une file ? Elle absorbe les pics et permet de réessayer un appel en échec. Pourquoi l’ETag ? Un fichier réécrit sous le même nom obtient une nouvelle identité. Pourquoi deux stockages de sortie ? Le blob conserve la réponse complète, la base sert les métadonnées du tableau. Pourquoi mesurer le F1 macro ? Il donne la même importance à chacune des trois espèces. Quelle limite ? Trente fleurs de test évaluent mal les cas rares, et le réveil d’un conteneur peut dominer le temps d’inférence.
