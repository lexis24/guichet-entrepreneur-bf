"""Tests des outils de calcul fiscaux (outils_calcul.py) et des barèmes.

Valeurs attendues fixées à la main : ne pas les ajuster pour faire passer
un test, analyser l'écart.
"""

from __future__ import annotations

import pytest

from baremes import BaremeManquantError, get_bareme
from outils_calcul import (
    calculer_amortissement,
    calculer_cotisations_sociales,
    calculer_echeancier_credit,
    calculer_impot_societe,
    calculer_iuts,
    calculer_tva,
)

# Appels des cas 1 à 7, réutilisés par le test de structure (cas 10)
APPELS = {
    "iuts": lambda: calculer_iuts(salaire_base=200_000, indemnite_logement=50_000,
                                  indemnite_transport=25_000, retenue_retraite=15_125,
                                  nb_charges=2),
    "tva_ht_vers_ttc": lambda: calculer_tva(100_000),
    "tva_ttc_vers_ht": lambda: calculer_tva(118_000, sens="TTC_vers_HT"),
    "impot_societe": lambda: calculer_impot_societe(benefice_imposable=10_000_500,
                                                    chiffre_affaires_ht=300_000_000),
    "amortissement": lambda: calculer_amortissement(1_000_000, 5),
    "amortissement_charge": lambda: calculer_amortissement(80_000, 5),
    "credit": lambda: calculer_echeancier_credit(1_200_000, 12, 12,
                                                 mode="amortissement_constant"),
}


# 1. IUTS
def test_iuts():
    r = APPELS["iuts"]()["resultat"]
    assert r["iuts_net_mensuel"] == 16021
    assert r["base_imposable"] == 146800


# 2. TVA HT → TTC
def test_tva_ht_vers_ttc():
    r = APPELS["tva_ht_vers_ttc"]()["resultat"]
    assert (r["montant_ht"], r["tva"], r["montant_ttc"]) == (100000, 18000, 118000)


# 3. TVA TTC → HT
def test_tva_ttc_vers_ht():
    r = APPELS["tva_ttc_vers_ht"]()["resultat"]
    assert (r["montant_ht"], r["tva"]) == (100000, 18000)


# 4. Impôt sur les sociétés, MFP et acomptes
def test_impot_societe():
    r = APPELS["impot_societe"]()["resultat"]
    assert r["impot_sur_benefices"] == 2750000
    assert r["mfp"] == 1500000
    assert r["impot_du"] == 2750000
    assert [a["montant"] for a in r["acomptes_exercice_suivant"]] == [687500] * 3


# 5. Amortissement linéaire sans date
def test_amortissement_lineaire():
    sortie = APPELS["amortissement"]()
    r = sortie["resultat"]
    assert [l["annuite"] for l in r["tableau"]] == [200000] * 5
    assert r["total_amorti"] == 1000000
    assert any("Date non fournie" in a for a in sortie["avertissements"])


# 6. Bien de faible valeur : charge déductible
def test_amortissement_charge_deductible():
    assert APPELS["amortissement_charge"]()["resultat"]["traitement"] == "charge_deductible"


# 7. Echéancier de crédit à amortissement constant
def test_echeancier_credit():
    tableau = APPELS["credit"]()["resultat"]["tableau"]
    p1 = tableau[0]
    assert p1["interets"] == 12000
    assert p1["taf"] == 2040
    assert p1["capital_rembourse"] == 100000
    assert p1["echeance_ttc"] == 114040
    assert tableau[-1]["capital_restant"] == 0


# 8. Cotisations CNSS (barèmes renseignés : décret 2023-0129, arrêté 2022-067)
def test_cotisations_sociales_cnss():
    r = calculer_cotisations_sociales(200_000)["resultat"]
    assert r["part_salariale"] == 11000
    assert r["part_patronale"] == 38000


# 9. Clé de barème inconnue
def test_bareme_inexistant():
    with pytest.raises(BaremeManquantError):
        get_bareme("cle_inexistante")


# 10. Format de retour commun et citations
@pytest.mark.parametrize("nom", list(APPELS))
def test_structure_retour(nom):
    sortie = APPELS[nom]()
    for cle in ("outil", "resultat", "detail", "baremes_utilises",
                "annees_baremes", "avertissements"):
        assert cle in sortie
    assert sortie["baremes_utilises"]
    for b in sortie["baremes_utilises"]:
        assert b["citation"]
