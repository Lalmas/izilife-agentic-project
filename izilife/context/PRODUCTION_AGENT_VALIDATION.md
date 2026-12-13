# Validation des agents iziLife — production

Cette procédure ne commence qu'après une campagne staging entièrement verte et
la livraison du même code en production.

## Principe

Les scripts sont lancés localement, mais utilisent les classeurs du Drive de
production, les API de production et la base de production. Les données de test
doivent être nouvelles, connues et limitées à 1–5 objets. Une relance d'une ligne
déjà terminée valide l'idempotence ; elle ne remplace pas un test de création.

Le runner ne lit ni ne modifie aucun `.env`. Les variables nécessaires sont
chargées dans le terminal par l'opérateur.

## Campagne contrôlée

Audit sans écriture :

```powershell
python tests/staging_smoke.py --target-env prod --prepare --max 5
```

Après vérification des lignes `pending`, exécution réelle :

```powershell
python tests/staging_smoke.py --target-env prod --allow-prod --prepare --run --online --event-search --media --max 5
```

Le runner refuse les écritures de production sans `--allow-prod`. Contrôler le
rapport PASS/FAIL, puis les objets dans la base et le BO. Aucun cron n'est
installé tant qu'une erreur, une route absente, un `unmapped` inattendu ou une
donnée incohérente subsiste.

## Reprendre un rapport du validateur avec un plan JSON

Cette reprise se lance à la demande. Aucun cron supplémentaire n’est requis. Depuis `scripts/izilife`, utiliser l’interpréteur habituel des agents et le jeton de l’environnement ciblé.

```bash
python events/replay_event_corrections.py rapport-validateur.json --env prod --mode prepare --output reprise-brouillon.json
python events/replay_event_corrections.py reprise-corrigee.json --env prod --mode review --output reprise-revue.json
python events/replay_event_corrections.py reprise-corrigee.json --env prod --mode validate --output reprise-resultat.json
```

Le rapport source doit correspondre au périmètre et aux exclusions convenus. `prepare` relit les EventTmp en attente et relève leur état de départ. Il exige un fichier `--output` distinct du rapport source et écrit seulement le brouillon local. Les fiches qui ont quitté la file, dont l’URL source a changé, dont l’URL manque ou qui sont signalées comme matchs apparaissent dans `skipped`. Le plan exporté contient `selected: false` et `publish: false` pour chaque ligne.

Pour chaque correction vérifiée, remplir `evidence` avec l’URL et une note, puis `proposal` pour les champs à corriger ou `location` pour un rattachement précis. Conserver `tmp_id`, `source_url` et `expected`. Choisir `selected: true` pour inclure la ligne dans le rejeu, et `publish: true` quand sa publication est autorisée. Le format version 1 accepte les anciens plans sans champ `selected` et traite alors ces lignes comme sélectionnées.

La revue relit l’identité, l’état de départ et le rattachement proposé. Son tableau de blocages décrit l’état avant application. Le mode `apply` écrit les corrections dans EventTmp. Le mode `validate` relit les contrôles du BO après l’écriture et ne soumet à publication que les fiches sélectionnées avec `publish: true` dont les contrôles sont levés. Vérifier les résultats par fiche et les identifiants `LocalEvent` confirmés. Un rapport local de reprise peut être conservé avec ses preuves et les motifs des fiches encore en attente.

### Passage documenté du 8 décembre 2026

Sur le périmètre 59/62, 123 propositions ont été exportées en production et 9 corrections ont été sélectionnées. Le rejeu a publié 6 `LocalEvent` dont les pages publiques ont été vérifiées en HTTP 200. Deux fiches de Comines ont reçu une adresse corrigée et restent en revue pour leurs horaires. Hem #5753 est resté bloqué. [Rapport du rejeu](../../outputs/validation-59-62-20261208/dot-reprise-resultat.json) · [Vérification publique](../../outputs/validation-59-62-20261208/dot-reprise-verification.json)

La suite a repris les 117 EventTmp du périmètre, matchs exclus, avec deux plans appliqués via le BO de production. Elle a ajouté 8 publications vérifiées sur le site et 1 rejet automatique, laissant 108 fiches. Le passage suivant a confirmé 10 publications et laissé 98 fiches. La reprise de ces 98, hors matchs et Beaux-Arts, a confirmé **24 nouvelles publications**, avec titre concordant sur les 24 pages publiques. Il reste **74 fiches**, dont **21 enrichies et toujours en attente**. Le cumul annoncé dans la passation est de **437 publications**. [Bilan des 117](../../outputs/validation-59-62-20261208/dot-reste-bilan.json) · [Bilan final des 98](../../outputs/validation-59-62-20261208/dot-98-bilan-final.json)

