# Partner Space — À faire

## Paiements iziLife

- [ ] **Justificatif PDF de paiement d’abonnement.** Dans **Transactions → Paiements iziLife**, ajouter une action **Télécharger le justificatif** aux paiements d’abonnement finalisés, y compris les renouvellements.
  - Reprendre le générateur et la présentation des relevés PDF de **Versements** (`PartnerSettlementDocument`, appelé par `PartnerFinance::getSettlementPdf`).
  - Afficher la référence, la date, la formule, la période couverte, le montant payé par carte et les crédits iziLife utilisés le cas échéant.
  - Reprendre les données fiscales enregistrées lors du paiement (`fiscal_snapshot`). Afficher la remise éventuelle, la base HT après remise, le taux et le montant de TVA, puis le total TTC. Quand la TVA n’est pas collectée, afficher le motif fiscal enregistré. Le PDF garde les montants d’origine même si le régime fiscal change.
  - Vérifier en recette un paiement avec remise, un paiement avec TVA collectée et un paiement sans collecte de TVA.
  - Télécharger le document depuis le Partner Space, sur une transaction accessible au compte connecté.
  - Cas de recette à reprendre : renouvellement de l’abonnement test n° 4, transaction n° 210, 0,54 € sur la carte et 194 crédits utilisés.

## Recette des abonnements

- [x] **Deux abonnements distincts pour le Partner 2, validés en production le 12 décembre 2026.** Le Food Court garde l’abonnement n° 5 et la gratuité jusqu’au 11 mars 2027 inclus. Le Restaurant a son propre abonnement n° 6, activé à 19,99 € au tarif de lancement avec 200 crédits et 0 € sur la carte. Les deux fiches ont la gestion du menu. La Page DJ garde son accès gratuit et son devis indépendant à 28,49 €, au deuxième rang payant.
- [x] **Renouvellement des deux fiches à la même échéance.** Le Food Court a renouvelé à 0 € (transaction n° 218). Le Restaurant a renouvelé à 19,99 € avec 200 crédits (n° 219). Le second passage du cron a donné zéro renouvellement.
- [x] **Fin de gratuité simulée.** Le Food Court a renouvelé à 28,49 € avec 285 crédits et 0 € sur la carte (n° 220). L’offre a été restaurée jusqu’au 11 mars 2027 inclus. Les deux prochaines échéances sont au 12 janvier 2027.

- [ ] **Reprise après suspension.** Dans **Abonnements**, ouvrir la fiche suspendue et choisir **Réactiver cet abonnement**. Vérifier que la fiche reste suspendue après un abandon ou un refus. Après paiement, contrôler que le même abonnement redevient actif, que les droits payants sont rétablis et que la prochaine échéance part de la date de reprise. Vérifier que le cron ignore l’ancienne échéance, puis prélève une seule fois à la prochaine. Contrôler qu’une seconde fiche du Partner conserve ses dates et ses droits.

## Événements et programmation

- [x] **Définition de la programmation.** Une entrée est soit un créneau `EventProgrammation`, soit un `LocalEvent` dont le `parent_id` désigne l’événement principal. L’événement enfant apparaît dans la programmation du parent.
- [x] **Héritage des éditions et occurrences.** La recette PS confirme qu’une édition de série et une occurrence récurrente peuvent remplacer un créneau hérité et conserver les autres. Le rendu a aussi été vérifié en FO sur l’édition de série.
- [ ] **Catégories.** Conserver une catégorie principale sur l’événement et utiliser les catégories de ses entrées de programmation pour le faire ressortir dans les recherches concernées.

## Newsletter Pro

- [x] **Publication et envoi.** Le BO confirme l’envoi à deux Partners de test et la notification est visible dans le PS du Partner 2.
- [x] **Liens Lieu, Commerce et Événement.** Les trois cartes insérées depuis le sélecteur ouvrent la bonne fiche FO. L’e-mail de recette du 13 décembre 2026 a été envoyé aux deux Partners de test avec ces trois cartes et un lien direct vers la Page Falvino.
- [ ] **Carte Page.** Le sélecteur produit la référence, mais le rendu en production affiche « Objet introuvable ». Le résolveur BO prend en charge les Pages en local. Vérifier la carte native dans l’aperçu après livraison.

## Offres d’abonnement

- [ ] **Gratuité ciblée.** Permettre de choisir explicitement jusqu’à deux fiches, avec une seule gratuité sans limite de durée par Partner. Prévoir une durée en mois pour les autres gratuités.
- [ ] **Remise Partner sur les autres fiches.** Prévoir une remise en pourcentage distincte de la gratuité, avec une durée en mois à partir du premier abonnement éligible de chaque fiche ou jusqu’à désactivation.
- [ ] **Calcul du meilleur tarif.** Comparer pour chaque fiche le prix catalogue, le tarif dégressif, la promotion générale et l’offre Partner applicables à l’échéance. Retenir le plus bas, puis appliquer les crédits iziLife. Vérifier qu’une fiche offerte à 0 € ne compte pas dans le dégressif tant qu’elle bénéficie de la gratuité. Une fiche réglée en crédits compte comme payante.
