"""Non-régression des défauts constatés lors des essais en conditions réelles.

1. Échéancier et amortissement produisent eux-mêmes tableau et graphique, à
   partir des chiffres calculés (le modèle écrivait « <<<TABLEAU_1>>> » au
   lieu d'appeler un outil de visualisation).
2. Un emplacement inventé (« <<<…>>> ») n'est jamais affiché brut.
3. Le détail du MFP expose le montant avant réduction CGA.
"""

from __future__ import annotations

from outils_calcul import (
    calculer_amortissement,
    calculer_echeancier_credit,
    calculer_impot_societe,
)
from outils_graphiques import (
    MAX_POINTS,
    MESSAGE_ELEMENT_NON_GENERE,
    FiltreMarqueursStream,
    obtenir_specification,
    remplacer_marqueurs,
)


def _id(marqueur: str) -> str:
    return marqueur[-14:-2]


# 1. Visuels produits par les outils de calcul
def test_echeancier_visuels_sans_recopie():
    sortie = calculer_echeancier_credit(1_200_000, 12, 12, mode="amortissement_constant")
    visuels = sortie["visuels"]
    tableau = obtenir_specification(_id(visuels["tableau"]))
    courbe = obtenir_specification(_id(visuels["graphique"]))
    assert tableau["type"] == "tableau" and len(tableau["lignes"]) == 12
    # Les chiffres du tableau sont ceux du calcul, sans recopie
    assert tableau["lignes"][0][5] == sortie["resultat"]["tableau"][0]["echeance_ttc"] == 114040
    assert courbe["type"] == "courbe"
    assert courbe["series_valeurs"][0][0] == 1_200_000
    assert courbe["series_valeurs"][0][-1] == 0


def test_echeancier_long_courbe_annuelle():
    sortie = calculer_echeancier_credit(10_000_000, 8, 360)
    courbe = obtenir_specification(_id(sortie["visuels"]["graphique"]))
    assert len(courbe["etiquettes_x"]) <= MAX_POINTS
    assert courbe["etiquettes_x"][1] == "Année 1"


def test_echeancier_sans_taf_sans_colonne_taf():
    sortie = calculer_echeancier_credit(1_000_000, 10, 12, appliquer_taf=False)
    tableau = obtenir_specification(_id(sortie["visuels"]["tableau"]))
    assert "TAF" not in tableau["colonnes"]


def test_amortissement_visuels():
    sortie = calculer_amortissement(1_000_000, 5)
    tableau = obtenir_specification(_id(sortie["visuels"]["tableau"]))
    assert len(tableau["lignes"]) == 5
    assert tableau["lignes"][0][3] == 200000
    assert "visuels" not in calculer_amortissement(80_000, 5)


# 2. Emplacements inventés par le modèle
def test_emplacement_invente_masque():
    texte = remplacer_marqueurs("Voici :\n\n<<<TABLEAU_1>>>\n\nFin")
    assert "<<<" not in texte
    assert MESSAGE_ELEMENT_NON_GENERE.strip() in texte


def test_emplacement_invente_coupe_dans_le_flux():
    filtre = FiltreMarqueursStream(images_en_url=True)
    morceaux = ["Tableau : <", "<<GRAPH", "IQUE_1>", ">> suite, et a < b."]
    sortie = "".join(filtre.traiter(m) for m in morceaux) + filtre.vider()
    assert "<<<" not in sortie and ">>>" not in sortie
    assert MESSAGE_ELEMENT_NON_GENERE.strip() in sortie
    assert "a < b." in sortie


def test_faux_marqueur_entre_crochets_masque():
    filtre = FiltreMarqueursStream(images_en_url=True)
    morceaux = ["Graphique :\n\n[[GRAPHIQUE_PLACE", "HOLDER]]\n\nSuite. ",
                "[[TABLEAU_ECHEANCIER_COMPLET_", "36_MOIS]] fin"]
    sortie = "".join(filtre.traiter(m) for m in morceaux) + filtre.vider()
    assert "[[" not in sortie
    assert sortie.count(MESSAGE_ELEMENT_NON_GENERE.strip()) == 2


def test_vrai_marqueur_non_touche_par_le_filet():
    from outils_graphiques import graphique_barres

    m = graphique_barres("T", ["A"], ["S"], [[1]])["marqueur"]
    texte = remplacer_marqueurs(m)
    assert "data:image/png;base64," in texte
    assert MESSAGE_ELEMENT_NON_GENERE.strip() not in texte


# 3. Détail du MFP
def test_mfp_detail_avant_reduction_cga():
    sortie = calculer_impot_societe(3_000_000, 30_000_000, regime="RSI",
                                    forme="entreprise_individuelle", adherent_cga=True)
    detail = sortie["detail"]
    assert detail["mfp_avant_reduction_cga"] == 300000
    assert sortie["resultat"]["mfp"] == 150000
    assert "réduction CGA" in detail["mfp_calcul"]
