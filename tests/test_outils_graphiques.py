"""Tests des outils graphiques (outils_graphiques.py).

Aucun accès réseau : les figures sont rendues en mémoire (backend Agg).
"""

from __future__ import annotations

import base64
import re

import pytest

from outils_graphiques import (
    FiltreMarqueursStream,
    formater_nombre,
    formater_valeur,
    graphique_barres,
    graphique_camembert,
    remplacer_marqueurs,
    tableau_formate,
)


def _barres_simples(**kw) -> dict:
    """graphique_barres avec 2 catégories et 1 série."""
    return graphique_barres("Test", ["A", "B"], ["Montant"], [[100_000, 250_000]], **kw)


# 1. Formatage à la française
def test_formatage_francais():
    assert formater_nombre(1250000) == "1 250 000"
    assert formater_nombre(12.5, 1) == "12,5"
    assert formater_valeur(18, "%") == "18,0 %"


# 2. Forme du marqueur
def test_marqueur_barres():
    r = _barres_simples()
    assert re.match(r"^\[\[GRAPHIQUE:[0-9a-f]{12}\]\]$", r["marqueur"])


# 3. Remplacement par un PNG de 800 px de large
def test_remplacement_png_800px():
    texte = remplacer_marqueurs(_barres_simples()["marqueur"])
    assert "data:image/png;base64," in texte
    b64 = re.search(r"data:image/png;base64,([A-Za-z0-9+/=]+)", texte).group(1)
    png = base64.b64decode(b64)
    assert png.startswith(b"\x89PNG")
    assert int.from_bytes(png[16:20], "big") == 800


# 4. Camembert : regroupement des petites parts dans « Autres »
def test_camembert_regroupement():
    r = graphique_camembert(
        "Test", [f"Part {i}" for i in range(1, 9)],
        [800, 700, 600, 500, 400, 300, 200, 100])
    assert len(r["resume"]["regroupees_dans_autres"]) == 3


# 5. Tableau long : lignes intermédiaires masquées
def test_tableau_lignes_masquees():
    r = tableau_formate("Test", ["N°", "Montant"],
                        [[i, i * 1_000] for i in range(1, 71)],
                        colonnes_montants=[1])
    assert "34 lignes intermédiaires masquées" in remplacer_marqueurs(r["marqueur"])


# 6. Streaming : marqueur coupé en 3 morceaux
def test_filtre_stream_marqueur_coupe():
    m = _barres_simples()["marqueur"]
    filtre = FiltreMarqueursStream()
    sorties = [filtre.traiter(morceau) for morceau in ("Voici " + m[:5], m[5:15], m[15:])]
    sorties.append(filtre.vider())
    concat = "".join(sorties)
    assert "data:image/png" in concat
    assert "[[GRAPHIQUE" not in concat


# 7. Marqueur inconnu : message visible
def test_marqueur_inconnu():
    assert "expiré ou introuvable" in remplacer_marqueurs("[[GRAPHIQUE:000000000000]]")


# 8. Entrées invalides
@pytest.mark.parametrize("appel", [
    pytest.param(lambda: graphique_barres("T", ["A", "B"], ["S"], [[1, 2, 3]]),
                 id="series_longueur_incoherente"),
    pytest.param(lambda: graphique_camembert("T", ["A", "B"], [10, -5]),
                 id="camembert_valeur_negative"),
    pytest.param(lambda: tableau_formate("T", ["A", "B"], [[1, 2], [3]]),
                 id="tableau_ligne_mauvaise_longueur"),
    pytest.param(lambda: graphique_barres("T", ["A"], ["S"], [[1]], unite="euros"),
                 id="unite_inconnue"),
])
def test_entrees_invalides(appel):
    with pytest.raises(ValueError):
        appel()
