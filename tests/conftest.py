"""Configuration commune des tests.

Principe : **aucun test ne doit nécessiter de vraie clé d'API ni d'accès
réseau**. Des valeurs factices sont injectées dans l'environnement AVANT
l'import de ``config`` (qui refuse de s'importer sans les variables
indispensables), et les clients externes — Anthropic, Voyage AI, Neon,
Google Sheets, Groq — sont remplacés par des doubles.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

# ── Environnement factice, posé avant tout import du projet ──────────
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-test-nonfonctionnelle")
os.environ.setdefault("VOYAGE_API_KEY", "pa-test-nonfonctionnelle")
os.environ.setdefault(
    "DATABASE_URL", "postgresql://test:test@localhost:5432/test?sslmode=disable"
)
os.environ.setdefault("GROQ_API_KEY", "gsk-test-nonfonctionnelle")
# Le mode Coach reste EN CHANTIER et désactivé en déploiement, mais son code
# demeure maintenu : la suite de tests l'exécute donc toujours. Les deux tests
# de TestCoachDesactivable couvrent l'état inverse en neutralisant config.MODES.
os.environ.setdefault("COACH_ENABLED", "1")
# Journalisation Google Sheets volontairement NON configurée : les tests
# vérifient que l'application fonctionne sans elle.
os.environ.pop("GOOGLE_SHEET_ID", None)
os.environ.pop("GOOGLE_CREDENTIALS_JSON", None)


@pytest.fixture
def documents():
    """Jeu de passages représentatif, déjà trié par pertinence décroissante.

    Reproduit une situation réellement observée sur le corpus : un même
    document (ici le Code général des impôts 2025) monopolise le haut du
    classement, et un passage nettement hors-sujet traîne en fin de liste.
    """
    return [
        {"source": "code_general_impots_2025.pdf", "thematique": "fiscalite_finances_publiques",
         "contenu": "TVA au taux de 18 %.", "score": 0.71, "rerank_score": 0.91},
        {"source": "code_general_impots_2025.pdf", "thematique": "fiscalite_finances_publiques",
         "contenu": "Exigibilité de la TVA.", "score": 0.70, "rerank_score": 0.88},
        {"source": "code_general_impots_2025.pdf", "thematique": "fiscalite_finances_publiques",
         "contenu": "Déclaration mensuelle.", "score": 0.69, "rerank_score": 0.84},
        {"source": "code_general_impots_2025.pdf", "thematique": "fiscalite_finances_publiques",
         "contenu": "Quatrième passage du même document.", "score": 0.68, "rerank_score": 0.80},
        {"source": "code_general_impots_2021.pdf", "thematique": "fiscalite_finances_publiques",
         "contenu": "Ancienne rédaction de l'article.", "score": 0.66, "rerank_score": 0.76},
        {"source": "arrete_110_ifu_dgi_2023.pdf", "thematique": "fiscalite_finances_publiques",
         "contenu": "Attribution du numéro IFU.", "score": 0.60, "rerank_score": 0.68},
        {"source": "annuaire_statistique_national_insd_2023.pdf", "thematique": "statistiques_etudes_rapports",
         "contenu": "Passage sans rapport avec la question.", "score": 0.41, "rerank_score": 0.24},
    ]


@pytest.fixture
def questions_reference():
    """Questions représentatives des usages réels du Guichet."""
    return [
        "Quel est le capital minimum d'une SARL au Burkina Faso ?",
        "Quelles sont les règles de gouvernance d'une SA ?",
        "Comment obtenir un numéro IFU ?",
        "Quelles sont les formalités au CEFORE ?",
        "Quel est le taux de TVA applicable au Burkina Faso ?",
        "Comment soumissionner à un marché public au Burkina Faso ?",
        "Et combien faut-il de capital ?",  # question de suivi (anaphore)
    ]
