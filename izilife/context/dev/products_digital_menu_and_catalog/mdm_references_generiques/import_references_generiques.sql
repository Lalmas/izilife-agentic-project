-- MariaDB. À lancer dans la base iziLife après les migrations Catalogue V2
-- et 022_ProductFamily_Data.sql, dans une session dédiée sans transaction ouverte.
-- Déposer les JPEG du dossier statics/products/ sous les mêmes clés dans le CDN.
-- Les clés primaires sont allouées par la base. L'UID et le nom de fichier
-- dérivent d'une clé de référence stable. Éviter de renommer ces clés.
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

DELIMITER $$
BEGIN NOT ATOMIC
    DECLARE import_lock VARCHAR(64);
    DECLARE locked INT DEFAULT 0;
    DECLARE image_type TINYINT UNSIGNED;
    DECLARE internal_media TINYINT UNSIGNED;
    DECLARE standard_kind TINYINT UNSIGNED;
    DECLARE simple_type TINYINT UNSIGNED;
    DECLARE standard_order TINYINT UNSIGNED;
    DECLARE new_condition TINYINT UNSIGNED;
    DECLARE euro_currency SMALLINT UNSIGNED;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        DROP TEMPORARY TABLE IF EXISTS tmp_mdm_generiques_izi;
        IF locked = 1 THEN
            DO RELEASE_LOCK(import_lock);
        END IF;
        RESIGNAL;
    END;

    SET import_lock = CONCAT('izi-mdm-gen-', MD5(DATABASE()));
    SELECT GET_LOCK(import_lock, 10) INTO locked;
    IF COALESCE(locked, 0) <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Import catalogue déjà en cours ou base non sélectionnée.';
    END IF;

    CREATE TEMPORARY TABLE tmp_mdm_generiques_izi (
        slug VARCHAR(64) PRIMARY KEY,
        label VARCHAR(100) NOT NULL,
        family_slug VARCHAR(140) NOT NULL,
        description TEXT NOT NULL,
        filename VARCHAR(255) NOT NULL UNIQUE,
        sha1 CHAR(40) NOT NULL,
        product_uid CHAR(32) AS (MD5(CONCAT('IZILIFE:MDM:GENERIC:', slug))) PERSISTENT
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

    INSERT INTO tmp_mdm_generiques_izi (slug, label, family_slug, description, filename, sha1)
    VALUES
        ('welsh', 'Welsh', 'plats-prepares', 'Pain grillé gratiné au cheddar fondu.', 'pdct_m_mdm_generique_welsh.jpg', '8b469d2fa53b8082444a055cf354ec6a0d291898'),
        ('sandwich-au-thon', 'Sandwich au thon', 'sandwich', 'Sandwich garni de thon.', 'pdct_m_mdm_generique_sandwich-au-thon.jpg', 'f28e2e9a7591853d021fe37737045e2e1952dead'),
        ('arancini', 'Arancini', 'plat-de-riz', 'Boulettes de riz panées et dorées, spécialité sicilienne.', 'pdct_m_mdm_generique_arancini.jpg', '2dc20c7ddf9970792c8c465777adba245f1256bc'),
        ('cola-verre', 'Cola servi au verre', 'cola', 'Soda au cola servi au verre.', 'pdct_m_mdm_generique_cola-verre.jpg', 'bf3594ddfbd3943f0b322cc161ba3888c33265af'),
        ('eau-plate-verre', 'Eau plate au verre', 'eau', 'Eau plate servie au verre.', 'pdct_m_mdm_generique_eau-plate-verre.jpg', '2b9d5187a32b703deda45eb8797fc08de97b36c1'),
        ('eau-gazeuse-verre', 'Eau gazeuse au verre', 'eau', 'Eau pétillante servie au verre.', 'pdct_m_mdm_generique_eau-gazeuse-verre.jpg', '4312eddee4723f42d6459d77ff4e1a4c79fb4ce1'),
        ('limonade-verre', 'Limonade au verre', 'limonade', 'Limonade pétillante servie au verre.', 'pdct_m_mdm_generique_limonade-verre.jpg', 'cde28be59f72d21c869ca441d860c6792e64add6'),
        ('citronnade', 'Citronnade', 'limonade', 'Boisson fraîche au citron.', 'pdct_m_mdm_generique_citronnade.jpg', 'aac1acbd9f1c7d61920cd28e120b12f2b468b23a'),
        ('the-glace', 'Thé glacé', 'the', 'Thé servi froid.', 'pdct_m_mdm_generique_the-glace.jpg', 'ee85f977ba64a88718367221df6bc618730b6d93'),
        ('jus-orange', 'Jus d’orange', 'jus-de-fruit', 'Jus d’orange servi au verre.', 'pdct_m_mdm_generique_jus-orange.jpg', '3f793bf58d16fc54763da24e03162555734d6fd3'),
        ('jus-pomme', 'Jus de pomme', 'jus-de-fruit', 'Jus de pomme servi au verre.', 'pdct_m_mdm_generique_jus-pomme.jpg', 'f14689578056c94064e3a8cc4264e27f0c56834f'),
        ('jus-ananas', 'Jus d’ananas', 'jus-de-fruit', 'Jus d’ananas servi au verre.', 'pdct_m_mdm_generique_jus-ananas.jpg', '7d951f7d2128c7771eb3c642c17c9d961fc87935'),
        ('jus-tomate', 'Jus de tomate', 'jus-de-fruit', 'Jus de tomate servi au verre.', 'pdct_m_mdm_generique_jus-tomate.jpg', 'aa6f1aefcd1b5d3937520208db25cd0b1fd6cd48'),
        ('smoothie-fraise', 'Smoothie à la fraise', 'smoothie', 'Boisson mixée à la fraise.', 'pdct_m_mdm_generique_smoothie-fraise.jpg', '91ae392f25856e60dd3bf0008b0364c5d90355dc'),
        ('milkshake-vanille', 'Milkshake à la vanille', 'milkshake', 'Boisson lactée frappée à la vanille.', 'pdct_m_mdm_generique_milkshake-vanille.jpg', '02852a05ff204ed58b3a6d53c7b84f7d80d447c9'),
        ('virgin-mojito', 'Virgin Mojito', 'mocktail', 'Cocktail sans alcool au citron vert et à la menthe.', 'pdct_m_mdm_generique_virgin-mojito.jpg', 'b91169720230774d4be8e649f01eaf8380d2dc69'),
        ('espresso', 'Espresso', 'espresso', 'Café court et concentré.', 'pdct_m_mdm_generique_espresso.jpg', '758e04cbd67a93db2ef525c462b5ebd051684054'),
        ('double-espresso', 'Double espresso', 'espresso', 'Double dose d’espresso.', 'pdct_m_mdm_generique_double-espresso.jpg', '5645af8669c26d92d22b965c2baf42aa41e41493'),
        ('americano', 'Café americano', 'cafe', 'Espresso allongé à l’eau chaude.', 'pdct_m_mdm_generique_americano.jpg', '807db08c2c0a286984299b474944f13b7b3db04e'),
        ('ristretto', 'Ristretto', 'espresso', 'Espresso très court.', 'pdct_m_mdm_generique_ristretto.jpg', 'd8da1c1e0ec2d98bfaaa79abe9a870e5a8b09dc1'),
        ('cappuccino', 'Cappuccino', 'cappuccino', 'Espresso avec lait chaud et mousse de lait.', 'pdct_m_mdm_generique_cappuccino.jpg', 'f9ffdbb1203d96fcdbb6c2ebf652c784bc367b85'),
        ('latte', 'Caffè latte', 'latte', 'Espresso et lait chaud, avec une fine couche de mousse.', 'pdct_m_mdm_generique_latte.jpg', '5b0ef0e05c9a4876f1c830dff5438075583dad3c'),
        ('latte-macchiato', 'Latte macchiato', 'latte', 'Lait chaud et mousse de lait marqués d’un espresso.', 'pdct_m_mdm_generique_latte-macchiato.jpg', 'de18b45eddfc85751944139c5b9ade1385d16f7f'),
        ('flat-white', 'Flat white', 'cafe', 'Espresso accompagné de lait à la texture fine et mousseuse.', 'pdct_m_mdm_generique_flat-white.jpg', 'c69ca903bd47e83ca788bec81b454960502cba3f'),
        ('the-noir', 'Thé noir', 'the', 'Infusion de thé noir.', 'pdct_m_mdm_generique_the-noir.jpg', 'bd56a3b1cc40dee1ea2f3654560dd61a3474b188'),
        ('the-vert', 'Thé vert', 'the', 'Infusion de thé vert.', 'pdct_m_mdm_generique_the-vert.jpg', '903807216d192690a57dffb82c33bf5a9f88383c'),
        ('the-menthe', 'Thé à la menthe', 'the', 'Thé parfumé à la menthe.', 'pdct_m_mdm_generique_the-menthe.jpg', '9322d99c30a00317b7db8a6366bb74cceabc876d'),
        ('chai-latte', 'Chaï latte', 'the', 'Thé épicé servi avec du lait.', 'pdct_m_mdm_generique_chai-latte.jpg', 'a8601098ac5afdcd66f721b301b85e3d6850e06b'),
        ('matcha-latte', 'Matcha latte', 'the', 'Thé vert matcha servi avec du lait.', 'pdct_m_mdm_generique_matcha-latte.jpg', '8a1dbae7eac1fc5019d021eef2a22e81b16c66aa'),
        ('chocolat-chaud', 'Chocolat chaud', 'chocolat-chaud', 'Boisson chaude au chocolat.', 'pdct_m_mdm_generique_chocolat-chaud.jpg', '1a876478faaa3f3fce69813ac303e6d1277b3cae'),
        ('biere-blonde-pression', 'Bière blonde pression', 'biere', 'Bière blonde servie à la pression.', 'pdct_m_mdm_generique_biere-blonde-pression.jpg', '15e80cd1f75df8e89d3f58fcbc3736333e2de632'),
        ('biere-blanche', 'Bière blanche au verre', 'biere', 'Bière blanche servie au verre.', 'pdct_m_mdm_generique_biere-blanche.jpg', 'cf7ff90bb0b605c08c7c7c700c0a24b30385e3c9'),
        ('biere-ipa', 'IPA au verre', 'biere', 'Bière de style India Pale Ale, servie au verre.', 'pdct_m_mdm_generique_biere-ipa.jpg', 'ba52e946776170c937a1fb35c746a6a51b45e8b6'),
        ('cidre-verre', 'Cidre au verre', 'cidre', 'Cidre servi au verre.', 'pdct_m_mdm_generique_cidre-verre.jpg', 'ed3118bcdefed1b79379472b747c42e7b8fc9d53'),
        ('vin-rouge-verre', 'Vin rouge au verre', 'vin', 'Vin rouge servi au verre.', 'pdct_m_mdm_generique_vin-rouge-verre.jpg', '9a6e6c4612d9223b51bd03b0323a6377300dfd3a'),
        ('vin-blanc-verre', 'Vin blanc au verre', 'vin', 'Vin blanc servi au verre.', 'pdct_m_mdm_generique_vin-blanc-verre.jpg', 'a488fd4dcd241067129aaf81307d41b1abd5cc90'),
        ('vin-rose-verre', 'Vin rosé au verre', 'vin', 'Vin rosé servi au verre.', 'pdct_m_mdm_generique_vin-rose-verre.jpg', '35174787e879ede45f3bfbd8ed95e3e1e9ba8081'),
        ('champagne-flute', 'Champagne à la flûte', 'champagne-effervescent', 'Champagne servi à la flûte.', 'pdct_m_mdm_generique_champagne-flute.jpg', '41fffd3046a84b0df7dbb804bad300bb2a9b1dc2'),
        ('mojito', 'Mojito', 'cocktail', 'Cocktail au rhum, au citron vert et à la menthe.', 'pdct_m_mdm_generique_mojito.jpg', 'f60048aecc41b40dfc15cd9e259b8d08faf84e13'),
        ('spritz', 'Spritz', 'cocktail', 'Cocktail pétillant à base d’apéritif amer.', 'pdct_m_mdm_generique_spritz.jpg', '1c4f9abdd10d17df7ec6d91bfa2d43ed14ffe011'),
        ('gin-tonic', 'Gin tonic', 'cocktail', 'Cocktail de gin et d’eau tonique.', 'pdct_m_mdm_generique_gin-tonic.jpg', '322bcd2553c21c420370cbf48b4663151aec3de4'),
        ('margarita', 'Margarita', 'cocktail', 'Cocktail à base de tequila et d’agrumes.', 'pdct_m_mdm_generique_margarita.jpg', '277f0dd4f8d303488196f9599da5310cb881f84f'),
        ('pina-colada', 'Piña colada', 'cocktail', 'Cocktail au rhum, à l’ananas et à la noix de coco.', 'pdct_m_mdm_generique_pina-colada.jpg', '509f094286e59da4b584f70a39cba78aa31f5fb8'),
        ('moscow-mule', 'Moscow mule', 'cocktail', 'Cocktail à base de vodka, de ginger beer et de citron vert.', 'pdct_m_mdm_generique_moscow-mule.jpg', '1870117d0474d8a9002a9a9d517fd12eb39483c5'),
        ('negroni', 'Negroni', 'cocktail', 'Cocktail de gin, de vermouth rouge et d’amer.', 'pdct_m_mdm_generique_negroni.jpg', '89bbd1ee351d3f7e76ca9082a3bb5062899b019e'),
        ('espresso-martini', 'Espresso martini', 'cocktail', 'Cocktail à base de café espresso et de vodka.', 'pdct_m_mdm_generique_espresso-martini.jpg', '75bd714981151c39202d3efff3d865ee9ab5dfb4'),
        ('daiquiri', 'Daiquiri', 'cocktail', 'Cocktail de rhum au citron vert.', 'pdct_m_mdm_generique_daiquiri.jpg', 'f397c113095bf15180c4364de4985537044e72e1'),
        ('bloody-mary', 'Bloody Mary', 'cocktail', 'Cocktail à base de vodka et de jus de tomate.', 'pdct_m_mdm_generique_bloody-mary.jpg', '08de826eb63bae1942b088d67a8a564461c6a0ef'),
        ('croissant-beurre', 'Croissant au beurre', 'viennoiserie', 'Croissant doré au feuilletage beurré.', 'pdct_m_mdm_generique_croissant-beurre.jpg', '5ba1d0c6090b8e0cd8e9c6344f82de662cb06c49'),
        ('pain-au-chocolat', 'Pain au chocolat', 'viennoiserie', 'Viennoiserie feuilletée garnie de barres de chocolat.', 'pdct_m_mdm_generique_pain-au-chocolat.jpg', '71cb7ffb4489f7f0ac59db6ccf831de46abc0c67'),
        ('chausson-aux-pommes', 'Chausson aux pommes', 'viennoiserie', 'Pâte feuilletée dorée, garnie de compote de pommes.', 'pdct_m_mdm_generique_chausson-aux-pommes.jpg', '16fdec003ac99a93b0f9354db458ed1f073018a7'),
        ('pain-aux-raisins', 'Pain aux raisins', 'viennoiserie', 'Viennoiserie en spirale à la crème pâtissière et aux raisins secs.', 'pdct_m_mdm_generique_pain-aux-raisins.jpg', 'a69d0849296ff1361e4a5a4764c79937b1dbee38'),
        ('brioche-nature', 'Brioche nature', 'viennoiserie', 'Brioche dorée à la mie moelleuse.', 'pdct_m_mdm_generique_brioche-nature.jpg', '4554437619a3af2ac6f2e3e029cd16edc9399ed5'),
        ('brioche-suisse', 'Brioche suisse', 'viennoiserie', 'Brioche garnie de crème pâtissière et de pépites de chocolat.', 'pdct_m_mdm_generique_brioche-suisse.jpg', 'b7e501a26ab83ad24b2bb639fc23a033b7c5d7cd'),
        ('chouquettes', 'Chouquettes', 'viennoiserie', 'Petits choux dorés au sucre perlé.', 'pdct_m_mdm_generique_chouquettes.jpg', '46fd84cced0d500137a10afa1fa6b55abd1cbb17'),
        ('baguette-tradition', 'Baguette tradition', 'pain', 'Baguette de tradition à la croûte croustillante.', 'pdct_m_mdm_generique_baguette-tradition.jpg', 'dfcec7d428f37bf4e14180d51f09ce60518c894e'),
        ('flan-patissier', 'Flan pâtissier', 'tarte-sucree', 'Part de flan à la vanille, cuite sur pâte.', 'pdct_m_mdm_generique_flan-patissier.jpg', 'a2c65df6799f17d1aeab75f45dadea554e8d4ac3'),
        ('eclair-chocolat', 'Éclair au chocolat', 'gateau', 'Éclair en pâte à choux, garni et glacé au chocolat.', 'pdct_m_mdm_generique_eclair-chocolat.jpg', 'ef68dd1a8972ea8136e69908ed1ae36f19f1e48c'),
        ('tartelette-citron', 'Tartelette au citron meringuée', 'tarte-sucree', 'Tartelette à la crème de citron et à la meringue dorée.', 'pdct_m_mdm_generique_tartelette-citron.jpg', '2a8f27aefe67c5c6cb7451fdd8244278ef4ba9a1'),
        ('millefeuille', 'Mille-feuille', 'gateau', 'Feuilletage croustillant, crème pâtissière et glaçage marbré.', 'pdct_m_mdm_generique_millefeuille.jpg', 'd91b476bc0bb6941e198e2760ab84f00853d0b2d'),
        ('madeleine', 'Madeleine', 'gateau', 'Petit gâteau moelleux en forme de coquille.', 'pdct_m_mdm_generique_madeleine.jpg', '761b9fda5b9a403b79d3e73b548c8498e8046211'),
        ('cookie-chocolat', 'Cookie aux pépites de chocolat', 'biscuit', 'Cookie doré aux morceaux de chocolat.', 'pdct_m_mdm_generique_cookie-chocolat.jpg', '59317ef35d74f072e55bed9f57de33e1fcb230ef'),
        ('sandwich-jambon-beurre', 'Sandwich jambon-beurre', 'sandwich', 'Demi-baguette garnie de jambon cuit et de beurre.', 'pdct_m_mdm_generique_sandwich-jambon-beurre.jpg', 'bf19e02b3c25c8a8f879fdbd4c1647ec7d12402a'),
        ('croque-monsieur', 'Croque-monsieur', 'sandwich', 'Sandwich chaud au jambon et au fromage gratiné.', 'pdct_m_mdm_generique_croque-monsieur.jpg', '35976243c1f2c6afd87ab506d95954d82f5251b8'),
        ('quiche-lorraine', 'Quiche lorraine', 'tarte-salee-quiche', 'Part de quiche dorée aux lardons.', 'pdct_m_mdm_generique_quiche-lorraine.jpg', 'fafdf9d146cef000fd2bfe9bbef8264d15530286'),
        ('focaccia-romarin', 'Focaccia au romarin', 'pain', 'Pain italien moelleux à l’huile d’olive et au romarin.', 'pdct_m_mdm_generique_focaccia-romarin.jpg', '4bbf7b5fe8023fd006b21b719b85c9bbce4d9359'),
        ('crepe-sucre', 'Crêpe au sucre', 'gateau', 'Crêpe fine servie avec du sucre.', 'pdct_m_mdm_generique_crepe-sucre.jpg', 'e8cbe7a2a7b966a4ac1336a45d89b14db4beefef'),
        ('frites', 'Frites', 'plats-prepares', 'Portion de frites dorées.', 'pdct_m_mdm_generique_frites.jpg', '85970ba6c49a7d271d5bc767d5b53a21f7c223f1');

    START TRANSACTION;

    SELECT MIN(id) INTO image_type FROM MediaType WHERE string_id = 'IMG';
    SELECT MIN(id) INTO internal_media FROM MediaManagementType WHERE string_id = 'INT';
    SELECT MIN(id) INTO standard_kind FROM ProductKind WHERE string_id = 'STANDARD';
    SELECT MIN(id) INTO simple_type FROM ProductType WHERE string_id = 'produit-simple';
    SELECT MIN(id) INTO standard_order FROM ProductOrderType WHERE name = 'Vente classique';
    SELECT MIN(id) INTO new_condition FROM ProductCondition WHERE name = 'Neuf';
    SELECT MIN(id) INTO euro_currency FROM Currency WHERE currency_code = 'EUR';

    IF image_type IS NULL OR internal_media IS NULL OR standard_kind IS NULL
       OR simple_type IS NULL OR standard_order IS NULL OR new_condition IS NULL
       OR euro_currency IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Types iziLife requis absents. Vérifiez le schéma et ses données initiales.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM tmp_mdm_generiques_izi s
        LEFT JOIN ProductFamily f ON f.string_id = s.family_slug
              AND f.is_active = 1 AND f.validation_status = 'VALIDATED'
        WHERE f.id IS NULL
    ) THEN
        SELECT DISTINCT s.family_slug AS famille_absente_ou_inactive
        FROM tmp_mdm_generiques_izi s
        LEFT JOIN ProductFamily f ON f.string_id = s.family_slug
              AND f.is_active = 1 AND f.validation_status = 'VALIDATED'
        WHERE f.id IS NULL;
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Familles absentes, inactives ou non validées.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM tmp_mdm_generiques_izi s JOIN Product p ON p.unique_id = s.product_uid
        WHERE p.is_reference <> 1 OR p.shop_id IS NOT NULL OR p.place_id IS NOT NULL
           OR p.page_id IS NOT NULL OR p.partner_id IS NOT NULL OR p.network_id IS NOT NULL
           OR p.special_group_code IS NOT NULL
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un UID réservé au lot est déjà utilisé par un produit hors référence générique.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM tmp_mdm_generiques_izi s
        JOIN ProductFamily f ON f.string_id = s.family_slug
        JOIN Product p ON p.is_reference = 1 AND p.primary_product_family_id = f.id
                      AND p.name = s.label AND p.unique_id <> s.product_uid
        WHERE p.shop_id IS NULL AND p.place_id IS NULL AND p.page_id IS NULL
          AND p.partner_id IS NULL AND p.network_id IS NULL
          AND NULLIF(p.barcode, '') IS NULL
    ) THEN
        SELECT s.slug, p.id, p.name
        FROM tmp_mdm_generiques_izi s
        JOIN ProductFamily f ON f.string_id = s.family_slug
        JOIN Product p ON p.is_reference = 1 AND p.primary_product_family_id = f.id
                      AND p.name = s.label AND p.unique_id <> s.product_uid
        WHERE p.shop_id IS NULL AND p.place_id IS NULL AND p.page_id IS NULL
          AND p.partner_id IS NULL AND p.network_id IS NULL
          AND NULLIF(p.barcode, '') IS NULL;
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Référence centrale homonyme. Vérifiez le rapprochement avant import.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM tmp_mdm_generiques_izi s JOIN Media m ON m.integration_path = s.filename
        LEFT JOIN MediaLibraryMetadata metadata ON metadata.media_id = m.id
        WHERE m.media_type_id <> image_type OR m.media_management_type_id <> internal_media
           OR NOT (m.sha1_hash <=> s.sha1)
           OR (metadata.storage_directory IS NOT NULL AND metadata.storage_directory <> 'statics/products/')
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un nom de fichier du lot existe déjà avec un média ou une empreinte différents.';
    END IF;

    INSERT INTO Media (
        title, media_type_id, media_management_type_id, integration_path, sha1_hash, is_active
    )
    SELECT s.label, image_type, internal_media, s.filename, s.sha1, 1
    FROM tmp_mdm_generiques_izi s
    LEFT JOIN Media m ON m.integration_path = s.filename
    WHERE m.id IS NULL;

    INSERT INTO MediaLibraryMetadata (media_id, storage_directory, rights_note)
    SELECT m.id, 'statics/products/', 'Illustration générée pour une référence générique iziLife.'
    FROM tmp_mdm_generiques_izi s
    JOIN Media m ON m.integration_path = s.filename
    LEFT JOIN MediaLibraryMetadata metadata ON metadata.media_id = m.id
    WHERE metadata.media_id IS NULL;

    INSERT INTO Product (
        unique_id, product_kind, product_type, product_order_type, product_condition_id,
        name, product_description, product_currency, price, is_active, status, source_language_id,
        is_reference, reference_validation_status, primary_product_family_id, product_picture,
        shop_id, place_id, page_id, partner_id, network_id, reference_product_id, mdm_product_id, barcode
    )
    SELECT s.product_uid, standard_kind, simple_type, standard_order, new_condition,
           s.label, s.description, euro_currency, 0, 1, 1, 1,
           1, 'VALIDATED', f.id, m.id, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL
    FROM tmp_mdm_generiques_izi s
    JOIN ProductFamily f ON f.string_id = s.family_slug
    JOIN Media m ON m.integration_path = s.filename
    LEFT JOIN Product p ON p.unique_id = s.product_uid
    WHERE p.id IS NULL;

    INSERT INTO ProductMedias (product_id, media_id, is_principal)
    SELECT p.id, m.id, 1
    FROM tmp_mdm_generiques_izi s
    JOIN Product p ON p.unique_id = s.product_uid
    JOIN Media m ON m.integration_path = s.filename AND m.id = p.product_picture
    LEFT JOIN ProductMedias pm ON pm.product_id = p.id AND pm.media_id = m.id
    WHERE pm.product_id IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM ProductMedias principal
          WHERE principal.product_id = p.id AND principal.is_principal = 1
      );

    COMMIT;

    SELECT s.slug, p.id AS reference_id, p.unique_id, f.string_id AS famille,
           p.product_picture AS media_id, m.integration_path AS photo_active
    FROM tmp_mdm_generiques_izi s
    JOIN Product p ON p.unique_id = s.product_uid
    JOIN ProductFamily f ON f.id = p.primary_product_family_id
    LEFT JOIN Media m ON m.id = p.product_picture AND m.is_active = 1
    ORDER BY s.label;

    DROP TEMPORARY TABLE tmp_mdm_generiques_izi;
    DO RELEASE_LOCK(import_lock);
END$$
DELIMITER ;
