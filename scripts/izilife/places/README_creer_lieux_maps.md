# Créer des lieux, équipements et Pages sans clé Google Places

Depuis la racine du dépôt des agents, utiliser l’environnement Python avec Playwright, Chromium, requests et openpyxl. Le script lit les fiches publiques dans une fenêtre Chromium visible par défaut. Le mode `--headless` peut ne recevoir que la journée en cours. Aucun appel Google Places ou LLM n'est nécessaire. Les conditions de réutilisation des données restent applicables, notamment [les conditions Google Maps pour l’EEE](https://cloud.google.com/terms/maps-platform/eea).

## Préparer le JSON

```powershell
python scripts/izilife/places/creer_lieux_maps.py --cible LIEU --name "Furet du Nord Lille Grand Place" --city lille --out outputs/furet.json
python scripts/izilife/places/creer_lieux_maps.py --cible EQUIPMENT --name "Statue du P’tit Quinquin" --city lille --category statue --out outputs/statue.json
python scripts/izilife/places/creer_lieux_maps.py --cible PAGE --name "Nom de l’association" --city lille --category association --username mon-asso --out outputs/page.json
```

La cible est obligatoire. En saisie directe, `--cible` remplace le choix de type Place ou Shop. Le nom peut être remplacé par `--url` avec une fiche Google Maps, y compris un lien maps.app.goo.gl. La ville doit être identifiable et correspondre à une commune iziLife. En extérieur, `--latitude` et `--longitude` acceptent un point vérifié. L’option `--google-place-id` est indépendante.

| Cible transmise dans `kind` | Décision du BO |
| --- | --- |
| LIEU | Le BO choisit Place ou Shop selon le type Maps et le catalogue actif. Une référence explicite doit désigner une seule catégorie active dans les deux catalogues. |
| EQUIPMENT | Le BO crée l’équipement dans la ville ou dans la Place indiquée, avec ses coordonnées. |
| PAGE | Le BO crée une Page inactive avec sa catégorie, ses liens et ses coordonnées disponibles. Le parcours de création existant vérifie l’identifiant Google, les liens et le nom d’utilisateur. |

Si le libellé Maps ne permet pas de trouver la catégorie de la cible, la ligne reste en revue lors de l’envoi. Renseigner `--category` ou `CATEGORY_STRING_ID` avec la référence du catalogue voulu. La cible ne change jamais automatiquement. Ajouter `--env prod --apply` à la commande de collecte pour envoyer directement le JSON et créer la fiche.

Le fichier `outputs/furet.json` suit le format `izilife.location_package.v1`. Le fichier voisin `furet.report.json` conserve les lignes, les avertissements, les cas en revue et les résultats du BO. Utiliser un nom de sortie différent pour conserver chaque exécution. Le code de sortie 2 indique qu’au moins une ligne est à revoir.

## Traiter le classeur de curation

```powershell
python scripts/izilife/places/creer_lieux_maps.py --zone lille --city lille --env prod --out outputs/lieux-lille.json --plan
```

`--zone` utilise le classeur Drive `curate_places.xlsx` de l’environnement indiqué. `--file` permet de viser un autre classeur. L’onglet par défaut est `Lieux`, modifiable avec `--sheet`. Le fichier source reste intact. Le modèle de `createur_lieux.py --init` contient les colonnes facultatives. Dans un ancien classeur, elles peuvent être ajoutées en première ligne, dans n’importe quel ordre.

| Colonnes | Utilisation |
| --- | --- |
| CIBLE | Obligatoire par ligne pour cet agent. Choisir LIEU, EQUIPMENT ou PAGE. Ajouter la colonne aux anciens classeurs. Une ligne sans cible passe en revue avant la recherche. |
| NOM, URL_MAPS | Un nom ou une URL Maps. URL est aussi lu si c’est un lien Maps. |
| VILLE | Référence de la commune, sinon valeur de --city ou ville de la fiche. |
| CATEGORY_STRING_ID | Catégorie iziLife facultative si le libellé Maps est reconnu. TYPE_IMPOSE appartient au créateur classique et ne décide pas de la cible Maps. |
| USERNAME, EMAIL, DESCRIPTION, LIEN_1 à LIEN_8 | Données facultatives pour PAGE. Sans USERNAME, la référence est dérivée du nom. Le site officiel est ajouté aux liens. |
| IN_ON_PLACE_REF | Référence du lieu contenant si nécessaire. |
| ADRESSE, CODE_POSTAL | Données facultatives comparées à la source. |
| LONGITUDE, LATITUDE | Fournir les deux ou laisser les deux vides. Un point fourni est prioritaire. Un écart supérieur à 200 m avec Maps demande une revue. |
| GOOGLE_PLACE_ID | Facultatif. Aucun identifiant n’est déduit d’un CID ou des coordonnées de la caméra. |
| STATUT | Les lignes vides de statut, pending, retry ou error sont traitées. Les autres sont ignorées. |

Le script recherche la fiche Maps et peut tenter une recherche Web Google pour retrouver son lien. Une correspondance incertaine reste en revue. Pour les adresses françaises sans point précis, la Géoplateforme IGN peut fournir le point d’un numéro de voie unique dans la commune. La création d’une Place ou d’un Shop reste possible avec une adresse sans coordonnées, ou un point sans rue. Les équipements conservent leurs contrôles de localisation.

Une semaine d’horaires complète peut être transmise pour une Place ou un Shop. Une semaine incomplète reste signalée dans le rapport. Aucun jour manquant n’est déclaré fermé. Une fiche existante est laissée intacte, y compris ses horaires. Pour les horaires manquants d’une fiche existante, utiliser l’agent `google_hours_agent.py` avec `--include-without-google` si besoin.

## Envoyer au BO

Les envois nécessitent `IZILIFE_AGENT_TOKEN` et la route BO `POST scraper/agentApplyLocationPackage`. Sans option d’envoi, la collecte n’écrit que dans les fichiers locaux. `--plan` consulte le BO sans créer de fiche. `--apply` collecte et envoie directement les lignes exploitables, une à une. Le BO contrôle la ville, le catalogue, les conflits et les doublons. Chaque envoi est transactionnel.

Pour rejouer un JSON déjà préparé sans rouvrir le navigateur, utiliser le lanceur existant.

```powershell
python scripts/izilife/places/location_package.py validate --file outputs/lieux-lille.json
python scripts/izilife/places/location_package.py plan --env prod --file outputs/lieux-lille.json
python scripts/izilife/places/location_package.py apply --env prod --file outputs/lieux-lille.json --confirm-write
```

Le rejeu du paquet entier partage une transaction. Vérifier les lignes en revue dans le rapport avant un nouvel envoi. Le créateur classique `createur_lieux.py` ignore les lignes avec CIBLE renseignée. Les lignes sans cible restent éligibles à son parcours Google Places si ce créateur est lancé. Les anciens paquets JSON restent compatibles.
