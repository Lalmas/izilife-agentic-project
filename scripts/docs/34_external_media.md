# 34 — ElementExternalMedia

## But

Attacher des médias externes à un objet : Instagram, Facebook, TikTok, YouTube, website embed.

## Sheet

```text
izilife/external_media/{zone}-zone/external_media.xlsx
```

## Champs

```text
target_ref
target_type
target_string_id
target_id
media_source
external_url
embed_code
author_username
author_page_ref
display_order
is_active
statut
last_result
```

## Règle

Un média ou média externe ajouté directement depuis le BO ou le Partner Space doit avoir une fiche cible. Les tags complètent ce rattachement. Pour publier dans le feed iziLife, le point d’entrée est le `Post`, qui peut taguer des fiches sans cible directe. Voir la [règle produit sur les médias et le feed](../../izilife/context/Communautes_et_groupes/DECISIONS_FEED_2026-08-10.md#ajouts-sur-les-fiches-et-publications-dans-le-feed).

`target_ref` peut être une URL izilife ou un `string_id`.

Si `target_ref` est une URL izilife, le BO résout le scope.

Si `target_ref` est un `string_id`, `target_type` est obligatoire.
