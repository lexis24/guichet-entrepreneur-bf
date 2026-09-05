-- ============================================================================
-- MIGRATION 001 — Recherche hybride (vectoriel + lexical)
--
-- ⚠️  CE SCRIPT N'A PAS ÉTÉ EXÉCUTÉ. Il est fourni prêt à l'emploi ;
--     lancez-le vous-même, en connaissance de cause (voir « Impact » plus bas).
--
-- ── POURQUOI ────────────────────────────────────────────────────────────────
-- La recherche est aujourd'hui purement vectorielle (voyage-3 + pgvector).
-- L'embedding capture le SENS mais dilue les termes rares et exacts, très
-- présents dans ce corpus juridique :
--
--     IFU · CEFORE · RCCM · SYSCOHADA · ABNORM · TEC UEMOA
--     « article 371 » · « décret 1748-2024 » · « arrêté 110 »
--
-- Une question du type « que dit l'article 371 ? » peut ainsi remonter des
-- passages thématiquement proches mais ne contenant pas l'article demandé.
-- Une recherche lexicale (BM25 via tsvector) retrouve ces termes de façon
-- exacte ; la fusion des deux classements (RRF) combine les deux forces.
--
-- ── ÉTAT ACTUEL DE LA BASE (constaté) ───────────────────────────────────────
--   Table    : documents(id, contenu, source, thematique, embedding vector)
--   Volume   : 9 335 chunks · 331 documents · 9 thématiques
--   Extensions installées : plpgsql, vector          ← ni pg_trgm ni unaccent
--   Index    : documents_pkey, documents_embedding_idx (HNSW),
--              documents_thematique_idx (btree)
--
-- ── CHOIX TECHNIQUE ─────────────────────────────────────────────────────────
-- tsvector + GIN plutôt que pg_trgm :
--   * tsvector fait de la recherche PLEIN TEXTE (lemmatisation française,
--     pondération BM25-like via ts_rank_cd) — c'est ce qu'on veut ici ;
--   * pg_trgm fait de la similarité de CHAÎNES (fautes de frappe, noms
--     approchants) : utile pour un autocomplétion, pas pour du contenu ;
--   * tsvector est fourni en standard par PostgreSQL, donc disponible sur
--     Neon sans extension supplémentaire à autoriser.
--
-- La colonne est GÉNÉRÉE (« GENERATED ALWAYS AS … STORED ») : elle reste
-- automatiquement synchronisée avec « contenu », y compris pour les futurs
-- chunks insérés par index_builder_neon.py. Aucune modification de
-- l'indexeur n'est nécessaire.
--
-- ── IMPACT ──────────────────────────────────────────────────────────────────
--   * AUCUNE réindexation : les embeddings existants ne sont pas touchés.
--   * AUCUNE suppression : opérations purement additives.
--   * Durée   : quelques secondes à quelques minutes sur 9 335 lignes.
--   * Stockage : +30 à 60 Mo environ (colonne tsvector + index GIN).
--   * Réversible intégralement (voir la section ROLLBACK en fin de fichier).
--   * Pendant la création de l'index, les écritures sur la table sont
--     bloquées — d'où CONCURRENTLY, à lancer HORS transaction.
--
-- ── EXÉCUTION ───────────────────────────────────────────────────────────────
--   psql "$DATABASE_URL" -f migrations/001_recherche_hybride.sql
--
--   …ou collez le contenu dans le SQL Editor de la console Neon.
--   Faites d'abord une branche/sauvegarde Neon si vous voulez un filet.
--
-- ── ACTIVATION CÔTÉ APPLICATION ─────────────────────────────────────────────
-- La migration seule ne change RIEN au comportement de l'application.
-- Une fois exécutée, ajoutez dans config.py :
--
--     HYBRID_SEARCH_ENABLED = True
--
-- et branchez la fusion RRF dans rag_pipeline.retrieve_documents().
-- Tant que le drapeau est absent ou faux, la recherche reste strictement
-- vectorielle, à l'identique d'aujourd'hui.
-- ============================================================================


