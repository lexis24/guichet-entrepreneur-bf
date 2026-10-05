"""
outils_registre.py — Enregistrement des outils auprès de chatlas et traçage
===========================================================================

Rôles :
    1. Envelopper chaque outil pour :
       - noter son nom dans le journal de la session (logging Google Sheets) ;
       - transformer une erreur (barème manquant, donnée invalide) en réponse
         JSON explicite pour Claude, au lieu d'une exception dont le
         traitement dépend de la version de chatlas ;
       - renvoyer un JSON propre (accents conservés).
    2. Enregistrer les outils auprès du client chatlas d'une session.

Point technique : les modules d'outils utilisent `from __future__ import
annotations`, donc leurs annotations sont des chaînes. Elles sont résolues
ICI, dans le module d'origine, pour que chatlas / pydantic puissent générer
le schéma JSON de l'outil sans NameError.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import threading
import typing

from baremes import BaremeManquantError
from outils_calcul import OUTILS_CALCUL
from outils_graphiques import OUTILS_GRAPHIQUES

logger = logging.getLogger("guichet.outils")

TOUS_LES_OUTILS = OUTILS_CALCUL + OUTILS_GRAPHIQUES

CONSIGNE_ERREUR = (
    "Explique cette erreur simplement à l'utilisateur. Ne donne AUCUN montant "
    "estimé à la place. Si une donnée manque, demande-la."
)


class JournalOutils:
    """Appels d'outils du tour en cours, propre à une session Shiny.

    Les outils peuvent être exécutés hors du fil principal : l'accès est
    protégé par un verrou.
    """

    def __init__(self) -> None:
        self._appels: list[str] = []
        self._verrou = threading.Lock()

    def reinitialiser(self) -> None:
        with self._verrou:
            self._appels.clear()

    def noter(self, nom: str, en_erreur: bool = False) -> None:
        with self._verrou:
            self._appels.append(f"{nom} (erreur)" if en_erreur else nom)

    def resume(self) -> str:
        """Texte pour la colonne « Outils » du Google Sheet."""
        with self._verrou:
            return ", ".join(self._appels)


def _envelopper(fonction: typing.Callable, journal: JournalOutils) -> typing.Callable:
    """Enveloppe un outil en conservant nom, docstring et signature."""

    @functools.wraps(fonction)
    def enveloppe(*args, **kwargs) -> str:
        try:
            resultat = fonction(*args, **kwargs)
            journal.noter(fonction.__name__)
        except (BaremeManquantError, ValueError) as erreur:
            journal.noter(fonction.__name__, en_erreur=True)
            resultat = {"outil": fonction.__name__, "erreur": str(erreur),
                        "consigne": CONSIGNE_ERREUR}
        except Exception:  # erreur imprévue : tracée, jamais exposée brute
            logger.exception("Erreur interne dans l'outil %s", fonction.__name__)
            journal.noter(fonction.__name__, en_erreur=True)
            resultat = {"outil": fonction.__name__,
                        "erreur": "Erreur interne de l'outil de calcul.",
                        "consigne": CONSIGNE_ERREUR}
        return json.dumps(resultat, ensure_ascii=False)

    # Annotations résolues dans le module d'origine (voir docstring du module)
    annotations = typing.get_type_hints(fonction)
    annotations["return"] = str
    enveloppe.__annotations__ = annotations
    # functools.wraps pose __wrapped__ : inspect.signature() (utilisé par
    # chatlas) le suivrait jusqu'aux annotations en CHAÎNES de la fonction
    # d'origine, que pydantic ne sait pas résoudre (« Literal » inconnu).
    # Une __signature__ explicite, aux annotations résolues, prime sur
    # __wrapped__.
    signature = inspect.signature(fonction)
    enveloppe.__signature__ = signature.replace(
        parameters=[p.replace(annotation=annotations.get(p.name, p.annotation))
                    for p in signature.parameters.values()],
        return_annotation=str,
    )
    return enveloppe


def enregistrer_outils(chat_model, journal: JournalOutils) -> None:
    """Enregistre tous les outils de calcul et de graphiques sur `chat_model`."""
    for fonction in TOUS_LES_OUTILS:
        chat_model.register_tool(_envelopper(fonction, journal))
