# Dates, séances et horaires des événements iziLife

## Partir de l’événement concerné

Le Hub découvre d’abord les liens à explorer. Il ouvre ensuite la fiche de détail de chaque lien et extrait l’événement de cette fiche, ses dates, ses horaires et son programme officiel. Les cartes « À voir aussi », les liens vers d’autres événements et leurs dates restent hors de l’extraction. Si un lien recommandé est retenu par la découverte, sa propre fiche fournit les preuves pour son import.

Une même séance peut figurer dans le programme officiel et dans les recommandations. Elle appartient à l’événement si le programme la confirme. Conserver la date et sa preuve, puis la dédupliquer si elle est répétée dans la fiche. Une concordance de titre seule ne suffit pas à rattacher une date vue ailleurs.

Les types externes `MusicEvent`, `TheaterEvent` et les autres types structurés du site peuvent éclairer la catégorie ou la sous-catégorie iziLife. Le Hub utilise le catalogue interne et les faits de la fiche. Ces types externes ne deviennent ni des types d’objets iziLife ni des valeurs de `content_kind`. Les objets et relations éditoriales d’iziLife gardent leurs propres critères.

## Choisir le modèle de dates

| Ce que la source annonce | Représentation iziLife |
|---|---|
| Un événement ponctuel d’un jour | Un `LocalEvent`. Aucune ligne `EventHourly` nécessaire. Conserver les heures de début et de fin si elles sont annoncées. Une date sans heure annoncée reste une donnée source valable. |
| Plusieurs séances du même événement sont connues à ce jour | `FINITE_OCCURRENCES`. Au premier import, la première séance sert de `LocalEvent` de référence. Toutes les autres séances pointent directement vers ce même parent avec `is_another_date_of` et gardent leurs propres dates et heures. Une liste connue à ce jour peut être complétée plus tard. |
| L’organisateur annonce une cadence de retour stable | `FIXED_RECURRENCE`. Le parent porte `is_recurrent_event=1` et la `RecurrenceRule`. Les dates générées pointent directement vers ce parent avec `is_another_date_of` et ont `is_recurrent_event=0`. Conserver la borne ou le nombre annoncé si la règle en a un. |
| Un même événement reste ouvert sur une courte période de plusieurs jours | `CONTINUOUS_SCHEDULE`. Un `LocalEvent` couvre la période. Enregistrer des `EventHourly` datés par `event_date` pour les horaires documentés, avec leurs plages, coupures ou fermetures. |
| Une foire, une exposition ou un autre événement reste ouvert sur une longue période | `CONTINUOUS_SCHEDULE`. Un `LocalEvent` couvre la période. Quand la source annonce une semaine type, enregistrer les `EventHourly` avec `day_id` de 1 à 7, du lundi au dimanche, et `event_date` vide. Ajouter les exceptions datées si elles sont documentées. |
| Le rendez-vous forme un concept éditorial décliné en éditions | L’`EventSerie` porte le concept. Chaque édition est un `LocalEvent` lié par `event_serie_id`. Le même rendez-vous identifié dans des lieux différents est un indice fort de série à vérifier avec la source. Une édition peut à son tour avoir plusieurs séances. |
| Une célébration calendaire ou territoriale déjà identifiée revient | L’`AnnualCelebration` porte le rendez-vous, par exemple le Village de Noël de Lille. L’édition est un `LocalEvent` lié par `annual_celebration_id`. Reprendre l’édition de la période si elle existe déjà, même si une autre URL la présente. |

Qualifier d’abord les dates. Trois représentations pendant un week-end sont des séances. Un salon ouvert trois jours est un événement continu à horaires datés. Sur une longue période, utiliser la semaine type lorsqu’elle est établie par la source. Une suite de séances étalée sur un mois reste une suite de séances. Les jours de fermeture et les exceptions font partie du calendrier à préserver.

Les horaires d’ouverture sont facultatifs. En l’absence d’horaires documentés, conserver la période et laisser les `EventHourly` absents. Une ouverture datée, une grille hebdomadaire ou une fermeture exceptionnelle demande sa propre preuve.

## Rattacher une date découverte plus tard

1. Retrouver l’identité déjà résolue dans iziLife à partir des preuves de la source. Pour une séance, retrouver le `LocalEvent` de référence, y compris si le rapprochement a d’abord trouvé une autre séance. Pour une édition, retrouver l’`EventSerie` ou l’`AnnualCelebration`, puis chercher l’édition concernée.
2. Si la même séance ou édition existe déjà, utiliser son `existing_ref` pour l’enrichir lorsque la source apporte une information fiable. Une autre URL ou une nouvelle collecte ne crée pas une deuxième fiche pour la même séance ou édition.
3. Si la séance est nouvelle, créer uniquement sa fiche datée et la rattacher directement au parent existant avec `is_another_date_of`. Une nouvelle édition se rattache à la série ou à la célébration existante. Si l’identité ou la période de l’édition reste ambiguë, garder la proposition en revue.

