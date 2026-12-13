# Comptes Pro, transferts salariés et iziLife Workspace

Décisions du 9 décembre 2026. Cette note complète le [socle Partner Space](01-foundation-partner-space.md). Le transfert salarié et le lien avec un compte User seront repris dans un chantier ultérieur.

## Identités et unicité

| Objet | Règle retenue |
| --- | --- |
| `Partner` | L’entreprise ou l’organisation a sa propre adresse de contact. L’e-mail normalisé doit être unique dans `Partner`. |
| `PartnerEmployee` Root | Chaque adresse Root est unique parmi les accès Root, y compris les accès en attente d’activation. Le `Partner` et son propre Root peuvent utiliser la même adresse dans leurs tables respectives. |
| `PartnerEmployee` salarié | Une même adresse normalisée peut apparaître dans l’historique de plusieurs entreprises. Elle ne donne accès qu’à un seul rattachement salarié actif à la fois. |
| `User` iziLife | Le compte personnel pourra être lié à l’identité salariée. Ce lien devra être confirmé par le titulaire et les droits Workspace dépendront du rattachement actif dans l’entreprise. |

Le salarié garde son identité lors d’un changement d’entreprise. Chaque rattachement conserve l’entreprise, le rôle, les périmètres et les dates d’entrée et de sortie. L’entreprise de départ peut consulter l’historique qui la concerne. Le choix reste ouvert entre faire évoluer `PartnerEmployee` avec un historique séparé et introduire une identité salariée stable avec des rattachements distincts. Dans les deux cas, les actions historiques doivent rester attribuées à leur entreprise d’origine. Le login actuel contient l’identifiant public du partenaire. Le chantier devra décider comment le salarié se reconnecte après un transfert.

## Transfert salarié

1. Une demande indique l’ancien et le nouveau partenaire. Le salarié confirme le transfert en saisissant un code à usage unique lié à la demande. Jusqu’à cette confirmation, le rattachement actuel reste actif. Un refus ou une expiration laisse le rattachement actuel en place.
2. Dans une même transaction, clôturer l’ancien rattachement et enregistrer sa date de sortie, puis ouvrir le nouveau avec sa date d’entrée et ses propres droits. Une erreur laisse l’ancien rattachement actif. Une demande déjà validée ne peut pas être appliquée deux fois.
3. La connexion et l’accès aux ressources vérifient le rattachement actif. Après le transfert, révoquer les sessions et droits liés à l’ancienne entreprise, y compris une session ouverte avant la confirmation. Le salarié conserve son compte personnel et obtient les droits accordés par la nouvelle entreprise.

Les documents, fichiers, espaces de discussion, réunions et historiques restent dans l’entreprise où ils ont été créés. L’ancien employeur conserve les dates du rattachement et les traces d’activité utiles à son organisation. Le salarié perd l’accès aux ressources de cette entreprise à la fin de son rattachement.

## État du code et reprise

`PartnerEmployee` contient déjà `partner_id`, un rôle, un statut, `started_at`, `ended_at` et un `user_id` facultatif. En local, l’index unique du login existe. L’inscription Pro crée le `Partner` et son Root et refuse certains conflits d’adresse. À la date de cette note, la base locale ne garantit pas l’unicité des e-mails dans `Partner` ni dans `PartnerEmployee`.

L’ajout de salariés est suspendu dans le Partner Space. Le code détecte un contact rattaché à un autre partenaire et prévoit de clôturer l’ancien accès lors de l’activation du nouveau. Le parcours de transfert reste incomplet. L’appel d’envoi de l’invitation a des paramètres manquants et la finalisation attend un `old_employee_id` absent de la demande initiale. La finalisation actuelle active le nouveau compte avant de clôturer l’ancien. Le contrôle général du Partner Space s’appuie sur la session. Il faut vérifier le statut actif au moment de la connexion et pendant l’utilisation d’une session existante.

Avant la réouverture des comptes employés, reprendre les points suivants dans le FO, le BO, le Partner Space et la base partagée.

- Auditer les doublons et définir des contraintes SQL pour `Partner.email`, les e-mails Root et les rattachements salariés actifs. L’unicité du salarié actif doit laisser l’historique accessible à l’entreprise concernée.
- Terminer le circuit de confirmation et rendre le transfert atomique. Vérifier les demandes concurrentes et le rejeu d’un code consommé.
- Vérifier qu’une session ancienne perd l’accès aux ressources et que l’historique reste lisible par l’entreprise de départ. Tester aussi le refus, l’expiration et l’échec en cours de transfert.
- Auditer le lien avec `User` séparément. Prévoir une preuve de contrôle du compte personnel et de l’accès professionnel. Un rapprochement par adresse e-mail seule ne suffit pas à autoriser ce lien.

## Horizon iziLife Workspace

Le socle devra pouvoir accueillir le transfert de fichiers, les communautés et conversations de type WhatsApp, ainsi que les réunions. Dès la conception, chaque ressource doit avoir un périmètre d’entreprise explicite. Les droits découlent du rattachement actif, même lorsque le salarié utilise le même compte personnel à travers plusieurs emplois. Les fonctionnalités Workspace et la liaison `User` feront l’objet de leurs propres lots.

## Repères dans les dépôts

- `izilife/app/Libraries/ProfessionalAccountRegistration.php` · création du Partner et de son Root.
- `izilife-admin/app/Controllers/Partner.php` · contrôle de l’e-mail à la création BO et parcours de modification.
- `izilife-partner-admin/app/Controllers/Employee.php` · ajout suspendu, demande de transfert, activation et connexion.
- `izilife-partner-admin/app/Libraries/PartnerAccess.php` · contrôle d’accès du Partner Space.
- `izilife-db/principal/0010_izilife.sql` et `principal/021_Next_Improves.sql` · schéma des comptes et index du login.
