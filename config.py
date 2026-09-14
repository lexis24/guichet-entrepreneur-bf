"""Configuration centralisée du Guichet de l'Entrepreneur.

Ce module regroupe :
- les clés d'API et l'URL de la base ;
- les thématiques documentaires ;
- les paramètres du modèle de langage (identiques pour tous les modes) ;
- les paramètres de retrieval propres à chaque mode conversationnel.

Objectif : éviter que les modes « assistant » et « coach » divergent
techniquement. Seul le prompt système doit les différencier.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# ── Clés et connexions ───────────────────────────────────────────────
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY")
DATABASE_URL = os.environ.get("DATABASE_URL")

# Variables INDISPENSABLES : sans elles l'application ne peut pas répondre.
# L'erreur reste levée à l'import, mais avec un message actionnable.
_MANQUANTES = [
    nom
    for nom, valeur in (
        ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
        ("VOYAGE_API_KEY", VOYAGE_API_KEY),
        ("DATABASE_URL", DATABASE_URL),
    )
    if not valeur
]
if _MANQUANTES:
    raise ValueError(
        "Configuration incomplète — variable(s) manquante(s) dans le fichier "
        ".env : " + ", ".join(_MANQUANTES) + ". "
        "Créez un fichier .env à la racine du projet (voir README, section "
        "« Configuration ») puis relancez l'application."
    )

# Variables OPTIONNELLES : leur absence dégrade une fonctionnalité annexe
# (dictée vocale, journalisation, notifications) mais ne doit jamais empêcher
# l'application de démarrer.
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID")
GOOGLE_CREDENTIALS_JSON = os.environ.get("GOOGLE_CREDENTIALS_JSON")

#: Fonctionnalités désactivées proprement si leur configuration est absente.
VOICE_ENABLED = bool(GROQ_API_KEY)
SHEETS_ENABLED = bool(GOOGLE_SHEET_ID and GOOGLE_CREDENTIALS_JSON)

# ── Modèles ──────────────────────────────────────────────────────────
# Modèle conversationnel principal.
CHAT_MODEL = "claude-opus-5"
CHAT_MAX_TOKENS = 4096
CHAT_REASONING = "low"

# Modèle rapide et économique utilisé uniquement pour résumer l'historique.
SUMMARY_MODEL = "claude-haiku-4-5-20251001"
SUMMARY_MAX_TOKENS = 200

# ── Modes conversationnels ───────────────────────────────────────────
MODE_ASSISTANT = "assistant"
MODE_COACH = "coach"
DEFAULT_MODE = MODE_ASSISTANT

# Le mode Coach est EN CHANTIER : son code reste intégralement dans le dépôt,
# mais il n'est proposé à l'utilisateur que si la variable d'environnement
# COACH_ENABLED est explicitement activée.
#
# Pourquoi un drapeau plutôt qu'une suppression : le travail sur le mode Coach
# se poursuit en local (COACH_ENABLED=1 dans le fichier .env, non versionné),
# tandis que le déploiement, qui ne définit pas la variable, n'expose que le
# mode Assistant. Aucune branche à maintenir, aucun code à réintroduire le
# jour de la mise en service.
COACH_ENABLED = os.environ.get("COACH_ENABLED", "").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

#: Modes réellement proposés. ``normaliser_mode`` rejette tout ce qui n'y
#: figure pas : quand le Coach est désactivé, une valeur "coach" reçue du
#: navigateur (onglet resté ouvert, requête forgée) retombe sur l'Assistant.
MODES = (MODE_ASSISTANT, MODE_COACH) if COACH_ENABLED else (MODE_ASSISTANT,)

MODE_LABELS = {
    MODE_ASSISTANT: "Assistant",
    MODE_COACH: "Coach",
}
# Icônes du sélecteur de mode. Choisies pour opposer ce que les deux modes
# font réellement : question-réponse contre plan d'action. Un 🤖 ne
# distinguait rien, les deux modes étant servis par le même modèle.
MODE_ICONS = {
    MODE_ASSISTANT: "💬",
    MODE_COACH: "📋",
}


def normaliser_mode(mode) -> str:
    """Retourne toujours un mode valide ('assistant' ou 'coach')."""
    if isinstance(mode, str) and mode.strip().lower() in MODES:
        return mode.strip().lower()
    return DEFAULT_MODE


# ── Retrieval ────────────────────────────────────────────────────────
# Embeddings + reranking Voyage AI.
EMBED_MODEL = "voyage-3"
RERANK_MODEL = "rerank-2"

# Paramètres du mode Assistant : contexte limité.
ASSISTANT_TOP_K = 30
ASSISTANT_TOP_N = 5

# Paramètres du mode Coach : contexte élargi.
# Justification : une feuille de route couvre plusieurs aspects d'une même
# démarche (conditions, documents, coûts, délais, organismes). Un contexte
# limité à 5 passages produit des parcours incomplets.
# Coût : le nombre d'appels API reste identique (1 embedding + 1 rerank) ;
# seule la taille du contexte envoyé au modèle augmente.
COACH_TOP_K = 40
COACH_TOP_N = 8

RETRIEVAL_PARAMS = {
    MODE_ASSISTANT: {"top_k": ASSISTANT_TOP_K, "top_n": ASSISTANT_TOP_N},
    MODE_COACH: {"top_k": COACH_TOP_K, "top_n": COACH_TOP_N},
}

# ── Qualité du contexte documentaire ─────────────────────────────────
# Seuil de pertinence du reranker.
#
# Valeur CALIBRÉE sur des mesures réelles (rerank-2, échelle [0, 1]),
# et non choisie arbitrairement :
#
#   « capital minimum d'une SARL »      → scores 0.848 … 0.676
#   « comment obtenir un numéro IFU »   → scores 0.746 … 0.699
#   « recette du tiramisu » (hors-sujet)→ scores 0.477 … 0.239
#   « coupe du monde 2018 » (hors-sujet)→ scores 0.383 … 0.320
#   « TVA » filtrée sur Marchés publics → scores 0.377 … 0.273
#
# Les questions légitimes ne descendent pas sous 0.67 ; le hors-sujet
# plafonne à 0.48. 0.50 séparait donc les deux populations.
#
# Valeur RAMENÉE À 0.30, volontairement PERMISSIVE : sur le corpus réel,
# 0.50 écartait des passages utiles à des questions légitimes mais formulées
# de biais (vocabulaire éloigné du document, question large couverte par
# plusieurs textes), produisant un repli « informations insuffisantes »
# alors que la base contenait la réponse. Privilégier le rappel coûte moins
# cher qu'une non-réponse.
#
# Contrepartie assumée : du hors-sujet (≤ 0.48) franchit désormais le seuil.
# Le tri final revient au modèle, dont le prompt système impose de répondre
# uniquement à partir du contexte fourni et de servir MESSAGE_AUCUN_RESULTAT
# sinon. Le seuil ne filtre donc plus que le bruit franc.
#
# Les scores réels sont journalisés à chaque requête ([RAG] scores=…),
# ce qui permet de réajuster ce seuil sur des données de production.
RERANK_THRESHOLD = 0.30

# Nombre maximal de passages conservés pour un MÊME document source.
# Mesuré : sur « capital minimum d'une SARL », un seul acte uniforme OHADA
# occupait 5 des 10 meilleurs passages, et un annuaire statistique 6 sur 10
# pour une question hors-sujet. Plafonner évite qu'un document monopolise
# le contexte et améliore la diversité des sources citées.
MAX_CHUNKS_PER_SOURCE = 3

# ── Restitution de la réponse ────────────────────────────────────────
# Pause entre deux mots lors de l'affichage, en secondes.
# Purement cosmétique : produit l'effet de frappe progressive.
# Mettre 0 pour restituer les fragments du modèle sans temporisation.
STREAM_WORD_DELAY = 0.02

# ── Historique conversationnel ───────────────────────────────────────
# Nombre d'échanges (question + réponse) transmis au pipeline RAG.
# Volontairement bas : au-delà, le contexte se dilue et le coût augmente
# sans gain de pertinence sur des questions de suivi.
HISTORY_MAX_EXCHANGES = 3

# Longueur au-delà de laquelle une réponse est résumée avant d'entrer
# dans l'historique. En dessous, la réponse est reprise telle quelle.
HISTORY_SUMMARY_THRESHOLD = 300

# ── Sécurité / anti-abus ─────────────────────────────────────────────
# Longueur maximale d'une question. 2000 caractères ≈ 300 mots : très
# au-delà d'une question d'entrepreneur, y compris détaillée, tout en
# bloquant les injections de contexte massives.
MAX_QUESTION_LENGTH = 2000

# Limite de débit par session Shiny (fenêtre glissante).
# Protège les crédits Anthropic/Voyage d'une application publique sans
# gêner un usage normal : 30 questions/heure = une toutes les 2 minutes
# en continu.
RATE_LIMIT_MAX_QUESTIONS = 30
RATE_LIMIT_WINDOW_SECONDS = 3600

# ── Pool de connexions PostgreSQL (Neon) ─────────────────────────────
# Le RAG s'exécute dans des threads (asyncio.to_thread) : le pool doit
# être thread-safe. Dimensionné pour l'usage réel de l'application —
# une requête courte par question posée.
DB_POOL_MIN = 1
DB_POOL_MAX = 8

# ── Message de repli ─────────────────────────────────────────────────
# Réponse servie lorsque AUCUN passage ne franchit RERANK_THRESHOLD.
# Reprend mot pour mot la formulation imposée aux prompts système, afin
# que l'utilisateur reçoive toujours le même message dans ce cas.
MESSAGE_AUCUN_RESULTAT = (
    "Je ne dispose pas d'informations suffisantes dans ma base documentaire "
    "sur ce point."
)

# ── Thématiques documentaires ────────────────────────────────────────
THEMATIQUES = {
    "Fiscalité et finances publiques":          "fiscalite_finances_publiques",
    "Comptabilité et droit des sociétés":       "droit_ohada_societes",
    "Création d'entreprise et accompagnement":  "entrepreneuriat_creation",
    "Sources de financement et investissement": "finance_banque_investissement",
    "Marchés publics":                          "marche_publics",
    "Import/Export et douane":                  "commerce_douane_normalisation",
    "Droit social et travail":                  "droit_social_travail",
    "Statistiques, études et rapports":         "statistiques_etudes_rapports",
    "Services essentiels et réseaux (eau, électricité, Internet et hydrocarbures)":
        "services_essentiels_reseaux",
}
