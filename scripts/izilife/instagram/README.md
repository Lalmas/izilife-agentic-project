# Import des publications Instagram

Sur le Drive, ouvre `agentic_workspace/izilife/instagram/publications.xlsx`, onglet `Instagram`. Colle le lien dans `URL_INSTAGRAM` et le username de la Page iziLife dans `PAGE`. Laisse `POSITIONS` vide pour prendre toutes les images. Les vidéos sont ignorées et une publication sans image est passée. Une image seule suffit à créer une publication.

| URL_INSTAGRAM | PAGE | POSITIONS |
| --- | --- | --- |
| `https://www.instagram.com/p/ABC123/` | `lille-addict` | `1, 2, 3, 4` |

La tâche du cron global Mac est prévue chaque jour à 2 h 27, heure du Mac. Elle crée le classeur lors du premier passage si nécessaire, puis traite les lignes du Drive en un seul passage. Les fichiers collectés sont conservés dans `publications.medias`. Une ligne en `retry` est retentée au prochain passage. `ERREUR` indique le motif et `POST_ID` affiche la publication créée ou retrouvée.

## Champs facultatifs

| Colonne | Contenu |
| --- | --- |
| `URL_INSTAGRAM` | Lien HTTPS du post ou du reel. L’agent retire les paramètres de partage. |
| `DESTINATION` | Fiche de publication, par exemple `PLACE:nom-du-lieu` ou `SHOP:nom-du-commerce`. Dans ce cas, `PAGE` est facultatif et sert au crédit. |
| `POSITIONS` | Numéros des images dans Instagram. Sépare les valeurs par virgule ou par point-virgule. Les positions restent celles du post d’origine, y compris quand une vidéo intercalée est ignorée. |
| `TAGS_JSON` | Tags par position Instagram, par exemple `{"2":["PLACE-123"],"5":["SHOP-456","EVENT:mon-evenement"]}`. |
| `LEGENDE` | Légende saisie manuellement. Sans saisie, l’agent utilise celle renvoyée par le collecteur quand elle est disponible. |
| `CITY_ID` | Identifiant numérique facultatif de la ville à relier au post. |
| `FICHIERS_JSON` | Liste facultative de fichiers locaux à utiliser en cas de collecte indisponible, par exemple `["copies/iris.jpg","copies/fleur.png"]`. Les chemins relatifs partent du dossier du classeur. La liste suit les positions Instagram. |

Depuis la racine du dépôt, la commande suivante traite le classeur du Drive de staging. Elle récupère les fichiers puis publie dans le même passage.

```powershell
python scripts/izilife/instagram/import_posts.py --env staging
```

Pour un essai sur un autre classeur, ajoute `--file`. Les fichiers partiels sont conservés dans le dossier indiqué par `ERREUR`.

## Contrat côté BO

L’agent appelle `POST scraper/agentImportInstagramPost` avec `page_ref` pour le username. Le BO résout la Page. Les anciens appels avec `page_id` restent utilisables. Quand une destination distincte est renseignée, le BO reçoit `target_type` et `target_ref`.

1. Une requête JSON `{"contract":"instagram-scope-v1","probe":true}` attend HTTP 200 et une réponse `{"contract":"instagram-scope-v1","scopes":["PAGE","PLACE","SHOP"]}`. Cette requête ne publie rien. Le BO annonce les types réellement pris en charge.
2. L’import envoie `contract`, `target_type`, `target_ref`, `page_ref` facultatif, `source_url`, `caption`, `city_id` facultatif et `items`. Le champ `target_ref` contient l’identifiant public ou le numéro, sans préfixe de type. Les fichiers entrent dans `media[]`, et `items` contient des `file_index` à partir de zéro avec des `tag_refs` propres à chaque fichier. Le crédit de la Page est indépendant de la destination.
3. La réponse attendue reste `success`, `created` et `post_id`. Le BO déduplique la même publication Instagram dans la même destination et renvoie le `post_id` déjà créé à la relance. Les droits et contextes des médias continuent d’être gérés par le BO.

Si le BO ne confirme pas la prise en charge de la destination, l’agent garde la ligne en `retry` avec la collecte locale. La recette Python utilise un BO simulé.
