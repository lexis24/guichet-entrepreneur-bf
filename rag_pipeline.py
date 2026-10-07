"""Pipeline RAG partagé par les modes Assistant et Coach.

Chaîne de traitement :

    question
      → enrichissement avec la question précédente
      → retrieve_documents()   (Voyage AI embeddings + pgvector / Neon)
      → rerank_documents()     (Voyage AI rerank)
      → filtrer_par_pertinence()   (seuil config.RERANK_THRESHOLD)
      → limiter_par_source()       (config.MAX_CHUNKS_PER_SOURCE)
      → build_context()
      → build_prompt_for_mode()  (contexte + historique résumé + question)

Les deux modes partagent EXACTEMENT le même code. Seuls diffèrent les
paramètres ``top_k`` / ``top_n`` (voir ``config.RETRIEVAL_PARAMS``) et
l'instruction de transition ajoutée en mode Coach.

Point d'entrée recommandé : :func:`preparer_requete`, qui retourne à la fois
le prompt et les documents RÉELLEMENT utilisés (pour construire le bloc
« Sources » côté Python plutôt que de dépendre du modèle).
``build_prompt_for_mode`` reste disponible et retourne le prompt seul.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

import psycopg2
from psycopg2 import pool as pg_pool
import voyageai

import config
from prompts import ASSISTANT_TRANSITION_INSTRUCTION, COACH_TRANSITION_INSTRUCTION

# ── Clients ──────────────────────────────────────────────────────────
vo = voyageai.Client(api_key=config.VOYAGE_API_KEY)


# ── Pool de connexions PostgreSQL ────────────────────────────────────
# Le RAG est exécuté dans des threads (asyncio.to_thread côté app.py) :
# ThreadedConnectionPool est la variante thread-safe de psycopg2.
# Le pool est créé paresseusement pour que l'import du module reste
# possible sans base accessible (tests, outillage).
_pool = None
_pool_lock = threading.Lock()


def _get_pool() -> pg_pool.ThreadedConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = pg_pool.ThreadedConnectionPool(
                    config.DB_POOL_MIN,
                    config.DB_POOL_MAX,
                    dsn=config.DATABASE_URL,
                )
    return _pool


class _ConnexionEmpruntee:
    """Emprunte une connexion au pool et la rend TOUJOURS, même en erreur.

    Une connexion cassée (``OperationalError`` / ``InterfaceError``) est
    rendue au pool avec ``close=True`` afin qu'elle soit remplacée plutôt
    que réutilisée : Neon ferme les connexions inactives, ce cas est normal.
    """

    def __init__(self):
        self._pool = _get_pool()
        self._conn = None

    def __enter__(self):
        self._conn = self._pool.getconn()
        return self._conn

    def __exit__(self, exc_type, exc, tb):
        if self._conn is None:
            return False
        cassee = exc_type is not None and issubclass(
            exc_type, (psycopg2.OperationalError, psycopg2.InterfaceError)
        )
        try:
            if not cassee:
                # Aucune écriture ici, mais on solde la transaction ouverte
                # par le SELECT pour ne pas rendre au pool une connexion
                # « idle in transaction ».
                self._conn.rollback()
        except Exception:
            cassee = True
        self._pool.putconn(self._conn, close=cassee)
        self._conn = None
        return False


def get_conn():
    """Ouvre une connexion PostgreSQL (Neon).

    Conservé pour la compatibilité (scripts, outillage). Le pipeline utilise
    désormais le pool via :class:`_ConnexionEmpruntee`.
    """
    return psycopg2.connect(config.DATABASE_URL)


def fermer_pool() -> None:
    """Ferme toutes les connexions du pool (arrêt de l'application)."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            try:
                _pool.closeall()
            except Exception:
                pass
            _pool = None


# ── Étape 1 : recherche vectorielle ──────────────────────────────────
def retrieve_documents(question: str, themes: list = [], top_k: int = None) -> list:
    """Recherche les passages pertinents dans Neon via pgvector.

    Args:
        question: texte de la requête (éventuellement enrichi).
        themes: libellés de thématiques ; vide → toutes les thématiques.
        top_k: nombre de candidats à ramener (défaut : paramètre Assistant).
    """
    if top_k is None:
        top_k = config.ASSISTANT_TOP_K

    result = vo.embed([question], model=config.EMBED_MODEL, input_type="query")
    embedding = result.embeddings[0]

    if not themes:
        # Aucune thématique → chercher dans toutes
        requete = """
            SELECT contenu, source, thematique,
                   1 - (embedding <=> %s::vector) AS score
            FROM documents
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
        parametres = (embedding, embedding, top_k)
    elif len(themes) == 1:
        theme_key = config.THEMATIQUES[themes[0]]
        requete = """
            SELECT contenu, source, thematique,
                   1 - (embedding <=> %s::vector) AS score
            FROM documents
            WHERE thematique = %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
        parametres = (embedding, theme_key, embedding, top_k)
    else:
        theme_keys = [
            config.THEMATIQUES[t] for t in themes if t in config.THEMATIQUES
        ]
        placeholders = ",".join(["%s"] * len(theme_keys))
        requete = f"""
            SELECT contenu, source, thematique,
                   1 - (embedding <=> %s::vector) AS score
            FROM documents
            WHERE thematique IN ({placeholders})
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
        parametres = [embedding] + theme_keys + [embedding, top_k]

    rows = _executer_lecture(requete, parametres)
    return [
        {"contenu": r[0], "source": r[1], "thematique": r[2], "score": r[3]}
        for r in rows
    ]


def _executer_lecture(requete: str, parametres) -> list:
    """Exécute un SELECT et renvoie ses lignes, en écartant les connexions mortes.

    Neon ferme les connexions restées inactives (mise en veille du calcul,
    délai d'inactivité). Le pool ne le voit qu'à l'usage : la première
    requête après une pause échouait alors avec « SSL connection has been
    closed unexpectedly », et l'utilisateur devait reposer sa question.

    Chaque échec de connexion retire la connexion du pool (voir
    :class:`_ConnexionEmpruntee`) et la requête est relancée. Le pool pouvant
    contenir jusqu'à ``DB_POOL_MAX`` connexions mortes, on tente
    ``DB_POOL_MAX + 1`` fois : la dernière tentative ouvre forcément une
    connexion neuve. Une vraie panne de la base échoue vite (connexion
    refusée) et remonte l'erreur.
    """
    tentatives = config.DB_POOL_MAX + 1
    for tentative in range(1, tentatives + 1):
        try:
            with _ConnexionEmpruntee() as conn:
                cur = conn.cursor()
                try:
                    cur.execute(requete, parametres)
                    return cur.fetchall()
                finally:
                    cur.close()
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
            if tentative == tentatives:
                raise
            print(f"[Neon] Connexion fermée par le serveur, nouvelle tentative "
                  f"({tentative}/{tentatives - 1}) : {str(e).strip()}")


# ── Étape 2 : reranking ──────────────────────────────────────────────
def rerank_documents(question: str, docs: list, top_n: int = None) -> list:
    """Reranking Voyage AI pour ne garder que les passages les plus pertinents."""
    if top_n is None:
        top_n = config.ASSISTANT_TOP_N
    if not docs:
        return []

    textes = [d["contenu"] for d in docs]
    result = vo.rerank(question, textes, model=config.RERANK_MODEL, top_k=top_n)

    rerankes = []
    for item in result.results:
        doc = docs[item.index]
        doc["rerank_score"] = item.relevance_score
        rerankes.append(doc)

    return rerankes


# ── Étape 2 bis : filtrage qualité ───────────────────────────────────
def filtrer_par_pertinence(docs: list, seuil: float = None) -> list:
    """Écarte les passages dont le score de reranking est sous le seuil.

    Évite d'envoyer au modèle des passages hors-sujet qu'il devrait ensuite
    ignorer lui-même. Le seuil est calibré dans ``config.RERANK_THRESHOLD``
    (voir la justification chiffrée à cet endroit).

    Un document sans ``rerank_score`` (reranking indisponible) est conservé :
    en cas de dégradation du service, mieux vaut un contexte non filtré que
    pas de contexte du tout.
    """
    if seuil is None:
        seuil = config.RERANK_THRESHOLD
    return [d for d in docs if d.get("rerank_score", 1.0) >= seuil]


def limiter_par_source(docs: list, maximum: int = None) -> list:
    """Plafonne le nombre de passages issus d'un MÊME document source.

    Les documents sont supposés déjà triés par pertinence décroissante
    (sortie du reranker) : on conserve donc toujours les MEILLEURS passages
    de chaque source, jamais un échantillon arbitraire. L'ordre de
    pertinence global est préservé.

    Sert simultanément de déduplication : deux chunks voisins d'un même PDF
    portent le même ``source`` et sont donc soumis au même plafond.
    """
    if maximum is None:
        maximum = config.MAX_CHUNKS_PER_SOURCE

    compte: dict = {}
    retenus = []
    for doc in docs:
        cle = _cle_source(doc)
        if compte.get(cle, 0) >= maximum:
            continue
        compte[cle] = compte.get(cle, 0) + 1
        retenus.append(doc)
    return retenus


def _cle_source(doc: dict) -> str:
    """Identifiant d'une source documentaire.

    Le schéma Neon ne stocke qu'une colonne ``source`` (nom du fichier PDF),
    unique par document : c'est donc la clé de regroupement naturelle. La
    thématique y est jointe car un même fichier peut être indexé sous deux
    thématiques.
    """
    return f"{doc.get('thematique', '')}/{doc.get('source', '')}"


# ── Présentation des sources ─────────────────────────────────────────
_RE_ANNEE = re.compile(r"(?:19|20)\d{2}")


def extraire_annee(source: str) -> str | None:
    """Extrait l'année d'un nom de document, si elle y figure.

    Le schéma Neon ne comporte aucune colonne de métadonnée : l'année est
    lue dans le nom du fichier (``code_general_impots_2023.pdf`` → 2023),
    ce qui couvre environ deux tiers des passages indexés SANS nécessiter
    de réindexation. Quand plusieurs années apparaissent, la plus récente
    est retenue (cas ``loi_finances_2024_2026.pdf``).

    C'est un repère utile : trois versions du Code général des impôts
    (2021, 2023, 2025) coexistent dans la base.
    """
    if not source:
        return None
    annees = _RE_ANNEE.findall(str(source))
    return max(annees) if annees else None


def nettoyer_nom_source(source: str) -> str:
    """Rend un nom de fichier lisible pour l'utilisateur final.

    Certains noms indexés contiennent des séquences mal encodées
    (``d�pliant REP.pdf``) héritées de l'extraction. On répare ce qui
    peut l'être, on retire l'extension et on normalise les séparateurs.
    """
    if not source:
        return "Document"

    nom = str(source)
    # Réparation d'un double encodage UTF-8 → latin-1 fréquent sur ce corpus.
    try:
        repare = nom.encode("latin-1").decode("utf-8")
        if "�" not in repare:
            nom = repare
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass

    nom = re.sub(r"\.(pdf|docx?|txt)$", "", nom, flags=re.IGNORECASE)
    nom = nom.replace("_", " ").replace("�", "")
    return re.sub(r"\s+", " ", nom).strip() or "Document"


def construire_sources(docs: list) -> list:
    """Liste dédupliquée des documents réellement transmis au modèle.

    Retourne des dictionnaires prêts à l'affichage, ordonnés par pertinence
    décroissante. Cette liste est établie côté Python à partir des passages
    effectivement envoyés : elle ne dépend pas de ce que le modèle choisit
    de citer, et ne peut donc être ni oubliée ni inventée.
    """
    sources: dict = {}
    for doc in docs:
        cle = _cle_source(doc)
        if cle in sources:
            sources[cle]["passages"] += 1
            continue
        sources[cle] = {
            "fichier": doc.get("source", ""),
            "libelle": nettoyer_nom_source(doc.get("source", "")),
            "annee": extraire_annee(doc.get("source", "")),
            "thematique": doc.get("thematique", ""),
            "score": doc.get("rerank_score"),
            "passages": 1,
        }
    return list(sources.values())


# ── Étape 3 : contexte documentaire ──────────────────────────────────
def build_context(docs: list) -> str:
    """Assemble les passages retenus en un bloc de contexte documentaire.

    L'année du document est ajoutée à l'en-tête quand elle est connue, afin
    que le modèle puisse arbitrer entre plusieurs versions d'un même texte
    (règle « privilégier la plus récente » des prompts système).
    """
    blocs = []
    for d in docs:
        annee = extraire_annee(d.get("source", ""))
        entete = f"[Source : {d['source']}"
        if annee:
            entete += f" | année : {annee}"
        entete += "]"
        blocs.append(f"{entete}\n{d['contenu']}")
    return "\n\n---\n\n".join(blocs)


# ── Résumé de l'historique ───────────────────────────────────────────
def resumer_reponse(reponse: str, question: str) -> str:
    """Résume une réponse de l'assistant pour l'historique."""
    if len(reponse) <= config.HISTORY_SUMMARY_THRESHOLD:
        return reponse

    try:
        import anthropic

        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

        result = client.messages.create(
            model=config.SUMMARY_MODEL,
            max_tokens=config.SUMMARY_MAX_TOKENS,
            messages=[
                {
                    "role": "user",
                    "content": f"""Résume en 2-3 phrases maximum les informations clés
de cette réponse sur la question : "{question}"

Réponse à résumer :
{reponse}

Garde uniquement les faits essentiels (chiffres, étapes, noms d'organismes).
Résumé :""",
                }
            ],
        )
        return result.content[0].text.strip()

    except Exception as e:
        # En cas d'erreur, tronquer proprement à la dernière phrase complète
        print(f"[Résumé] Erreur : {e}")
        tronque = reponse[:400]
        derniere_phrase = tronque.rfind(".")
        if derniere_phrase > 200:
            return tronque[: derniere_phrase + 1] + " [...]"
        return tronque + " [...]"


def build_history_block(historique: list) -> str:
    """Construit le bloc « historique récent » des derniers échanges.

    Deux formats d'entrée sont acceptés :

    * **Échanges pré-résumés** — ``{"question": ..., "resume": ...}``. C'est
      le format utilisé par l'application : le résumé est produit UNE SEULE
      FOIS, juste après la réponse concernée, puis réutilisé à chaque tour
      suivant. Aucun appel au modèle n'est déclenché ici.
    * **Messages bruts** — ``{"role": ..., "content": ...}``. Format
      historique, conservé pour compatibilité ; les réponses longues y sont
      résumées à la volée (un appel par réponse).
    """
    if not historique:
        return ""

    echanges = []
    recents = historique[-config.HISTORY_MAX_EXCHANGES :]

    if all(isinstance(e, dict) and "resume" in e for e in recents):
        for echange in recents:
            echanges.append(f"Utilisateur : {echange.get('question', '')}")
            echanges.append(f"Assistant (résumé) : {echange.get('resume', '')}")
    else:
        # Format brut : 2 messages par échange.
        messages = historique[-(config.HISTORY_MAX_EXCHANGES * 2) :]
        i = 0
        while i < len(messages):
            msg = messages[i]
            if not isinstance(msg, dict):
                i += 1
                continue

            if msg.get("role") == "user":
                question_precedente = msg.get("content", "")
                echanges.append(f"Utilisateur : {question_precedente}")

                if i + 1 < len(messages) and isinstance(messages[i + 1], dict):
                    reponse_msg = messages[i + 1]
                    if reponse_msg.get("role") == "assistant":
                        resume = resumer_reponse(
                            reponse_msg.get("content", ""), question_precedente
                        )
                        echanges.append(f"Assistant (résumé) : {resume}")
                        i += 2
                        continue
            i += 1

    if not echanges:
        return ""

    return (
        f"\n\n=== HISTORIQUE RÉCENT ({config.HISTORY_MAX_EXCHANGES} derniers "
        "échanges) ===\n"
        + "\n\n".join(echanges)
        + "\n================================================\n"
    )


def _question_de_recherche(question: str, historique: list) -> str:
    """Enrichit la question avec la précédente (résolution d'anaphores).

    Approche volontairement lexicale : concaténer la question précédente
    suffit à réancrer le vecteur de recherche (« Et combien faut-il de
    capital ? » → « Comment créer une SARL … Et combien faut-il de
    capital ? »), pour un coût et une latence nuls. Un appel LLM de
    réécriture ajouterait ~1 s et un appel par question sans gain
    démontré à ce stade.

    L'enrichissement n'est appliqué qu'aux questions COURTES : une question
    longue est déjà autoportante et la diluer dégraderait la recherche.
    """
    if not historique:
        return question
    if len(question.split()) > 12:
        return question

    questions_precedentes = []
    for entree in historique[-2:]:
        if not isinstance(entree, dict):
            continue
        if "question" in entree:
            questions_precedentes.append(entree["question"])
        elif entree.get("role") == "user":
            questions_precedentes.append(entree.get("content", ""))

    if questions_precedentes and questions_precedentes[-1]:
        return questions_precedentes[-1] + " " + question
    return question


# ── Point d'entrée unique ────────────────────────────────────────────
@dataclass
class ResultatRag:
    """Sortie complète du pipeline pour un tour de conversation."""

    prompt: str
    documents: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    aucun_resultat: bool = False
    mode: str = config.DEFAULT_MODE


def preparer_requete(
    question: str,
    themes: list = [],
    historique: list = [],
    mode: str = config.DEFAULT_MODE,
    mode_precedent: str = None,
    conversation_commencee: bool = None,
) -> ResultatRag:
    """Exécute le pipeline et retourne prompt + documents réellement utilisés.

    Args:
        question: question posée par l'utilisateur.
        themes: thématiques sélectionnées dans la sidebar.
        historique: échanges précédents (pré-résumés de préférence).
        mode: "assistant" ou "coach".
        mode_precedent: mode utilisé lors de l'échange précédent. Si un
            changement de mode est détecté, une instruction de transition est
            ajoutée pour éviter que le style du mode précédent ne persiste.
        conversation_commencee: indique qu'un historique existe déjà côté
            modèle. Par défaut, déduit de ``historique``.
    """
    if conversation_commencee is None:
        conversation_commencee = bool(historique)
    mode = config.normaliser_mode(mode)
    params = config.RETRIEVAL_PARAMS[mode]

    question_recherche = _question_de_recherche(question, historique)

    docs_candidats = retrieve_documents(
        question_recherche, themes, top_k=params["top_k"]
    )
    docs_rerankes = rerank_documents(
        question_recherche, docs_candidats, top_n=params["top_n"]
    )

    scores = [round(d.get("rerank_score", 0.0), 4) for d in docs_rerankes]
    docs_pertinents = filtrer_par_pertinence(docs_rerankes)
    docs_finaux = limiter_par_source(docs_pertinents)

    print(
        f"[MODE] {config.MODE_LABELS[mode]} — "
        f"{len(docs_candidats)} récupérés, "
        f"{len(docs_rerankes)} rerankés, "
        f"{len(docs_pertinents)} au-dessus du seuil {config.RERANK_THRESHOLD}, "
        f"{len(docs_finaux)} retenus "
        f"(max {config.MAX_CHUNKS_PER_SOURCE}/source)"
    )
    print(f"[RAG] scores={scores}")

    if not docs_finaux:
        # Aucune preuve documentaire suffisante : on ne sollicite pas le
        # modèle, ce qui supprime tout risque de réponse juridique inventée
        # et économise un appel.
        return ResultatRag(
            prompt="",
            documents=[],
            sources=[],
            aucun_resultat=True,
            mode=mode,
        )

    context = build_context(docs_finaux)
    historique_str = build_history_block(historique)

    # Instruction de transition : uniquement lors d'un changement de mode
    # au sein d'une conversation déjà commencée.
    transition = ""
    if conversation_commencee and mode_precedent is not None and mode_precedent != mode:
        transition = (
            COACH_TRANSITION_INSTRUCTION
            if mode == config.MODE_COACH
            else ASSISTANT_TRANSITION_INSTRUCTION
        ) + "\n"

    prompt = (
        f"{transition}"
        f"Contexte documentaire :\n{context}"
        f"{historique_str}"
        f"\nQuestion actuelle : {question}"
    )

    return ResultatRag(
        prompt=prompt,
        documents=docs_finaux,
        sources=construire_sources(docs_finaux),
        aucun_resultat=False,
        mode=mode,
    )


def build_prompt_for_mode(
    question: str,
    themes: list = [],
    historique: list = [],
    mode: str = config.DEFAULT_MODE,
    mode_precedent: str = None,
    conversation_commencee: bool = None,
) -> str:
    """Construit le message utilisateur complet envoyé au modèle.

    Enveloppe de :func:`preparer_requete` retournant le prompt seul.
    """
    return preparer_requete(
        question,
        themes,
        historique,
        mode=mode,
        mode_precedent=mode_precedent,
        conversation_commencee=conversation_commencee,
    ).prompt


# ── Compatibilité avec l'ancienne API de app.py ──────────────────────
def rechercher_neon(question: str, themes: list = [], top_k: int = config.ASSISTANT_TOP_K) -> list:
    """Alias historique de :func:`retrieve_documents`."""
    return retrieve_documents(question, themes, top_k=top_k)


def reranker(question: str, docs: list, top_n: int = config.ASSISTANT_TOP_N) -> list:
    """Alias historique de :func:`rerank_documents`."""
    return rerank_documents(question, docs, top_n=top_n)


def build_prompt(question: str, themes: list = [], historique: list = []) -> str:
    """Alias historique : prompt du mode Assistant (comportement inchangé)."""
    return build_prompt_for_mode(
        question, themes, historique, mode=config.MODE_ASSISTANT
    )


def retrieve_for_assistant(question: str, themes: list = []) -> list:
    """Retrieval + reranking avec les paramètres du mode Assistant."""
    docs = retrieve_documents(question, themes, top_k=config.ASSISTANT_TOP_K)
    return rerank_documents(question, docs, top_n=config.ASSISTANT_TOP_N)


def retrieve_for_coach(question: str, themes: list = []) -> list:
    """Retrieval + reranking avec les paramètres élargis du mode Coach."""
    docs = retrieve_documents(question, themes, top_k=config.COACH_TOP_K)
    return rerank_documents(question, docs, top_n=config.COACH_TOP_N)
