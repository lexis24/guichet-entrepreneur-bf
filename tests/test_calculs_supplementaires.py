"""Tests des calculs ajoutés : CME, patente, retenues à la source, IRF, IRCM,
contribution spéciale sur le bénéfice et CARFO en détachement.

Valeurs attendues vérifiées à la main à partir du CGI 2025 (art. 125, 126,
140, 141, 207, 221, 239, 241, 533 à 538), de la LF 2024 (art. 50) et du
décret n° 2022-0855.
"""

from __future__ import annotations

import pytest

from outils_calcul import (
    calculer_cme,
    calculer_cotisations_sociales,
    calculer_impot_societe,
    calculer_ircm,
    calculer_irf,
    calculer_patente,
    calculer_retenue_source,
)


# CME (art. 533 à 538)
@pytest.mark.parametrize("ca, zone, attendu", [
    (4_000_000, "Ouagadougou", (6, 30_000)),
    (8_000_000, "koupela", (4, 60_000)),
    (1_000_000, "D", (8, 2_000)),
    (1_500_000, "A", (8, 10_000)),     # borne incluse
    (5_000_000, "A", (5, 60_000)),     # 5 M : classe 5, régime déclaratif
])
def test_cme_classes_et_zones(ca, zone, attendu):
    r = calculer_cme(ca, zone)["resultat"]
    assert (r["classe"], r["cme_annuelle"]) == attendu


def test_cme_regimes():
    assert calculer_cme(4_999_999, "A")["resultat"]["regime"] == "CME-régime du forfait"
    assert calculer_cme(5_000_000, "A")["resultat"]["regime"] == "CME-régime déclaratif"
    morale = calculer_cme(2_000_000, "A", forme="personne_morale")["resultat"]
    assert morale["regime"] == "CME-régime déclaratif"


def test_cme_ambulant():
    r = calculer_cme(2_000_000, ambulant="engin_deux_ou_trois_roues", nombre_engins=2)
    assert r["resultat"]["cme_annuelle"] == 24_000
    assert r["resultat"]["paiement_par_quart"] == 6_000


@pytest.mark.parametrize("appel", [
    pytest.param(lambda: calculer_cme(15_000_000, "A"), id="ca_trop_eleve"),
    pytest.param(lambda: calculer_cme(2_000_000, "Réo"), id="zone_inconnue"),
    pytest.param(lambda: calculer_cme(2_000_000, "A", profession_liberale=True),
                 id="profession_liberale"),
])
def test_cme_refus(appel):
    with pytest.raises(ValueError):
        appel()


# Patente (art. 239 et 241)
def test_patente_cas_general():
    r = calculer_patente(60_000_000, 2_400_000)["resultat"]
    assert r == {"droit_fixe": 175_000, "droit_proportionnel": 192_000,
                 "patente_totale": 367_000}


def test_patente_au_dela_de_200_millions_et_minimum():
    r = calculer_patente(450_000_000, 0)["resultat"]
    assert r["droit_fixe"] == 700_000          # 400 000 + 3 × 100 000
    assert r["droit_proportionnel"] == 140_000  # minimum : 1/5 du droit fixe


def test_patente_profession_liberale():
    assert calculer_patente(72_000_000, 1_000_000,
                            profession_liberale=True)["resultat"]["droit_fixe"] == 550_000
    sortie = calculer_patente(4_000_000, 600_000, profession_liberale=True)
    assert sortie["resultat"]["droit_fixe"] == 50_000
    assert any("ambiguë" in a for a in sortie["avertissements"])


# Retenues à la source (art. 207 et 221)
@pytest.mark.parametrize("montant, cas, retenue", [
    (1_000_000, "prestataire_avec_ifu", 50_000),
    (1_000_000, "travaux_immobiliers_publics", 10_000),
    (1_000_000, "travail_temporaire", 20_000),
    (200_000, "prestataire_sans_ifu", 50_000),
    (100_000, "non_determine_vacation_ou_prestation_manuelle", 2_000),
    (100_000, "non_determine_entite_publique_ou_non_lucrative", 5_000),
    (300_000, "non_determine_prestation_intellectuelle", 30_000),
])
def test_retenues_source(montant, cas, retenue):
    r = calculer_retenue_source(montant, cas)["resultat"]
    assert r["retenue"] == retenue
    assert r["montant_net_verse"] == montant - retenue


# IRF (art. 125 et 126)
@pytest.mark.parametrize("loyer, base, irf", [
    (150_000, 75_000, 13_500),
    (500_000, 250_000, 55_500),   # 18 % × 100 000 + 25 % × 150 000
])
def test_irf(loyer, base, irf):
    r = calculer_irf(loyer)["resultat"]
    assert (r["base_imposable"], r["irf_mensuel"]) == (base, irf)


# IRCM (art. 140 et 141)
def test_ircm():
    assert calculer_ircm(10_000_000, "dividendes")["resultat"]["ircm"] == 1_250_000
    assert calculer_ircm(10_000_000, "dividendes",
                         societe_nouvelle=True)["resultat"]["ircm"] == 625_000
    assert calculer_ircm(1_000_000, "obligations")["resultat"]["ircm"] == 60_000
    assert calculer_ircm(1_000_000, "creances")["resultat"]["ircm"] == 250_000
    with pytest.raises(ValueError):
        calculer_ircm(1_000_000, "creances", societe_nouvelle=True)


# Contribution spéciale sur le bénéfice (LF 2024, art. 50)
def test_contribution_speciale_benefice():
    r = calculer_impot_societe(10_000_500, 300_000_000)["resultat"]
    assert r["contribution_speciale_benefice"] == 145_010   # 2 % × 7 250 500
    assert r["total_impots_sur_benefice"] == 2_895_010
    sans = calculer_impot_societe(10_000_500, 300_000_000,
                                  inclure_contribution_speciale=False)["resultat"]
    assert "contribution_speciale_benefice" not in sans


# CARFO en détachement (décret n° 2022-0855, art. 2)
def test_carfo_detachement():
    assert calculer_cotisations_sociales(
        200_000, regime="CARFO", organisme_detachement=True)["resultat"]["part_patronale"] == 31_000
    with pytest.raises(ValueError):
        calculer_cotisations_sociales(200_000, organisme_detachement=True)
