"""Tests du rendu interactif (graphiques_interactifs.py) et du registre
avec spécifications (outils_graphiques.py).

Aucun accès réseau : plotly.js n'est jamais inclus ni téléchargé.
"""

from __future__ import annotations

import pytest

from graphiques_interactifs import (
    construire_figure,
    figure_depuis_identifiant,
    figure_vers_html,
    tableau_vers_dataframe,
)
from outils_graphiques import (
    extraire_identifiants,
    graphique_barres,
    graphique_camembert,
    graphique_courbe,
    obtenir_specification,
    remplacer_marqueurs,
    tableau_formate,
)


def _id(resultat: dict) -> str:
    """Identifiant à 12 caractères contenu dans le marqueur « [[TYPE:id]] »."""
    return resultat["marqueur"][-14:-2]


def _courbe(nb_series: int = 1, nb_points: int = 10) -> dict:
    return graphique_courbe(
        "Test", [f"M{i}" for i in range(1, nb_points + 1)],
        [f"Série {s}" for s in range(nb_series)],
        [[1_000 * (s + 1) + i for i in range(nb_points)] for s in range(nb_series)])


# 1. Lien « interactif » ajouté sous le graphique
def test_lien_interactif():
    r = graphique_barres("Test", ["A", "B"], ["Montant"], [[100, 200]])
    texte = remplacer_marqueurs(r["marqueur"])
    assert f"(#interactif-{_id(r)})" in texte
    assert "Ouvrir en interactif" in texte


# 2. Spécification stockée
def test_specification_barres():
    etiquettes, noms, valeurs = ["A", "B"], ["IS", "MFP"], [[100, 200], [300, 400]]
    spec = obtenir_specification(_id(graphique_barres("Test", etiquettes, noms, valeurs)))
    assert spec["type"] == "barres"
    assert spec["etiquettes"] == etiquettes
    assert spec["series_noms"] == noms
    assert spec["series_valeurs"] == valeurs


# 3. Copie profonde : l'entrée modifiée après l'appel n'altère pas le registre
def test_specification_copie_profonde():
    etiquettes, valeurs = ["A", "B"], [[100, 200]]
    identifiant = _id(graphique_barres("Test", etiquettes, ["Montant"], valeurs))
    valeurs[0][0] = 999_999
    etiquettes.append("C")
    spec = obtenir_specification(identifiant)
    assert spec["series_valeurs"] == [[100, 200]]
    assert spec["etiquettes"] == ["A", "B"]


# 4. Identifiants dans l'ordre d'apparition, sans doublon
def test_extraire_identifiants():
    id1, id2 = "0123456789ab", "ba9876543210"
    texte = f"a [[GRAPHIQUE:{id1}]] b [[TABLEAU:{id2}]] [[GRAPHIQUE:{id1}]]"
    assert extraire_identifiants(texte) == [id1, id2]


# 5. Nombre de traces par type
def test_construire_figure_traces():
    fig = construire_figure(obtenir_specification(_id(_courbe(nb_series=2))))
    assert len(fig.data) == 2

    barres = graphique_barres("Test", ["A", "B"], ["S1", "S2", "S3"],
                              [[1, 2], [3, 4], [5, 6]])
    assert len(construire_figure(obtenir_specification(_id(barres))).data) == 3

    camembert = graphique_camembert("Test", [f"Part {i}" for i in range(1, 9)],
                                    [800, 700, 600, 500, 400, 300, 200, 100])
    fig = construire_figure(obtenir_specification(_id(camembert)))
    assert len(fig.data) == 1
    assert len(fig.data[0].labels) == 8
    assert "Autres" not in fig.data[0].labels


# 6. Séparateurs français et curseur de période
def test_separateurs_et_curseur():
    fig30 = construire_figure(obtenir_specification(_id(_courbe(nb_points=30))))
    assert fig30.layout.separators == ", "
    assert fig30.layout.xaxis.rangeslider.visible is True

    fig10 = construire_figure(obtenir_specification(_id(_courbe(nb_points=10))))
    assert fig10.layout.xaxis.rangeslider.visible is False


# 7. Fragment HTML sans plotly.js embarqué
def test_figure_vers_html():
    fig = construire_figure(obtenir_specification(_id(_courbe())))
    fragment = figure_vers_html(fig, "graph-test")
    assert 'id="graph-test"' in fragment
    assert "<script src" not in fragment


# 8. Cas limites
def test_cas_limites():
    with pytest.raises(ValueError):
        construire_figure({"type": "inconnu"})
    assert figure_depuis_identifiant("000000000000") is None
    tableau = tableau_formate("Test", ["A", "B"], [[1, 2]])
    assert figure_depuis_identifiant(_id(tableau)) is None


# 9. Tableau vers DataFrame
def test_tableau_vers_dataframe():
    pytest.importorskip("pandas")
    r = tableau_formate("Test", ["Période", "Intérêts", "Libellé"],
                        [[1, 12_000, "a"], [2, 11_000, "b"]],
                        colonnes_montants=[1])
    df = tableau_vers_dataframe(obtenir_specification(_id(r)))
    assert list(df.columns) == ["Période", "Intérêts (FCFA)", "Libellé"]
    assert df.shape == (2, 3)