Dans `izi.event.package.v1`, un `OCCURRENCE` peut viser le parent existant par `parent_ref`. Pour une édition, `root.existing_ref` réutilise la série ou la célébration et `events[].existing_ref` réutilise l’édition elle-même lorsqu’elle a déjà été identifiée.

La durée d’une séance est celle de cette séance, y compris si sa fin réelle tombe le lendemain. Pour une fin générique de journée, le repère existant est `23:59` le même jour. Les bornes techniques d’une fiche ne constituent pas des horaires annoncés par l’organisateur. Si le début est fiable et la fin absente, suivre la règle de calcul existante du parcours concerné et conserver la distinction avec un horaire publié.

Une ligne de déroulé de l’événement alimente `EventProgrammation`. Un événement autonome de son programme officiel peut être un enfant avec `parent_id`. Les autres séances du même événement relèvent de `is_another_date_of`. Le [contrat des paquets événementiels](EVENT_GRAPH_PACKAGE.md) détaille les relations et le format du JSON.

## Comportements à vérifier dans le code

- La vue BO `app/Views/events/show_event.php` sélectionne la grille hebdomadaire lorsque l’écart entre début et fin est supérieur à six jours (`$diff->days > 6`). C’est le seuil actuel de cette interface. La bascule métier autour de cinq ou six jours reste à confirmer si elle doit devenir une règle d’import. Le choix entre séances et ouvertures dépend du sens des dates publiées.
- `AgentEventPackage_model::ingestHourlies` accepte les horaires datés et hebdomadaires. Les horaires répétés d’un événement continu peuvent coexister avec des exceptions datées. Par exemple, le Village de Noël de Hem #6489 a été vérifié avec sept lignes hebdomadaires et cinq exceptions, dont la fermeture du 25 décembre.
- Le paquet événementiel peut matérialiser une date sans heure source avec des bornes techniques. Le validateur automatique des `EventTmp` et certains formulaires BO exigent encore des champs d’heure. Cette différence entre les parcours est à vérifier avant toute évolution. La règle « aucune ligne `EventHourly` pour un événement ponctuel d’un jour » s’applique indépendamment de ces champs.
- `HubRunnerService` extrait les créneaux HTML, puis peut compléter ou développer les séances d’un résultat LLM. Le prompt Hub demande déjà d’ignorer les recommandations. Pour diagnostiquer une date étrangère, comparer l’événement principal, le programme officiel, les liens recommandés et ce que le Hub a réellement enregistré. Changer les règles de récurrence, de séries ou d’ouverture suppose un constat propre à ce parcours.
- Le validateur retrouve un parent récurrent lorsque sa règle est active et le rapprochement suffisamment sûr. Le paquet sait aussi rattacher une nouvelle séance d’un parent non récurrent lorsqu’il reçoit son `parent_ref`.
- Le Hub et le validateur cherchent une série ou une célébration existante à partir du titre et de l’organisateur. La ville distingue les célébrations locales. Le lieu, la date et l’heure distinguent les éditions ou séances. Une édition déjà publiée et reconnue peut sortir de la file sans publication supplémentaire. Une nouvelle édition ayant un parent unique conserve ce parent au moment de la publication. Les rapprochements ambigus et les doublons potentiels qui apportent aussi des horaires ou des séances restent en revue.
- Quand les propriétaires saisissent eux-mêmes leurs dates ou qu’une récurrence renseigne déjà l’agenda, la collecte Hub sert surtout à repérer les manques. La désactivation d’un endpoint accompagne la prise en charge effective du calendrier du lieu et reste distincte du rapprochement des éditions.

## Cas réel vérifié en lecture seule

Dans l’export BO du 8 décembre 2026, le « Repair Café » de Fromelles (`EventTmp` #5579, Hub 2, endpoint 70) contient les séances des 9 décembre, 13 janvier et 13 février. La description de la fiche du 13 février attribue ces trois dates à l’affiche communale. Le 9 décembre apparaît aussi dans « Aussi à venir » et figure déjà dans le calendrier cité sur la fiche. La divergence observée porte sur le 13 février. La description cite 9 h–12 h pour cette séance, le bandeau et les données structurées du site indiquent 15 h. Le graphe enregistré retient 9 h–12 h. Vérification faite sur les captures de source et l’export BO conservés dans `outputs/validation-59-62-20261208`.
