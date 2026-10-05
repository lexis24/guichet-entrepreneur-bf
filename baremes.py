"""
baremes.py — Référentiel unique des barèmes fiscaux et sociaux (Burkina Faso)
==============================================================================

Règle d'or du projet :
    Aucun taux, aucune tranche et aucun seuil ne doit être écrit en dur
    ailleurs que dans ce fichier. Les outils de calcul (outils_calcul.py)
    lisent les valeurs exclusivement via get_bareme() / valeur().

Chaque barème déclare :
    - sa valeur (None = non encore renseignée → exception à l'usage)
    - son année d'application
    - la source documentaire (valeur du champ `source` de la table `documents`)
    - la référence précise (article / section) pour la citation dans la réponse

Documents de référence utilisés :
    - Code général des impôts, édition officielle 2025 (DGI), à jour de la
      LFR 2024 et de la LF 2025.
    - Support DGB / Direction de la Solde : « Les modalités de détermination
      de l'IUTS à compter du 01/02/2020 ».

ATTENTION : la base ne contient pas la loi de finances 2026. Si la LF 2026 a
modifié un taux, il faudra mettre à jour la valeur, l'année et la source.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Sources documentaires
# ---------------------------------------------------------------------------
# TODO(source) : remplacer par la valeur EXACTE du champ `source` de la table
# `documents` dans Neon. Requête utile :
#     SELECT DISTINCT source FROM documents ORDER BY 1;
# Tant qu'une source commence par "TODO", les barèmes qui la citent sont
# considérés comme NON renseignés et get_bareme() lève une exception.
SOURCE_CGI_2025 = "code_general_impots_2025.pdf"
SOURCE_DGB_IUTS_2020 = "TODO_nom_exact_document_DGB_modalites_IUTS_2020"
# Décret n° 2023-0129/PRES-TRANS/PM/MFPTPS/MEFP portant fixation du taux
# d'appel des cotisations du régime de sécurité sociale (CNSS).
SOURCE_DECRET_CNSS_2023 = "decret_129_cotisations_securite_sociale_2023.pdf"
# Arrêté n° 2022-067/MFPTPS/SG/DGPS portant fixation du plafond des salaires
# soumis à cotisation du régime de sécurité sociale (CNSS).
SOURCE_ARRETE_PLAFOND_CNSS_2022 = (
    "arrete_no_2022-067_fixation_du_plafond_des_salaires_soumis_a_cotisation_du_regime.pdf"
)
# Décret n° 2022-0855/PRES-TRANS/PM/MEFP/MFPTPS portant fixation du taux de
# cotisation des branches du régime de sécurité sociale des agents publics
# de l'Etat (CARFO).
SOURCE_DECRET_CARFO_2022 = "Decret-taux-de-cotisation.pdf"
# Loi de finances 2024 (art. 50) : taux de la contribution spéciale sur le
# bénéfice après impôt (loi n° 009-2023/ALT, art. 6).
SOURCE_LF_2024 = "loi_finances_2024_2026.pdf"
SOURCE_A_IDENTIFIER = "TODO_source_a_identifier_dans_la_base"


# ---------------------------------------------------------------------------
# Exception et structure de données
# ---------------------------------------------------------------------------
class BaremeManquantError(LookupError):
    """Levée lorsqu'un barème est absent, non renseigné ou sans source valide.

    Le message est rédigé pour être relayé tel quel à l'utilisateur final par
    Claude : il indique ce qui manque et pourquoi le calcul est refusé.
    """


@dataclass(frozen=True)
class Bareme:
    """Un barème fiscal ou social, traçable jusqu'à son document source."""

    cle: str            # identifiant unique, ex. "iuts.tranches_mensuelles"
    valeur: Any         # nombre, dict, liste… ; None = à renseigner
    annee: int          # année d'application du barème
    source: str         # valeur du champ `source` de la table `documents`
    reference: str      # article / section, ex. "art. 112"
    description: str    # description courte en français
    note: str = ""      # précision, réserve ou incertitude

    @property
    def est_renseigne(self) -> bool:
        """Vrai si la valeur existe et si la source est identifiée."""
        return self.valeur is not None and not self.source.startswith("TODO")

    def citation(self) -> str:
        """Chaîne de citation à reprendre dans la réponse du chatbot."""
        return f"{self.source} ({self.annee}), {self.reference}"


