"""Menu « Cas pratique » : énoncés chiffrés complets, filtrés par thématique.

Chaque énoncé doit pouvoir être calculé sans question complémentaire : on
vérifie ici, outil par outil, le résultat que le modèle doit obtenir avec les
données de l'énoncé (valeurs de CALCULS.md).
"""

from __future__ import annotations

import pytest

import config
import questions_suggestions as qs
from outils_calcul import (
    calculer_amortissement,
    calculer_cme,
    calculer_cotisations_sociales,
    calculer_echeancier_credit,
    calculer_impot_societe,
    calculer_ircm,
    calculer_irf,
    calculer_iuts,
    calculer_patente,
    calculer_retenue_source,
    calculer_salaire_net,
    calculer_tva,
)


def test_sans_theme_tous_les_cas():
    tous = [c for cas in qs.CAS_PRATIQUES_PAR_THEME.values() for c in cas]
    assert qs.get_cas_pratiques([]) == tous
    assert len(tous) == len(set(tous)) == 13


def test_filtre_par_thematique():
    assert qs.get_cas_pratiques(["Droit social"]) == qs.CAS_PRATIQUES_PAR_THEME[
        "droit_social_travail"]
    cumul = qs.get_cas_pratiques(["Fiscalité et finances publiques",
                                  "Sources de financement et investissement"])
    assert len(cumul) == 9


def test_thematique_sans_cas_ou_mode_coach():
    assert qs.get_cas_pratiques(["Marchés publics"]) == []
    assert qs.get_cas_pratiques(["Thématique inexistante"]) == []
    assert qs.get_cas_pratiques([], mode="coach") == []


def test_cles_de_la_banque_existent_dans_config():
    assert set(qs.CAS_PRATIQUES_PAR_THEME) <= set(config.THEMATIQUES.values())


@pytest.mark.parametrize("calcul, attendu", [
    (lambda: calculer_iuts(200_000, indemnite_logement=50_000, indemnite_transport=25_000,
                           retenue_retraite=15_125, categorie="C", nb_charges=2)
     ["resultat"]["iuts_net_mensuel"], 16_021),
    (lambda: calculer_salaire_net(200_000, prime_rendement=50_000, categorie="C",
                                  inclure_cout_employeur=True)
     ["resultat"]["cout_total_employeur"], 297_500),
    (lambda: calculer_cotisations_sociales(1_000_000)["resultat"]["part_patronale"], 158_000),
    (lambda: calculer_cotisations_sociales(200_000, regime="CARFO", organisme_detachement=True)
     ["resultat"]["part_patronale"], 31_000),
    (lambda: calculer_tva(2_500_000)["resultat"]["tva"], 450_000),
    (lambda: calculer_impot_societe(10_000_500, 300_000_000)
     ["resultat"]["total_impots_sur_benefice"], 2_895_010),
    (lambda: calculer_cme(8_000_000, "Koupéla")["resultat"]["cme_annuelle"], 60_000),
    (lambda: calculer_patente(60_000_000, 2_400_000)["resultat"]["patente_totale"], 367_000),
    (lambda: calculer_irf(500_000)["resultat"]["irf_mensuel"], 55_500),
    (lambda: calculer_retenue_source(1_000_000, "prestataire_avec_ifu")["resultat"]["retenue"],
     50_000),
    (lambda: calculer_ircm(10_000_000, "dividendes")["resultat"]["ircm"], 1_250_000),
    (lambda: calculer_echeancier_credit(5_000_000, 12, 24)
     ["resultat"]["echeance_premiere_periode"], 243_867),
    (lambda: calculer_amortissement(15_000_000, 5, date_mise_en_service="2026-01-01")
     ["resultat"]["tableau"][0]["annuite"], 3_000_000),
])
def test_chaque_cas_se_calcule(calcul, attendu):
    assert calcul() == attendu
