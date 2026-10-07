"""Tests de l'enveloppe des outils (outils_registre.py) et du nettoyage
anti-injection du rendu interactif (graphiques_interactifs.py)."""

from __future__ import annotations

import json
import typing

import pytest

from graphiques_interactifs import _nettoyer
from outils_calcul import calculer_tva
from outils_registre import TOUS_LES_OUTILS, JournalOutils, _envelopper


def test_enveloppe_succes():
    journal = JournalOutils()
    sortie = json.loads(_envelopper(calculer_tva, journal)(montant=100000))
    assert sortie["resultat"]["tva"] == 18000
    assert journal.resume() == "calculer_tva"


def test_enveloppe_erreur_sans_exception():
    journal = JournalOutils()
    sortie = json.loads(_envelopper(calculer_tva, journal)(montant=-5))
    assert "erreur" in sortie
    assert journal.resume() == "calculer_tva (erreur)"


@pytest.mark.parametrize("fonction", TOUS_LES_OUTILS, ids=lambda f: f.__name__)
def test_annotations_resolues(fonction):
    typing.get_type_hints(_envelopper(fonction, JournalOutils()))


def test_nettoyer_anti_injection():
    texte = _nettoyer("</script>Test")
    assert "<" not in texte
    assert ">" not in texte