-- ── 1. Colonne plein texte, dérivée automatiquement de « contenu » ──────────
-- 'french' active la lemmatisation française (« sociétés » → « societ ») et
-- le filtrage des mots vides. Le corpus étant entièrement francophone, c'est
-- la configuration adaptée.
ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS contenu_tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('french', coalesce(contenu, ''))) STORED;


-- ── 2. Index GIN pour la recherche lexicale ─────────────────────────────────
-- CONCURRENTLY : ne verrouille pas la table en écriture.
-- ⚠️  Ne peut PAS s'exécuter dans un bloc transactionnel. Si votre client
--     ouvre une transaction implicite, lancez cette instruction séparément.
CREATE INDEX CONCURRENTLY IF NOT EXISTS documents_contenu_tsv_idx
    ON documents USING gin (contenu_tsv);


-- ── 3. Vérifications ────────────────────────────────────────────────────────
-- 3a. La colonne est-elle peuplée ?
--     Attendu : total = 9335 (ou plus), vides = 0
-- SELECT count(*) AS total,
--        count(*) FILTER (WHERE contenu_tsv IS NULL
--                            OR contenu_tsv = ''::tsvector) AS vides
-- FROM documents;

-- 3b. Les termes rares sont-ils retrouvés ?
--     C'est précisément ce que la recherche vectorielle rate.
-- SELECT source,
--        ts_rank_cd(contenu_tsv, websearch_to_tsquery('french', 'IFU')) AS score
-- FROM documents
-- WHERE contenu_tsv @@ websearch_to_tsquery('french', 'IFU')
-- ORDER BY score DESC
-- LIMIT 10;

-- 3c. L'index est-il bien utilisé ?
-- EXPLAIN ANALYZE
-- SELECT id FROM documents
-- WHERE contenu_tsv @@ websearch_to_tsquery('french', 'CEFORE');


-- ── 4. Requête de référence pour la fusion RRF ──────────────────────────────
-- Reciprocal Rank Fusion : score = Σ 1 / (k + rang), k = 60 (valeur usuelle).
-- Fusionner des RANGS plutôt que des scores évite d'avoir à normaliser deux
-- échelles hétérogènes (distance cosinus vs ts_rank_cd).
--
-- Paramètres attendus : $1 = embedding (vector), $2 = texte de la question,
--                       $3 = top_k.
--
-- WITH vectoriel AS (
--     SELECT id, contenu, source, thematique,
--            row_number() OVER (ORDER BY embedding <=> $1::vector) AS rang
--     FROM documents
--     ORDER BY embedding <=> $1::vector
--     LIMIT $3
-- ),
-- lexical AS (
--     SELECT id, contenu, source, thematique,
--            row_number() OVER (
--                ORDER BY ts_rank_cd(contenu_tsv,
--                                    websearch_to_tsquery('french', $2)) DESC
--            ) AS rang
--     FROM documents
--     WHERE contenu_tsv @@ websearch_to_tsquery('french', $2)
--     LIMIT $3
-- )
-- SELECT COALESCE(v.id, l.id)                 AS id,
--        COALESCE(v.contenu, l.contenu)       AS contenu,
--        COALESCE(v.source, l.source)         AS source,
--        COALESCE(v.thematique, l.thematique) AS thematique,
--        COALESCE(1.0 / (60 + v.rang), 0)
--      + COALESCE(1.0 / (60 + l.rang), 0)     AS score
-- FROM vectoriel v
-- FULL OUTER JOIN lexical l ON v.id = l.id
-- ORDER BY score DESC
-- LIMIT $3;
--
-- NOTE : ajoutez le filtre « WHERE thematique = ANY($4) » dans LES DEUX CTE
--        pour respecter la sélection de thématiques de la sidebar.
-- NOTE : le reranking Voyage AI s'applique ENSUITE, inchangé. La recherche
--        hybride améliore le vivier de candidats, pas le classement final.


-- ── ROLLBACK ────────────────────────────────────────────────────────────────
-- Annulation complète, sans perte de données :
--
-- DROP INDEX CONCURRENTLY IF EXISTS documents_contenu_tsv_idx;
-- ALTER TABLE documents DROP COLUMN IF EXISTS contenu_tsv;