### Vérifier le programme et les horaires d’un EVENT_GRAPH publié

- À Hem, des lignes du programme comportaient une description et une heure avec un titre absent. L’insertion a bloqué après géolocalisation malgré une simulation sans blocage. Le validateur déployé accepte le paquet `event_package` de l’EventTmp. Les quatre titres ont été complétés à partir du programme municipal, puis #5753 a été publié sous `LocalEvent #6487` sans déploiement. Les quatre entrées ont été retrouvées sur le programme public. [Paquet appliqué](../../outputs/validation-59-62-20261208/dot-98-hem-programme.json) · [Programme public](https://www.izilife.co/event/program/c7f9ee0a4e9b8b61f7ae25271b3f9fd1)
- Le `event_unique_id` retourné au moment de publier un `EVENT_GRAPH` peut être provisoire. Appeler `POST /scraper/agentInspectEventTemporal` avec le `local_event_id` numérique dans `event_ref`, lire `event.unique_id` dans le BO, puis vérifier la page et, s’il existe, le programme avec cette référence. À Hem, l’URL construite avec l’identifiant provisoire répondait HTTP 200 et le programme attendu y était absent.
- Contrôler aussi les lignes `EventHourly` après publication d’un événement à plages d’ouverture discontinues. Si elles manquent et que la correction est autorisée, cibler le `LocalEvent` existant via `agentIngestEventPackage` avec son `existing_ref` vérifié, `update_mode: ENRICH` et le calendrier seul comme modification. Simuler, appliquer, puis relire les horaires via `agentInspectEventTemporal`. Les horaires d’ouverture restent distincts des représentations et séances à modéliser comme occurrences. [Contrat Event Graph](agents/EVENT_GRAPH_PACKAGE.md)
- Dans ce passage, les horaires de six événements déjà publiés (#5755, #5760, #5173, #5363, #5754, #5177) ont été complétés. La relecture confirme **23 lignes** au total. Le rejeu des sept EventTmp est clos. [Horaires relus](../../outputs/validation-59-62-20261208/dot-98-horaires-publies.json) · [Bilan final](../../outputs/validation-59-62-20261208/dot-98-bilan-final.json)

### Chercher la fiche physique avant le repli sur l’adresse

Pour chaque EventTmp, chercher d’abord la fiche physique iziLife. Selon la source, il peut s’agir d’un `Place`, d’un `Shop` ou d’un équipement identifié. Recouper le nom du lieu, la commune, la rue et le numéro avec la page de l’événement ou le programme officiel. Rechercher les candidats avec `agentLocationIdentityCandidates` ou dans le BO, puis simuler le rattachement avec `agentResolveEventLocation` et `dry_run: true`. Contrôler le type et l’identifiant retournés avant d’appliquer un rattachement autorisé.

Si l’adresse est partagée ou le nom incompatible, laisser en revue ou conserver l’adresse géocodée vérifiée selon la règle de la source. Une adresse seule ne suffit pas à choisir entre deux fiches. Pour un équipement identifié, vérifier aussi sa relation au lieu hôte. Sur un `LocalEvent` déjà publié, vérifier s’il possède un rattachement et relire le lieu après correction sur l’objet existant.

Relecture du 9 décembre sur 24 publications. Quatre avaient déjà un rattachement. Dix supplémentaires ont été vérifiés dans le BO, dont huit permanences liées à la mairie de Faches-Thumesnil (`Place #1337`), la Fête de la récolte au Restaurant Coopérative Baraka (`Shop #1490`) et Festi Noël à la salle polyvalente de Wavrin (`Place #1160`). [Rapport des dix rattachements](../../outputs/validation-59-62-20261208/dot-98-rattachements-verifies.json)

### Correctifs BO locaux du 9 décembre

- Le validateur peut désormais retrouver un `Place` ou un `Shop` actif et listable s’il s’agit de l’unique fiche à l’adresse exacte, avec commune confirmée et nom absent ou compatible.
- Le Hub reconnaît les sous-types JSON-LD comme `MusicEvent` et sélectionne l’événement de la page lorsque le document contient aussi des recommandations.
- Scraper préserve les `EventHourly` portés par le programme quand le nettoyage OpenAgenda ne s’applique pas. La réponse de publication du graphe renvoie l’identifiant public stocké. Conserver la relecture BO dans la procédure de vérification.

Ces correctifs restent locaux. Les tests ciblés passent. Le contrat global `HubCityResolutionSourceContractTest.php` échoue sur une garde textuelle de `LLMIngestor` également absente dans `HEAD`.

### Prouver l’affiche, le tarif public et les horaires

- Pour une fiche venue de Facebook, ajouter à `evidence` l’URL officielle de la séance quand elle confirme la date, le début, l’affiche et l’offre publique. Conserver l’URL d’origine dans `source_url`. Si l’officiel confirme seulement certains champs, préciser lesquels dans la note de preuve.
- Quand le lien conduit à l’achat en ligne, retenir le **tarif plein web accessible au public**. Les pages de L’Aéronef contiennent un JSON-LD d’événement avec plusieurs offres. Identifier l’offre publique qui correspond à ce canal, en écartant les invitations, les tarifs pro et les tarifs abonnés. Si le prix public reste indéterminé, conserver son état actuel et signaler le doute.
- Le plan de rejeu accepte `basic_price` et `access_type_string_id` dans `proposal` avec leurs valeurs de départ dans `expected`. Saisir un montant décimal en chaîne avec un point, par exemple `"30.20"`, et le type d’accès confirmé. La comparaison traite `30.20` et `30.2` comme le même montant et distingue gratuité confirmée et prix absent.
- Une heure de début attestée ne permet pas de déduire une fin. Pour Los Bitchos #4830, la salle confirme un début à 18 h 30. La fin stockée à 19 h correspond à une estimation de 30 minutes pour deux artistes. La fiche reste en revue pour l’heure de fin.

### Contrôler les catégories et les doublons avant reprise

- Une catégorie d’activité principale (APC) visible au catalogue peut être non sélectionnable. Vérifier `usable` dans `agentReferenceCatalogAudit` lorsque le BO cible expose ce champ. L’ajout de `usable` est présent dans le BO local et attend sa livraison. « Professions » était visible et refusée par le validateur. Pour #5012 et #5543, garder le blocage en revue tant qu’aucune APC admissible et pertinente n’est établie.
- Vérifier aussi les catégories d’événement réservées à la curation éditoriale. La Fête de la récolte #5347 avait été écartée avec `fete-locale`. La reprise suivante a publié la fiche #6481 après une nouvelle proposition sourcée en `animation`, avec APC `a-manger`.
- Pour un doublon proposé ou déjà rejeté par le BO, recouper les dates et séances des URL sources, le lieu et le regroupement avant de décider. « De fil en fil » #5699 a été rejeté comme doublon de #5706 alors que leurs sources officielles indiquaient décembre et mars respectivement. Laisser le cas en revue tant que la relation entre les séances n’est pas confirmée.

### Reprendre un rapport après un échec d’écriture sous Windows

Si le renommage du rapport ou du checkpoint échoue après le passage, relire les EventTmp et les `LocalEvent` dans le BO avant de retenter une action. Les écritures distantes peuvent avoir abouti. Conserver le dernier checkpoint lisible, récupérer le rapport et le rapprocher des états relus. C’est le parcours qui a rétabli le rapport du second plan 59/62. La nouvelle version Python retente le renommage du checkpoint en cas de verrou temporaire sous Windows. [Checkpoint récupéré](../../outputs/validation-59-62-20261208/dot-reste-complement-resultat.checkpoint.json) · [Rapport rétabli](../../outputs/validation-59-62-20261208/dot-reste-complement-resultat.json)

## Vérifier séparément la publication BO et le rendu public

Pour une publication confirmée par le BO, conserver la réponse validée et l’identifiant `LocalEvent`. Pour une couverture importée, relever aussi l’identifiant du média retourné. Vérifier ensuite la page publique et consigner son URL, le résultat HTTP et le titre. Si le contrôle expire, noter « rendu public à vérifier » et reprendre ce contrôle à partir du `LocalEvent` existant.

Exemple vérifié en production le 8 décembre 2026. Pour LaLaLa #4888, `schedule_review` a levé les blocages de la séance du 27 janvier 2027, 19 h–23 h 30. Le BO a confirmé `LocalEvent #5884` et la couverture `#56335`. La page publique a été vérifiée après rétablissement de l’accès. Le 28 janvier est une séance distincte. Le bilan complet du jour compte 9 publications confirmées dans le BO et sur le site et 57 fiches en attente sur les 66 reprises. [Bilan complet](../../outputs/nord-validation-66-bilan-20261208.json) · [Passation](../../outputs/dot-validation-evenements-20261207.md)

## Vérifier la classification après enrichissement et après publication

Lors de la reprise de la Fête de l’Hibernation #4849, le BO a appliqué Music Live pendant l’enrichissement. La publication avec une proposition vide a relu l’ancien `event_category_string_id` et rétabli « Fête et musique ». Les références `event_category_ref` et `event_category_string_id` ont été alignées en production, puis la publication `LocalEvent #5892` a été vérifiée.

Après un enrichissement de classification, vérifier les deux références avant et après la publication. Le correctif local Python `c7931ef` renvoie les références vérifiées lors de la publication, et le BO `504d2912` enregistre ensemble les deux références canoniques. Les commits restent à livrer. Le contrôle de livraison doit vérifier la conservation de la classification en plus du filtrage de « Fête et musique ». [Cas de reprise et preuve](../../outputs/dot-validation-evenements-20261207.md#classification-à-la-publication-cas-4849)

## Rejet ciblé de propositions EventTmp

La route locale `POST /scraper/agentRejectScrapedEvents` utilise le même en-tête `X-Agent-Token` que le validateur. Le contrat a été vérifié sur MariaDB local. Pour l’utiliser en production, confirmer d’abord la livraison de la route dans le BO de cet environnement.

Le corps JSON contient une liste `events` non vide et un booléen `dry_run` facultatif, qui vaut `true` par défaut. Chaque entrée contient un `tmp_id` entier positif et unique, ainsi que la valeur **exacte** de `source_url` relue dans le BO. Pour un flyer stocké sans URL, indiquer explicitement `"source_url": null`. Seules les propositions explicitement choisies entrent dans le plan.

En écriture, le BO revérifie l’identité et le statut `pending`. Une fiche correspondante passe à `rejected`. Les données sources et les fichiers restent disponibles. La réponse fournit un résultat par ligne. `success: true` au niveau de la requête signifie que le lot a été traité. Le résultat métier de chaque fiche se lit dans `outcome`.

| Résultat | Interprétation et suite |
| --- | --- |
| `would_reject` | Identité et état concordent lors de la simulation. |
| `rejected` | Écriture confirmée pour cette fiche. |
| `already_rejected` | Même fiche déjà rejetée. Consigner ce résultat sans la compter comme un nouveau rejet. |
| `source_mismatch` | L’URL attendue diffère. Relire l’identité avant de reconstituer le plan. |
| `not_pending` | La fiche est dans un autre état. Vérifier le BO avant de décider de la suite. |
| `not_found` | Identifiant absent. Vérifier le périmètre et l’environnement. |
| `not_updated` | L’écriture n’a pas été confirmée. Relire l’URL et le statut avant une éventuelle reprise. |

Le script `scripts/izilife/events/replay_event_corrections.py` accepte un plan de rejet en version 1 avec `environment` correspondant à `--env`, puis `events` au même format. Utiliser `--mode reject-review` d’abord et conserver le rapport. Passer à `--mode reject` uniquement pour les fiches dont le rejet a été décidé, puis vérifier les résultats ligne par ligne. Une réorientation géographique suit son propre parcours. [Recette Dot et exemple](../../outputs/dot-validation-evenements-20261207.md#rejeter-une-sélection-explicite)

## Installation du planning sur le Mac agents

Le fichier versionné est
`deploy/cron/izilife-agents-prod.crontab`. Il contient notamment les agents
calendrier d'événements, territorial, quartiers, rues, Equipment,
EscapadeProposal, Améliorateur++, Spotlight, Tags et ActivityProposal.

Après validation production :

```bash
crontab -l > "$HOME/crontab.backup.$(date +%Y%m%d-%H%M%S)"
crontab /Users/lal/izilife-agentic-project/deploy/cron/izilife-agents-prod.crontab
crontab -l
```

La première commande conserve une sauvegarde horodatée. La dernière permet de
comparer immédiatement le planning installé au fichier livré.
