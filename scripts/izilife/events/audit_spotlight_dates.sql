-- Lecture seule. Candidats à vérifier contre la billetterie du Spotlight.
-- Une plage sur plusieurs jours ou deux séances le même jour ne sont pas
-- à elles seules des preuves d'erreur.

SELECT
    e.id, e.unique_id, e.title, e.representation_id, e.is_another_date_of,
    e.event_start_date, e.event_start_hour, e.event_end_date, e.event_end_hour,
    COALESCE(s.name, p.name, e.address) AS venue,
    e.scrapped_from, e.access_link
FROM LocalEvent AS e
LEFT JOIN Shop AS s ON s.id = e.event_shop
LEFT JOIN Place AS p ON p.id = e.event_place
WHERE e.is_active = 1
  AND GREATEST(e.event_start_date, COALESCE(e.event_end_date, e.event_start_date)) >= CURRENT_DATE
  AND (LOWER(COALESCE(s.name, p.name, e.address, '')) LIKE '%spotlight%'
       OR LOWER(COALESCE(e.scrapped_from, '')) LIKE '%spotlight%')
  AND (
      e.event_end_date > e.event_start_date
      OR TIMESTAMP(e.event_end_date, e.event_end_hour) <= TIMESTAMP(e.event_start_date, e.event_start_hour)
  )
ORDER BY e.event_start_date, e.event_start_hour, e.id;

SELECT
    a.id AS first_id, b.id AS second_id,
    a.unique_id AS first_ref, b.unique_id AS second_ref,
    a.title AS first_title, b.title AS second_title,
    a.representation_id AS first_representation, b.representation_id AS second_representation,
    a.event_start_date, a.event_start_hour AS first_hour, b.event_start_hour AS second_hour,
    a.event_end_date AS first_end_date, b.event_end_date AS second_end_date,
    a.basic_price AS first_price, b.basic_price AS second_price,
    a.scrapped_from AS first_source, b.scrapped_from AS second_source
FROM LocalEvent AS a
JOIN LocalEvent AS b
    ON a.id < b.id
   AND a.event_start_date = b.event_start_date
   AND (
       (a.event_shop IS NOT NULL AND a.event_shop = b.event_shop)
       OR (a.event_place IS NOT NULL AND a.event_place = b.event_place)
       OR (a.city_id = b.city_id AND a.address <> '' AND a.address = b.address)
   )
   AND (
       (a.representation_id IS NOT NULL AND a.representation_id = b.representation_id)
       OR LOWER(TRIM(a.title)) = LOWER(TRIM(b.title))
   )
LEFT JOIN Shop AS s ON s.id = a.event_shop
LEFT JOIN Place AS p ON p.id = a.event_place
WHERE a.is_active = 1 AND b.is_active = 1
  AND a.event_start_date >= CURRENT_DATE
  AND (LOWER(COALESCE(s.name, p.name, a.address, '')) LIKE '%spotlight%'
       OR LOWER(COALESCE(a.scrapped_from, '')) LIKE '%spotlight%'
       OR LOWER(COALESCE(b.scrapped_from, '')) LIKE '%spotlight%')
ORDER BY a.event_start_date, a.event_start_hour, a.id, b.id;