# ---------------------------------------------------------------------------
# IUTS — Impôt unique sur les traitements et salaires
# ---------------------------------------------------------------------------
_IUTS = [
    Bareme(
        cle="iuts.tranches_mensuelles",
        # Liste de (borne supérieure incluse de la tranche, taux marginal).
        # None = pas de borne supérieure (dernière tranche).
        valeur=[
            (30_000, 0.0),
            (50_000, 0.121),
            (80_000, 0.139),
            (120_000, 0.157),
            (170_000, 0.184),
            (250_000, 0.217),
            (None, 0.25),
        ],
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 112",
        description="Barème progressif mensuel de l'IUTS par tranche",
        note="Les tranches du CGI démarrent à 30.100, 50.100… : cela est "
             "cohérent avec une base imposable arrondie à la centaine.",
    ),
    Bareme(
        cle="iuts.arrondi_base_imposable",
        valeur=100,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 112 (tranches exprimées à la centaine : 30.100, "
                  "50.100…)",
        description="Arrondi de la base imposable IUTS (centaine inférieure)",
        note="Déduit du découpage des tranches de l'art. 112 ; concordant "
             "avec le support DGB 2020 (étape VI). À confirmer par la DGI "
             "(arrondir ou garder la base telle quelle).",
    ),
    Bareme(
        cle="iuts.reduction_charges_famille",
        valeur={0: 0.0, 1: 0.08, 2: 0.10, 3: 0.12, 4: 0.14},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 113-1",
        description="Réduction d'impôt pour charges de famille (sur l'IUTS "
                    "brut calculé)",
        note="Plafonnée à 4 charges. Charges : enfants mineurs, infirmes ou "
             "étudiants de moins de 25 ans, orphelins recueillis et conjoint "
             "sans revenus distincts (art. 113-2). L'épouse salariée est "
             "imposée séparément (art. 113-3).",
    ),
    Bareme(
        cle="iuts.nb_max_charges",
        valeur=4,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 113-1",
        description="Nombre maximal de charges de famille retenues",
    ),
    Bareme(
        cle="iuts.exoneration_logement",
        valeur={"taux_salaire_brut": 0.20, "plafond_mensuel": 75_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 106-1",
        description="Exonération partielle de l'indemnité de logement",
        note="Montant exonéré = min(20 % × salaire brut ; 75 000 ; indemnité "
             "perçue). Le salaire brut s'entend du salaire de base + "
             "indemnités + avantages en nature, diminué des retenues pour "
             "cotisation sociale.",
    ),
    Bareme(
        cle="iuts.exoneration_fonction",
        valeur={"taux_salaire_brut": 0.05, "plafond_mensuel": 50_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 106-1",
        description="Exonération partielle de l'indemnité de fonction",
        note="CGI art. 106-1 : seule l'indemnité de fonction au sens strict "
             "est exonérée, avec UN seul plafond ; en cas de cumul avec un "
             "avantage en nature de même objet, la limite s'applique à la "
             "somme ; les autres primes et indemnités sont imposables "
             "(art. 105) ; la méthode DGB « un plafond par indemnité » n'est "
             "pas retenue.",
    ),
    Bareme(
        cle="iuts.exoneration_transport",
        valeur={"taux_salaire_brut": 0.05, "plafond_mensuel": 30_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 106-1",
        description="Exonération partielle de l'indemnité de transport "
                    "ou de déplacement",
    ),
    Bareme(
        cle="iuts.plafond_deduction_retraite",
        valeur=0.08,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 111",
        description="Plafond de déduction des retenues pour pension/retraite "
                    "(en % du salaire de base)",
    ),
    Bareme(
        cle="iuts.abattement_frais_professionnels",
        valeur={
            "taux_standard": 0.25,
            "taux_categories_superieures": 0.20,
            "categories_superieures": ["P", "A", "B", "6", "1", "2"],
        },
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 111",
        description="Abattement forfaitaire pour frais et charges "
                    "professionnels (en % du salaire de base)",
        note="Liste conforme au CGI 2025 (art. 111) ; les catégories I et II "
             "citées par le support DGB 2020 ne sont pas retenues.",
    ),
    Bareme(
        cle="iuts.avantage_nature_actif_immobilise",
        valeur=0.05,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 110-2",
        description="Coefficient appliqué au 1/12e de la valeur brute d'un "
                    "actif mis à disposition du salarié",
    ),
]

# ---------------------------------------------------------------------------
# Cotisations sociales
# ---------------------------------------------------------------------------
_SOCIAL = [
    Bareme(
        cle="social.carfo.taux_salarie",
        valeur=0.08,
        annee=2022,
        source=SOURCE_DECRET_CARFO_2022,
        reference="art. 2-1 (branche vieillesse, invalidité, décès, part de "
                  "l'agent public)",
        description="Retenue pour pension CARFO, part salariale "
                    "(assiette : salaire indiciaire de carrière)",
        note="Assiette = salaire catégoriel, et non le salaire lié à un "
             "indice forcé.",
    ),
    Bareme(
        cle="social.carfo.taux_employeur",
        valeur={
            "vieillesse_invalidite_deces": 0.12,
            "risques_professionnels": 0.015,
        },
        annee=2022,
        source=SOURCE_DECRET_CARFO_2022,
        reference="art. 2-1 et 2-2",
        description="Cotisation CARFO, part patronale par branche",
        note="Employeurs autres que les organismes de détachement. Voir "
             "social.carfo.taux_employeur_detachement pour le détachement.",
    ),
    Bareme(
        cle="social.carfo.taux_employeur_detachement",
        valeur={
            "vieillesse_invalidite_deces": 0.14,
            "risques_professionnels": 0.015,
        },
        annee=2022,
        source=SOURCE_DECRET_CARFO_2022,
        reference="art. 2-1 et 2-2",
        description="Cotisation CARFO, part patronale d'un organisme de "
                    "détachement ou du détaché payeur",
    ),
    Bareme(
        cle="social.cnss.taux_salarie_vieillesse",
        valeur=0.055,
        annee=2023,
        source=SOURCE_DECRET_CNSS_2023,
        reference="art. 3 (participation du travailleur, branche des pensions)",
        description="Assurance vieillesse CNSS, part salariale",
        note="Assiette = salaire de base + prime de rendement + somme des "
             "indemnités. Assiette légale : art. 10 de la loi n° 004-2021/AN "
             "(ensemble des rémunérations, hors remboursements de frais, dans "
             "la limite d'un plafond fixé par voie réglementaire).",
    ),
    Bareme(
        cle="social.cnss.plafond_assiette_mensuel",
        valeur=800_000,
        annee=2022,
        source=SOURCE_ARRETE_PLAFOND_CNSS_2022,
        reference="art. 2 (9 600 000 FCFA par assuré et par an, soit 800 000 "
                  "par mois)",
        description="Plafond mensuel de l'assiette des cotisations CNSS",
        note="S'applique aux parts salariale et patronale. Remplace l'ancien "
             "plafond de 600 000 FCFA (arrêté de 2003, abrogé par l'art. 3) : "
             "le maximum de 33 000 FCFA de cotisation salariale cité par le "
             "support DGB 2020 (5,5 % × 600 000) est donc périmé.",
    ),
    Bareme(
        cle="social.cnss.taux_employeur",
        valeur={
            "prestations_familiales": 0.06,
            "risques_professionnels": 0.015,
            "assurance_vieillesse": 0.085,
        },
        annee=2023,
        source=SOURCE_DECRET_CNSS_2023,
        reference="art. 2",
        description="Cotisations CNSS, part patronale par branche",
        note="Taux d'appel total de 16 % à la charge de l'employeur ; "
             "« assurance_vieillesse » correspond à la branche des pensions.",
    ),
    Bareme(
        cle="fiscal.tpa.taux",
        valeur=0.03,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 229",
        description="Taxe patronale et d'apprentissage (charge employeur "
                    "sur la masse salariale + avantages en nature)",
        note="Abattement de 20 % de la base pour les adhérents d'un centre de "
             "gestion agréé (art. 228-2). Liste des exonérés à l'art. 227-2.",
    ),
    Bareme(
        cle="fiscal.tpa.abattement_cga",
        valeur=0.20,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 228-2",
        description="Abattement sur la base TPA pour adhérents CGA",
    ),
]

# ---------------------------------------------------------------------------
# TVA
# ---------------------------------------------------------------------------
_TVA = [
    Bareme(
        cle="tva.taux_normal",
        valeur=0.18,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 317",
        description="Taux normal de TVA",
    ),
    Bareme(
        cle="tva.taux_reduit",
        valeur=0.10,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 317",
        description="Taux réduit de TVA",
        note="Réservé à l'hébergement et à la restauration fournis par des "
             "hôtels, restaurants et organismes assimilés agréés, ainsi qu'au "
             "transport aérien national.",
    ),
    Bareme(
        cle="tva.arrondi",
        valeur=1,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 317 in fine",
        description="Arrondi de la TVA liquidée au franc inférieur",
    ),
]

# ---------------------------------------------------------------------------
# Impôt sur les sociétés, MFP, IBICA, régimes
# ---------------------------------------------------------------------------
_IS = [
    Bareme(
        cle="is.taux",
        valeur=0.275,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 87",
        description="Taux de l'impôt sur les sociétés (sans abattement)",
    ),
    Bareme(
        cle="is.arrondi_base",
        valeur=1_000,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 87",
        description="Fraction du bénéfice imposable inférieure à 1 000 FCFA "
                    "négligée",
    ),
    Bareme(
        cle="is.acomptes",
        valeur={
            "nombre": 3,
            "base_pct_impot_reference": 0.75,
            "echeances": ["15 juillet", "15 octobre", "15 janvier"],
        },
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 91 et 92",
        description="Acomptes provisionnels IS : 3 acomptes égaux, calculés "
                    "sur 75 % de l'IS de l'exercice de référence",
        note="Les sociétés nouvelles en sont dispensées pour le premier "
             "exercice (art. 91).",
    ),
    Bareme(
        cle="mfp.taux",
        valeur=0.005,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 89 (IS) et art. 24 (IBICA)",
        description="Minimum forfaitaire de perception : taux sur le CA HT",
    ),
    Bareme(
        cle="mfp.arrondi_ca",
        valeur=100_000,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 89 (IS) et art. 23 (IBICA)",
        description="CA HT arrondi aux 100 000 FCFA inférieurs pour le MFP",
    ),
    Bareme(
        cle="mfp.minimum",
        valeur={"RNI": 1_000_000, "RSI": 300_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 89 (IS) et art. 24 (IBICA)",
        description="Montant plancher du MFP selon le régime d'imposition",
        note="Les stations-service et les distributeurs agréés de recharge "
             "prépayée (activité exclusive) ne paient que ce minimum.",
    ),
    Bareme(
        cle="mfp.reduction_cga",
        valeur=0.50,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 89 et art. 196",
        description="Réduction du MFP pour adhérents d'un centre de gestion "
                    "agréé",
    ),
    Bareme(
        cle="mfp.exoneration_premier_exercice",
        valeur=True,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 90 (IS) et art. 27 (IBICA)",
        description="Exonération de MFP pour le premier exercice des "
                    "entreprises nouvelles",
    ),
    Bareme(
        cle="ibica.tranches",
        valeur=[(500_000, 0.10), (1_000_000, 0.20), (None, 0.275)],
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 13",
        description="Barème progressif IBICA (entrepreneurs individuels)",
        note="Même barème pour l'IBNC (art. 39-1).",
    ),
    Bareme(
        cle="ibica.arrondi_base",
        valeur=1_000,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 13",
        description="Bénéfice imposable IBICA arrondi aux 1 000 FCFA "
                    "inférieurs",
    ),
    Bareme(
        cle="ibica.reduction_cga",
        valeur=0.30,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 14 et art. 196",
        description="Réduction d'impôt sur les bénéfices pour adhérents CGA",
    ),
    Bareme(
        cle="regimes.seuils_ca_ht",
        valeur={"RNI_min": 50_000_000, "RSI_min": 15_000_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 527, 529 et 533",
        description="Seuils de chiffre d'affaires HT annuel : RNI ≥ 50 M ; "
                    "RSI de 15 M à moins de 50 M ; CME en dessous de 15 M",
    ),
]

# ---------------------------------------------------------------------------
# Contribution spéciale sur le bénéfice, CME, patente
# ---------------------------------------------------------------------------
_AUTRES_IMPOTS_ENTREPRISES = [
    Bareme(
        cle="csb.taux",
        valeur=0.02,
        annee=2024,
        source=SOURCE_LF_2024,
        reference="art. 50 LF 2024 (art. 6 de la loi n° 009-2023/ALT)",
        description="Contribution spéciale sur le bénéfice après impôt des "
                    "entreprises",
        note="Due par les entreprises personnes physiques ou morales ; les "
             "entreprises exonérées la paient sur le bénéfice net diminué de "
             "l'impôt qui aurait été dû (LF 2026, art. 37). Non déductible.",
    ),
    Bareme(
        cle="cme.seuils",
        valeur={"forfait_max": 5_000_000, "cme_max": 15_000_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 533-1 et 533-2",
        description="Seuils de chiffre d'affaires de la contribution des "
                    "micro-entreprises (forfait < 5 M pour les personnes "
                    "physiques ; régime déclaratif jusqu'à 15 M exclu)",
    ),
    Bareme(
        cle="cme.classes",
        # (borne, borne incluse, classe), du plus petit au plus grand CA
        valeur=[
            (1_500_000, True, 8), (3_000_000, True, 7), (5_000_000, False, 6),
            (7_000_000, True, 5), (9_000_000, True, 4), (11_000_000, True, 3),
            (13_000_000, True, 2), (15_000_000, False, 1),
        ],
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 536-1 (classes)",
        description="Classe CME selon le chiffre d'affaires ou la recette "
                    "annuelle",
    ),
    Bareme(
        cle="cme.tarifs",
        valeur={
            "A": {1: 200_000, 2: 160_000, 3: 120_000, 4: 80_000,
                  5: 60_000, 6: 30_000, 7: 20_000, 8: 10_000},
            "B": {1: 160_000, 2: 120_000, 3: 80_000, 4: 60_000,
                  5: 42_000, 6: 20_000, 7: 12_000, 8: 6_000},
            "C": {1: 120_000, 2: 80_000, 3: 54_000, 4: 42_000,
                  5: 30_000, 6: 12_000, 7: 9_000, 8: 2_500},
            "D": {1: 80_000, 2: 48_000, 3: 30_000, 4: 18_000,
                  5: 14_000, 6: 6_000, 7: 3_500, 8: 2_000},
        },
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 536 (tarifs par zone et par classe)",
        description="Montant annuel de la CME par zone et par classe "
                    "(activités exercées à demeure)",
    ),
    Bareme(
        cle="cme.zones",
        valeur={
            "A": ["Ouagadougou", "Bobo-Dioulasso"],
            "B": ["Banfora", "Dédougou", "Fada N'gourma", "Gaoua", "Kaya",
                  "Koudougou", "Koupéla", "Ouahigouya", "Pô", "Tenkodogo",
                  "Manga", "Ziniaré", "Dori", "Pouytenga"],
        },
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 536-2 (zones)",
        description="Localités des zones A et B de la CME",
        note="Zone C : autres chefs-lieux de provinces et autres communes "
             "urbaines ; zone D : autres localités.",
    ),
    Bareme(
        cle="cme.ambulants",
        valeur={"vehicule_automobile": 40_000, "engin_deux_ou_trois_roues": 12_000,
                "velo": 9_000, "autre_moyen": 6_000, "a_pied": 4_000},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 538",
        description="CME des activités ambulantes, selon le moyen de "
                    "déplacement (par engin)",
        note="Les charrettes suivent le tarif des engins à deux ou trois roues ; "
             "les marchands forains sont assimilés aux ambulants.",
    ),
    Bareme(
        cle="patente.tableau_a",
        # (CA HT maximal inclus, droit fixe) ; au-delà : supplément
        valeur={
            "tranches": [
                (5_000_000, 10_000), (7_000_000, 15_000), (10_000_000, 25_000),
                (15_000_000, 40_000), (20_000_000, 60_000), (30_000_000, 85_000),
                (50_000_000, 125_000), (75_000_000, 175_000),
                (100_000_000, 250_000), (150_000_000, 325_000),
                (200_000_000, 400_000),
            ],
            "supplement": {"par_tranche": 100_000, "tranche": 100_000_000},
        },
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 239-2 (tableau A, cas général)",
        description="Droit fixe de la patente selon le chiffre d'affaires HT "
                    "de l'exercice précédent",
        note="Au-dessus de 200 millions : 100 000 F par 100 millions ou "
             "fraction de 100 millions.",
    ),
    Bareme(
        cle="patente.tableau_b",
        valeur={
            "tranches": [
                (1_000_000, 25_000), (3_000_000, 35_000), (5_000_000, 50_000),
                (10_000_000, 100_000), (15_000_000, 150_000),
                (20_000_000, 200_000), (25_000_000, 250_000),
                (30_000_000, 300_000), (40_000_000, 350_000),
                (50_000_000, 400_000),
            ],
            "supplement": {"par_tranche": 50_000, "tranche": 10_000_000},
            # tranche dont le montant imprimé est ambigu (voir la note)
            "tranches_a_confirmer": [5_000_000],
        },
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 239-3 (tableau B, professions libérales)",
        description="Droit fixe de la patente des professions libérales",
        note="INCERTITUDE : pour la classe de 3 à 5 millions, le CGI 2025 "
             "imprime « 50.0000 F » (coquille). 50 000 F est retenu par "
             "cohérence de la progression (35 000 puis 100 000) : à "
             "confirmer par la DGI.",
    ),
    Bareme(
        cle="patente.droit_proportionnel",
        valeur={"taux": 0.08, "minimum_fraction_droit_fixe": 0.2},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 241",
        description="Droit proportionnel de la patente : 8 % de la valeur "
                    "locative des locaux professionnels, au moins 1/5 du droit "
                    "fixe",
    ),
]

# ---------------------------------------------------------------------------
# Retenues à la source, IRF, IRCM
# ---------------------------------------------------------------------------
_RETENUES = [
    Bareme(
        cle="retenue.prestations_residents",
        valeur={"prestataire_avec_ifu": 0.05, "travaux_immobiliers_publics": 0.01,
                "travail_temporaire": 0.02, "prestataire_sans_ifu": 0.25},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 207",
        description="Retenue à la source sur les sommes versées aux "
                    "prestataires résidents",
        note="Taux sur le montant HT (sur le montant versé sans IFU). "
             "Taux inchangés par la LF 2026 (art. 15, nouvelle rédaction de "
             "l'art. 207).",
    ),
    Bareme(
        cle="retenue.non_determines",
        valeur={"vacation_ou_prestation_manuelle": 0.02,
                "entite_publique_ou_non_lucrative": 0.05,
                "prestation_intellectuelle_occasionnelle": 0.10},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 221",
        description="Retenue à la source libératoire sur les sommes perçues "
                    "par les contribuables du régime non déterminé",
        note="Taux inchangés par la LF 2026 (art. 16). La retenue ne peut "
             "pas être prise en charge par le débiteur.",
    ),
    Bareme(
        cle="irf.abattement",
        valeur=0.50,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 125-1",
        description="Abattement forfaitaire sur le loyer brut HT pour l'IRF",
    ),
    Bareme(
        cle="irf.tranches",
        valeur=[(100_000, 0.18), (None, 0.25)],
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 126",
        description="Barème progressif de l'impôt sur les revenus fonciers "
                    "(par location et par mois)",
        note="La retenue opérée par un locataire soumis à l'art. 215 est égale "
             "à l'IRF dû (art. 216).",
    ),
    Bareme(
        cle="ircm.taux",
        valeur={"dividendes": 0.125, "obligations": 0.06, "creances": 0.25,
                "comptes_depot": 0.125},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 140",
        description="Taux de l'impôt sur le revenu des capitaux mobiliers",
        note="Dividendes et autres produits de valeurs mobilières 12,5 % ; "
             "obligations émises au Burkina 6 % ; créances 25 %, réduit de "
             "moitié pour les comptes de dépôt et comptes courants bancaires. "
             "Sous réserve des conventions fiscales internationales.",
    ),
    Bareme(
        cle="ircm.reduction_societes_nouvelles",
        valeur={"reduction": 0.5, "exercices": 3, "duree_max_mois": 42},
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 141",
        description="Réduction de moitié de l'IRCM sur les produits distribués "
                    "par une société nouvelle (3 premiers exercices)",
        note="Taux de 3 % pour les sociétés communautaires (non géré par "
             "l'outil).",
    ),
]

# ---------------------------------------------------------------------------
# Amortissements
# ---------------------------------------------------------------------------
_AMORT = [
    Bareme(
        cle="amort.seuil_charge_directe",
        valeur=100_000,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 75-3",
        description="Acquisitions de moins de 100 000 FCFA déductibles en "
                    "charges l'année d'acquisition",
    ),
    Bareme(
        cle="amort.coefficients_degressif",
        # (durée min incluse, durée max incluse ou None, coefficient)
        valeur=[(3, 4, 1.5), (5, 6, 2.0), (7, None, 2.5)],
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 78-2",
        description="Coefficients appliqués au taux linéaire pour obtenir le "
                    "taux dégressif",
        note="Point de départ du dégressif : 1er jour du mois d'acquisition "
             "(art. 78-3). Pour le linéaire : jour de mise en service, prorata "
             "(art. 75-5). Bascule sur le linéaire lorsque l'annuité dégressive "
             "devient inférieure à VNC / années restantes (art. 78-4).",
    ),
    Bareme(
        cle="amort.duree_min_degressif",
        valeur=3,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 78-1",
        description="Durée de vie minimale (ans) pour le dégressif ; biens "
                    "usagés exclus",
    ),
    Bareme(
        cle="amort.biens_eligibles_degressif",
        valeur=[
            "matériels et outillages de fabrication, transformation, "
            "exploitation minière, production agricole, pastorale, "
            "halieutique ou forestière",
            "matériels de manutention",
            "matériels de recherche scientifique ou technique",
            "installations de magasinage et de stockage (hors locaux)",
            "matériels des entreprises touristiques et hôtelières "
            "(hors bureau)",
            "matériels de panification et de pâtisserie",
            "machines informatiques",
            "équipements techniques de téléphonie mobile",
            "matériels de construction ou de travaux publics",
            "matériels de transport ferroviaire ou aéronautique",
            "équipements d'épuration des eaux et d'assainissement de l'air",
            "machines productrices de vapeur, chaleur ou énergie",
            "matériels de sécurité ou à caractère médico-social",
        ],
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 78-1",
        description="Liste limitative des biens éligibles au dégressif "
                    "(régimes du réel)",
    ),
    Bareme(
        cle="amort.taux_lineaires_usuels",
        valeur=None,  # TODO : le CGI renvoie aux « usages de chaque nature
                      # d'industrie » (art. 75-1) sans fixer de taux.
                      # Structure attendue : {"batiments": 0.05, ...}
        annee=0,
        source=SOURCE_A_IDENTIFIER,
        reference="TODO (art. 75-1 renvoie aux usages)",
        description="Taux/durées d'amortissement linéaire admis par catégorie "
                    "de bien",
        note="En attendant, l'outil exigera une durée fournie explicitement "
             "par l'utilisateur.",
    ),
]

# ---------------------------------------------------------------------------
# Crédit
# ---------------------------------------------------------------------------
_CREDIT = [
    Bareme(
        cle="credit.taf_taux",
        valeur=0.17,
        annee=2025,
        source=SOURCE_CGI_2025,
        reference="art. 392-7",
        description="Taxe sur les activités financières sur intérêts, agios "
                    "et commissions bancaires",
        note="TAF calculée sur le montant brut des intérêts, agios et "
             "commissions, hors taxe elle-même (art. 392-5) ; régie comme la "
             "TVA (art. 392-9) et substituée à elle (art. 307-25) ; ajoutée "
             "aux intérêts par défaut ; exonérations art. 392-4.",
    ),
    Bareme(
        cle="credit.taux_usure",
        valeur=None,  # TODO : taux d'usure UMOA/BCEAO non présent dans la base
        annee=0,
        source=SOURCE_A_IDENTIFIER,
        reference="TODO",
        description="Taux effectif global maximal (usure)",
        note="Facultatif : sert seulement à émettre un avertissement.",
    ),
]

# ---------------------------------------------------------------------------
# Registre et accès
# ---------------------------------------------------------------------------
BAREMES: dict[str, Bareme] = {
    b.cle: b for b in (_IUTS + _SOCIAL + _TVA + _IS + _AUTRES_IMPOTS_ENTREPRISES
                       + _RETENUES + _AMORT + _CREDIT)
}


def get_bareme(cle: str) -> Bareme:
    """Retourne le barème `cle` ou lève BaremeManquantError.

    L'exception est levée si la clé n'existe pas, si la valeur vaut None
    ou si la source n'est pas encore identifiée ("TODO…"). Le calcul
    s'arrête alors au lieu de produire un résultat faux.
    """
    bareme = BAREMES.get(cle)
    if bareme is None:
        raise BaremeManquantError(
            f"Barème inconnu : '{cle}'. Il n'existe pas dans baremes.py."
        )
    if not bareme.est_renseigne:
        raise BaremeManquantError(
            f"Barème '{cle}' ({bareme.description}) non renseigné ou sans "
            f"source vérifiée dans la base documentaire. Calcul impossible "
            f"sans cette donnée officielle."
        )
    return bareme


def valeur(cle: str) -> Any:
    """Raccourci : valeur du barème `cle` (avec les mêmes contrôles)."""
    return get_bareme(cle).valeur


def lister_baremes_manquants() -> list[str]:
    """Liste des clés encore à compléter (utile au démarrage et en test)."""
    return sorted(c for c, b in BAREMES.items() if not b.est_renseigne)


if __name__ == "__main__":
    # Contrôle rapide : python baremes.py
    print(f"{len(BAREMES)} barèmes déclarés.")
    manquants = lister_baremes_manquants()
    print(f"{len(manquants)} à compléter :")
    for c in manquants:
        print(f"  - {c} : {BAREMES[c].description}")