"""
outils_calcul.py — Outils de calcul fiscaux et sociaux (function calling)
=========================================================================

Chaque fonction publique est une « fonction pure » :
    - aucune dépendance à Shiny, à Neon ou au réseau ;
    - toutes les valeurs réglementaires viennent de baremes.py ;
    - la docstring sert de description d'outil à Claude (via chatlas) : elle
      doit rester précise, en français, avec une section « Args ».

Format de retour commun (dict sérialisable en JSON) :
    {
        "outil": nom de la fonction,
        "resultat": {valeurs principales},
        "detail": {étapes intermédiaires},
        "baremes_utilises": [{cle, description, annee, source, reference, citation}],
        "annees_baremes": [2025, ...],
        "avertissements": [messages à relayer à l'utilisateur],
        "visuels": {"tableau": marqueur, "graphique": marqueur, "consigne": …}
                   (échéancier et amortissement seulement)
    }

Les tableaux et graphiques de l'échéancier et du plan d'amortissement sont
produits ICI, à partir des chiffres calculés : Claude n'a pas à recopier des
dizaines de lignes (source d'erreurs de transcription) dans un second outil.

Règle en cas d'incertitude : le CGI 2025 prévaut.
Barème manquant → BaremeManquantError (jamais de valeur supposée).
Donnée d'entrée invalide → ValueError avec un message explicite.
"""

from __future__ import annotations

import calendar
import math
import unicodedata
from datetime import date
from typing import Literal, Optional

from baremes import BaremeManquantError, get_bareme
from outils_graphiques import MAX_POINTS, formater_nombre, graphique_courbe, tableau_formate

NOTE_ARRONDI_IMPOT = (
    "Montant arrondi au franc le plus proche : le CGI ne fixe pas de règle "
    "d'arrondi pour cet impôt."
)

CONSIGNE_VISUELS = (
    "Tableau et graphique déjà prêts : recopie EXACTEMENT le ou les marqueurs "
    "voulus, chacun seul sur sa ligne. N'appelle pas tableau_formate ni "
    "graphique_courbe pour ces mêmes données."
)


# ---------------------------------------------------------------------------
# Utilitaires internes
# ---------------------------------------------------------------------------
class _Traceur:
    """Collecte les barèmes consultés et les avertissements d'un calcul."""

    def __init__(self) -> None:
        self._baremes: dict[str, dict] = {}
        self.avertissements: list[str] = []

    def v(self, cle: str):
        """Lit un barème (exception si manquant) et le mémorise pour la citation."""
        b = get_bareme(cle)
        self._baremes[cle] = {
            "cle": b.cle,
            "description": b.description,
            "annee": b.annee,
            "source": b.source,
            "reference": b.reference,
            "citation": b.citation(),
        }
        return b.valeur

    def avertir(self, message: str) -> None:
        if message not in self.avertissements:
            self.avertissements.append(message)

    def absorber(self, sous_resultat: dict) -> None:
        """Reprend les barèmes et avertissements d'un sous-calcul."""
        for b in sous_resultat["baremes_utilises"]:
            self._baremes[b["cle"]] = b
        for a in sous_resultat["avertissements"]:
            self.avertir(a)

    def source_courte(self) -> str:
        """Citation compacte des barèmes consultés, pour la ligne « Source »."""
        groupes: dict[tuple, list] = {}
        for b in self._baremes.values():
            groupes.setdefault((b["source"], b["annee"]), []).append(b["reference"])
        return " ; ".join(f"{s} ({a}), {', '.join(dict.fromkeys(refs))}"
                          for (s, a), refs in groupes.items())

    def visuels(self, fabrique) -> Optional[dict]:
        """Produit tableau et graphique ; un échec n'empêche jamais le calcul."""
        try:
            return {**fabrique(), "consigne": CONSIGNE_VISUELS}
        except Exception as e:  # visuel facultatif : le calcul reste valable
            self.avertir(f"Tableau et graphique non générés ({e}).")
            return None

    def emballer(self, outil: str, resultat: dict, detail: dict,
                 visuels: Optional[dict] = None) -> dict:
        baremes = list(self._baremes.values())
        sortie = {
            "outil": outil,
            "resultat": resultat,
            "detail": detail,
            "baremes_utilises": baremes,
            "annees_baremes": sorted({b["annee"] for b in baremes}),
            "avertissements": self.avertissements,
        }
        if visuels:
            sortie["visuels"] = visuels
        return sortie


def _verifier_positif(nom: str, valeur: float) -> None:
    if valeur is None or valeur < 0:
        raise ValueError(f"'{nom}' doit être un montant positif ou nul (reçu : {valeur}).")


def _arrondi_inferieur(montant: float, pas: int) -> int:
    """Arrondit `montant` au multiple inférieur de `pas` (ex. centaine)."""
    return int(math.floor(montant / pas) * pas)


def _appliquer_tranches(base: float, tranches: list) -> tuple[float, list]:
    """Applique un barème progressif par tranches (borne_sup, taux marginal)."""
    total, detail, borne_inf = 0.0, [], 0
    for borne_sup, taux in tranches:
        if base <= borne_inf:
            break
        haut = base if borne_sup is None else min(base, borne_sup)
        assiette = haut - borne_inf
        impot = assiette * taux
        detail.append({
            "de": borne_inf, "a": haut, "taux": taux,
            "assiette_tranche": round(assiette), "impot_tranche": round(impot, 2),
        })
        total += impot
        if borne_sup is None:
            break
        borne_inf = borne_sup
    return total, detail


# ---------------------------------------------------------------------------
# 1. IUTS
# ---------------------------------------------------------------------------
def calculer_iuts(
    salaire_base: float,
    indemnite_logement: float = 0,
    indemnite_transport: float = 0,
    indemnite_fonction: float = 0,
    autres_primes_indemnites: float = 0,
    avantage_nature_logement: float = 0,
    avantage_nature_transport: float = 0,
    autres_avantages_nature: float = 0,
    retenue_retraite: float = 0,
    categorie: Optional[str] = None,
    nb_charges: int = 0,
) -> dict:
    """Calcule l'IUTS mensuel d'un salarié au Burkina Faso (CGI art. 105 à 113).

    Utiliser cet outil pour toute question chiffrée sur l'impôt sur salaire
    (IUTS). Tous les montants sont MENSUELS, en FCFA.

    Etapes appliquées :
      1. salaire brut = base + indemnités + primes + avantages en nature
         (champ « remuneration_totale ») ; le brut de référence des
         exonérations est ce montant moins la retenue retraite (champ
         « salaire_brut_art_106 ») ;
      2. exonérations partielles (art. 106-1) : logement min(20 % brut ; 75 000),
         fonction min(5 % brut ; 50 000), transport min(5 % brut ; 30 000) ;
      3. déduction de la retenue retraite, plafonnée à 8 % du salaire de base
         (art. 111) ;
      4. abattement forfaitaire de 25 % du salaire de base, ou 20 % pour les
         catégories P, A, B, 6, 1, 2 (art. 111) ;
      5. base arrondie à la centaine inférieure, barème progressif (art. 112) ;
      6. réduction pour charges de famille : 8 %, 10 %, 12 %, puis 14 % pour
         4 charges et plus (art. 113).

    Les indemnités, primes et avantages en nature sont à mentionner s'ils
    sont perçus : demander à l'utilisateur s'il en perçoit avant de calculer.

    Args:
        salaire_base: Salaire de base catégoriel mensuel, hors indemnités.
        indemnite_logement: Indemnité de logement mensuelle en espèces, si perçue.
        indemnite_transport: Indemnité de transport ou de déplacement, si perçue.
        indemnite_fonction: Indemnité de fonction au sens strict (frais
            inhérents à la fonction, prévus par un texte, un statut ou un
            contrat), si perçue.
        autres_primes_indemnites: Toutes les autres primes et indemnités
            (rendement, ancienneté, risque…), entièrement imposables, si perçues.
        avantage_nature_logement: Valeur du logement fourni en nature, si perçu.
        avantage_nature_transport: Valeur du transport fourni en nature, si perçu.
        autres_avantages_nature: Autres avantages en nature (eau, électricité,
            domesticité…), si perçus.
        retenue_retraite: Cotisation retraite salariale (CNSS ou CARFO) du mois.
        categorie: Catégorie du salarié (ex. "A", "B", "C", "1", "3"). Si
            l'utilisateur ne l'a pas indiquée, la lui demander avant d'appeler
            l'outil : elle fixe le taux d'abattement (20 % ou 25 %). S'il ne la
            connaît pas, laisser vide : l'abattement de 25 % s'applique.
        nb_charges: Nombre de charges de famille (enfants à charge, conjoint
            sans revenus).

    Returns:
        dict avec l'IUTS net, la base imposable, le détail des étapes et les
        barèmes cités (année + source).
    """
    t = _Traceur()
    montants = {
        "salaire_base": salaire_base, "indemnite_logement": indemnite_logement,
        "indemnite_transport": indemnite_transport, "indemnite_fonction": indemnite_fonction,
        "autres_primes_indemnites": autres_primes_indemnites,
        "avantage_nature_logement": avantage_nature_logement,
        "avantage_nature_transport": avantage_nature_transport,
        "autres_avantages_nature": autres_avantages_nature,
        "retenue_retraite": retenue_retraite,
    }
    for nom, val in montants.items():
        _verifier_positif(nom, val)
    if nb_charges < 0:
        raise ValueError("'nb_charges' doit être positif ou nul.")

    # 1. Rémunération totale et salaire brut au sens de l'art. 106
    remuneration_totale = sum(v for k, v in montants.items() if k != "retenue_retraite")
    salaire_brut_106 = remuneration_totale - retenue_retraite

    # 2. Exonérations partielles (art. 106-1), limite appliquée à la somme
    #    indemnité + avantage en nature de même objet
    p_log = t.v("iuts.exoneration_logement")
    p_fon = t.v("iuts.exoneration_fonction")
    p_tra = t.v("iuts.exoneration_transport")
    exo_logement = min(p_log["taux_salaire_brut"] * salaire_brut_106, p_log["plafond_mensuel"],
                       indemnite_logement + avantage_nature_logement)
    exo_fonction = min(p_fon["taux_salaire_brut"] * salaire_brut_106, p_fon["plafond_mensuel"],
                       indemnite_fonction)
    exo_transport = min(p_tra["taux_salaire_brut"] * salaire_brut_106, p_tra["plafond_mensuel"],
                        indemnite_transport + avantage_nature_transport)
    exo_logement, exo_fonction, exo_transport = (max(0.0, x) for x in
                                                 (exo_logement, exo_fonction, exo_transport))
    total_exonerations = exo_logement + exo_fonction + exo_transport

    # 3. Retenue retraite déductible (art. 111)
    plafond_retraite = t.v("iuts.plafond_deduction_retraite") * salaire_base
    retraite_deductible = min(retenue_retraite, plafond_retraite)
    if retenue_retraite > plafond_retraite:
        t.avertir(f"Retenue retraite ({round(retenue_retraite)} FCFA) supérieure à 8 % du "
                  f"salaire de base : seuls {round(plafond_retraite)} FCFA sont déduits (art. 111).")

    # 4. Abattement forfaitaire (art. 111)
    p_abat = t.v("iuts.abattement_frais_professionnels")
    cat = categorie.strip().upper() if categorie else None
    if cat in p_abat["categories_superieures"]:
        taux_abat = p_abat["taux_categories_superieures"]
    else:
        taux_abat = p_abat["taux_standard"]
        if cat is None:
            t.avertir("Catégorie non précisée : abattement standard de 25 % appliqué (art. 111). "
                      "Pour les catégories P, A, B ou 6, 1, 2, l'abattement est de 20 %.")
        else:
            t.avertir(f"Catégorie « {categorie} » absente de la liste des catégories "
                      f"supérieures ({', '.join(p_abat['categories_superieures'])}) : "
                      f"abattement standard de {round(taux_abat * 100)} % appliqué (art. 111). "
                      f"Vérifier la saisie si le salarié relève de l'une de ces catégories.")
    abattement = taux_abat * salaire_base

    # 5. Base imposable et barème progressif (art. 112)
    net_imposable = max(0.0, remuneration_totale - retraite_deductible
                        - abattement - total_exonerations)
    base_imposable = _arrondi_inferieur(net_imposable, t.v("iuts.arrondi_base_imposable"))
    iuts_brut, detail_tranches = _appliquer_tranches(base_imposable,
                                                     t.v("iuts.tranches_mensuelles"))

    # 6. Réduction pour charges de famille (art. 113)
    nb_max = t.v("iuts.nb_max_charges")
    charges_retenues = min(nb_charges, nb_max)
    if nb_charges > nb_max:
        t.avertir(f"{nb_charges} charges déclarées : la réduction est celle de "
                  f"{nb_max} charges et plus (art. 113).")
    taux_reduction = t.v("iuts.reduction_charges_famille")[charges_retenues]
    reduction = iuts_brut * taux_reduction
    iuts_net = iuts_brut - reduction

    return t.emballer(
        "calculer_iuts",
        resultat={
            "iuts_net_mensuel": int(round(iuts_net)),
            "iuts_brut_avant_charges": int(round(iuts_brut)),
            "base_imposable": base_imposable,
        },
        detail={
            "remuneration_totale": round(remuneration_totale),
            "salaire_brut_art_106": round(salaire_brut_106),
            "exoneration_logement": round(exo_logement),
            "exoneration_fonction": round(exo_fonction),
            "exoneration_transport": round(exo_transport),
            "retenue_retraite_deductible": round(retraite_deductible),
            "taux_abattement": taux_abat,
            "abattement_frais_professionnels": round(abattement),
            "net_imposable_avant_arrondi": round(net_imposable, 2),
            "tranches": detail_tranches,
            "charges_retenues": charges_retenues,
            "taux_reduction_charges": taux_reduction,
            "reduction_charges": round(reduction),
            "note_arrondi": NOTE_ARRONDI_IMPOT,
        },
    )


# ---------------------------------------------------------------------------
# 2. Cotisations sociales
# ---------------------------------------------------------------------------
def calculer_cotisations_sociales(
    salaire_base: float,
    regime: Literal["CNSS", "CARFO"] = "CNSS",
    prime_rendement: float = 0,
    indemnites: float = 0,
    avantages_nature: float = 0,
    inclure_part_patronale: bool = True,
    adherent_cga: bool = False,
    organisme_detachement: bool = False,
) -> dict:
    """Calcule les cotisations sociales mensuelles (part salariale et patronale).

    - Régime CNSS (salariés du privé, contractuels) : assurance vieillesse
      salariale de 5,5 % sur (salaire de base + prime de rendement +
      indemnités), assiette plafonnée à 800 000 FCFA par mois.
    - Régime CARFO (fonctionnaires) : retenue pour pension de 8 % du salaire
      indiciaire de carrière ; part patronale 12 % (14 % pour un organisme
      de détachement ou le détaché payeur) + 1,5 % risques professionnels,
      sans TPA (Etat exonéré).
    - Part patronale CNSS : 16 % sur l'assiette plafonnée, plus la taxe
      patronale et d'apprentissage (TPA, 3 %, CGI art. 229).

    Si un taux patronal n'est pas encore disponible dans la base, l'outil
    échoue avec un message explicite. Il faut alors le relancer avec
    inclure_part_patronale=False pour obtenir la part salariale seule.

    Args:
        salaire_base: Salaire de base (ou indiciaire pour la CARFO), mensuel.
        regime: "CNSS" ou "CARFO".
        prime_rendement: Prime de rendement mensuelle.
        indemnites: Somme des indemnités mensuelles en espèces.
        avantages_nature: Avantages en nature (entrent seulement dans la base TPA).
        inclure_part_patronale: True pour calculer aussi les charges employeur.
        adherent_cga: True si l'employeur adhère à un centre de gestion agréé
            (abattement de 20 % sur la base TPA, art. 228-2).
        organisme_detachement: CARFO seulement : True si la part patronale est
            payée par un organisme de détachement ou le détaché payeur.

    Returns:
        dict avec part salariale, part patronale (si demandée), détail et sources.
    """
    t = _Traceur()
    if organisme_detachement and regime.upper() != "CARFO":
        raise ValueError("'organisme_detachement' ne concerne que le régime CARFO.")
    for nom, val in (("salaire_base", salaire_base), ("prime_rendement", prime_rendement),
                     ("indemnites", indemnites), ("avantages_nature", avantages_nature)):
        _verifier_positif(nom, val)
    regime = regime.upper()
    if regime not in ("CNSS", "CARFO"):
        raise ValueError("'regime' doit valoir 'CNSS' ou 'CARFO'.")

    detail: dict = {"regime": regime}

    # Part salariale
    if regime == "CARFO":
        taux = t.v("social.carfo.taux_salarie")
        assiette = salaire_base
        part_salariale = taux * assiette
    else:
        taux = t.v("social.cnss.taux_salarie_vieillesse")
        plafond = t.v("social.cnss.plafond_assiette_mensuel")
        assiette_brute = salaire_base + prime_rendement + indemnites
        assiette = min(assiette_brute, plafond)
        part_salariale = taux * assiette
        if assiette_brute > plafond:
            t.avertir(f"Assiette CNSS plafonnée à {formater_nombre(plafond)} FCFA par mois "
                      f"(arrêté n° 2022-067) : la cotisation porte sur ce plafond, et non "
                      f"sur {formater_nombre(round(assiette_brute))} FCFA.")
    detail.update({"assiette_salariale": round(assiette), "taux_salarial": taux})

    resultat = {"part_salariale": int(round(part_salariale))}

    # Part patronale
    if inclure_part_patronale:
        try:
            lignes_patronales = {}
            if regime == "CARFO":
                cle = ("social.carfo.taux_employeur_detachement" if organisme_detachement
                       else "social.carfo.taux_employeur")
                taux_emp = t.v(cle)  # dict par branche
                for branche, tx in taux_emp.items():
                    lignes_patronales[f"carfo_{branche}"] = tx * salaire_base
                if not organisme_detachement:
                    t.avertir("Part patronale CARFO de l'employeur d'origine ; pour un "
                              "agent en détachement, relancer avec "
                              "organisme_detachement=True (taux majoré, décret "
                              "n° 2022-0855, art. 2).")
            else:
                taux_emp = t.v("social.cnss.taux_employeur")  # dict par branche
                plafond_assiette = t.v("social.cnss.plafond_assiette_mensuel")
                assiette_emp = min(salaire_base + prime_rendement + indemnites, plafond_assiette)
                for branche, tx in taux_emp.items():
                    lignes_patronales[f"cnss_{branche}"] = tx * assiette_emp
        except BaremeManquantError as e:
            raise BaremeManquantError(
                f"{e} La part salariale reste calculable : relancer avec "
                f"inclure_part_patronale=False."
            ) from e

        # TPA (CGI art. 227 à 229). L'employeur d'un agent CARFO est l'Etat,
        # une collectivité ou un EPA : exonéré (art. 227-2).
        if regime == "CARFO":
            t.avertir("Pas de TPA : l'Etat, les collectivités et les EPA en sont "
                      "exonérés (art. 227-2).")
        else:
            base_tpa = salaire_base + prime_rendement + indemnites + avantages_nature
            if adherent_cga:
                base_tpa *= (1 - t.v("fiscal.tpa.abattement_cga"))
            lignes_patronales["tpa"] = t.v("fiscal.tpa.taux") * base_tpa
            t.avertir("La TPA n'est pas due par l'Etat, les collectivités, les EPA, les "
                      "établissements privés d'enseignement et de santé, ni les associations "
                      "à but non lucratif (art. 227-2).")

        part_patronale = sum(lignes_patronales.values())
        resultat["part_patronale"] = int(round(part_patronale))
        detail["lignes_patronales"] = {k: round(v) for k, v in lignes_patronales.items()}

    return t.emballer("calculer_cotisations_sociales", resultat, detail)


# ---------------------------------------------------------------------------
# 3. Salaire net (chaîne brut → net)
# ---------------------------------------------------------------------------
def calculer_salaire_net(
    salaire_base: float,
    regime: Literal["CNSS", "CARFO"] = "CNSS",
    prime_rendement: float = 0,
    indemnite_logement: float = 0,
    indemnite_transport: float = 0,
    indemnite_fonction: float = 0,
    autres_primes_indemnites: float = 0,
    avantage_nature_logement: float = 0,
    avantage_nature_transport: float = 0,
    autres_avantages_nature: float = 0,
    categorie: Optional[str] = None,
    nb_charges: int = 0,
    inclure_cout_employeur: bool = False,
    adherent_cga: bool = False,
    organisme_detachement: bool = False,
) -> dict:
    """Calcule le salaire net mensuel à payer, du brut au net.

    Chaîne de calcul : brut en espèces → cotisation sociale salariale (CNSS
    ou CARFO) → IUTS (CGI art. 105 à 113) → net à payer. Les avantages en
    nature entrent dans l'assiette de l'IUTS mais ne sont pas versés.
    En option, calcule aussi le coût total employeur.

    Utiliser cet outil dès que l'utilisateur demande « combien touchera le
    salarié », un bulletin de paie simplifié ou un coût de recrutement.

    Args:
        salaire_base: Salaire de base catégoriel mensuel (FCFA).
        regime: "CNSS" (privé, contractuels) ou "CARFO" (fonctionnaires).
        prime_rendement: Prime de rendement mensuelle.
        indemnite_logement: Indemnité de logement en espèces.
        indemnite_transport: Indemnité de transport ou de déplacement.
        indemnite_fonction: Indemnité de fonction au sens strict (art. 106).
        autres_primes_indemnites: Autres primes et indemnités imposables.
        avantage_nature_logement: Logement fourni en nature (valeur).
        avantage_nature_transport: Transport fourni en nature (valeur).
        autres_avantages_nature: Autres avantages en nature.
        categorie: Catégorie du salarié ("A", "B", "C", "1"…), si connue.
        nb_charges: Nombre de charges de famille.
        inclure_cout_employeur: True pour ajouter le coût employeur.
        adherent_cga: Employeur adhérent d'un centre de gestion agréé.
        organisme_detachement: CARFO seulement : agent en détachement dont la
            part patronale est payée par l'organisme d'accueil.

    Returns:
        dict avec brut, cotisation salariale, IUTS, net à payer, (coût
        employeur), détail et sources.
    """
    t = _Traceur()
    indemnites_especes = (indemnite_logement + indemnite_transport
                          + indemnite_fonction + autres_primes_indemnites)
    avantages = avantage_nature_logement + avantage_nature_transport + autres_avantages_nature
    brut_especes = salaire_base + prime_rendement + indemnites_especes

    cot = calculer_cotisations_sociales(
        salaire_base=salaire_base, regime=regime, prime_rendement=prime_rendement,
        indemnites=indemnites_especes, avantages_nature=avantages,
        inclure_part_patronale=inclure_cout_employeur, adherent_cga=adherent_cga,
        organisme_detachement=organisme_detachement,
    )
    t.absorber(cot)
    cotisation_salariale = cot["resultat"]["part_salariale"]

    iuts = calculer_iuts(
        salaire_base=salaire_base,
        indemnite_logement=indemnite_logement,
        indemnite_transport=indemnite_transport,
        indemnite_fonction=indemnite_fonction,
        autres_primes_indemnites=autres_primes_indemnites + prime_rendement,
        avantage_nature_logement=avantage_nature_logement,
        avantage_nature_transport=avantage_nature_transport,
        autres_avantages_nature=autres_avantages_nature,
        retenue_retraite=cotisation_salariale,
        categorie=categorie,
        nb_charges=nb_charges,
    )
    t.absorber(iuts)
    montant_iuts = iuts["resultat"]["iuts_net_mensuel"]

    net = brut_especes - cotisation_salariale - montant_iuts
    resultat = {
        "salaire_brut_especes": int(round(brut_especes)),
        "cotisation_sociale_salariale": cotisation_salariale,
        "iuts": montant_iuts,
        "salaire_net_a_payer": int(round(net)),
    }
    if inclure_cout_employeur:
        resultat["charges_patronales"] = cot["resultat"]["part_patronale"]
        resultat["cout_total_employeur"] = int(round(
            brut_especes + avantages + cot["resultat"]["part_patronale"]))

    return t.emballer("calculer_salaire_net", resultat,
                      {"cotisations": cot["detail"], "iuts": iuts["detail"],
                       "avantages_nature_non_verses": round(avantages)})


# ---------------------------------------------------------------------------
# 4. TVA
# ---------------------------------------------------------------------------
def calculer_tva(
    montant: float,
    sens: Literal["HT_vers_TTC", "TTC_vers_HT"] = "HT_vers_TTC",
    taux: Literal["normal", "reduit"] = "normal",
) -> dict:
    """Convertit un montant HT en TTC ou TTC en HT et calcule la TVA (CGI art. 317).

    Taux normal : 18 %. Taux réduit : 10 %, réservé à l'hébergement et à la
    restauration par des établissements agréés, et au transport aérien
    national. La TVA est arrondie au franc inférieur.

    Args:
        montant: Montant de départ en FCFA.
        sens: "HT_vers_TTC" si le montant fourni est HT, "TTC_vers_HT" s'il est TTC.
        taux: "normal" (18 %) ou "reduit" (10 %).

    Returns:
        dict avec montant HT, TVA et TTC, plus les sources.
    """
    t = _Traceur()
    _verifier_positif("montant", montant)
    tx = t.v("tva.taux_normal" if taux == "normal" else "tva.taux_reduit")
    pas = t.v("tva.arrondi")
    if taux == "reduit":
        t.avertir("Taux réduit de 10 % : uniquement pour l'hébergement et la restauration "
                  "d'établissements agréés et pour le transport aérien national (art. 317).")

    if sens == "HT_vers_TTC":
        ht = montant
        tva = _arrondi_inferieur(ht * tx, pas)
        ttc = ht + tva
    elif sens == "TTC_vers_HT":
        ttc = montant
        tva = _arrondi_inferieur(ttc * tx / (1 + tx), pas)
        ht = ttc - tva
    else:
        raise ValueError("'sens' doit valoir 'HT_vers_TTC' ou 'TTC_vers_HT'.")

    return t.emballer(
        "calculer_tva",
        {"montant_ht": int(round(ht)), "tva": int(tva), "montant_ttc": int(round(ttc)), "taux": tx},
        {"rappel": "Seuls les assujettis du régime du réel normal facturent la TVA "
                   "(art. 300 et 307-1-a). Vérifier les exonérations des art. 307 et 308."},
    )


# ---------------------------------------------------------------------------
# 5. Impôt sur les bénéfices (IS ou IBICA) et MFP
# ---------------------------------------------------------------------------
def calculer_impot_societe(
    benefice_imposable: float,
    chiffre_affaires_ht: float,
    regime: Literal["RNI", "RSI"] = "RNI",
    forme: Literal["societe", "entreprise_individuelle"] = "societe",
    adherent_cga: bool = False,
    premier_exercice: bool = False,
    inclure_contribution_speciale: bool = True,
) -> dict:
    """Calcule l'impôt annuel sur les bénéfices et le minimum forfaitaire (MFP).

    - Société : IS de 27,5 % du bénéfice arrondi au millier inférieur (art. 87).
    - Entreprise individuelle : IBICA progressif 10 %, 20 %, 27,5 % (art. 13).
    - MFP : 0,5 % du CA HT arrondi aux 100 000 inférieurs, avec un minimum de
      1 000 000 (RNI) ou 300 000 (RSI) (art. 24 et 89). Il est dû si l'impôt
      sur les bénéfices est inférieur (art. 16 et 88).
    - CGA : réduction de 50 % du MFP. Réduction de 30 % de l'IBICA (art. 14),
      et de l'IS pour les adhérents au RSI (art. 196).
    - Nouvelle entreprise : pas de MFP la première année (art. 27 et 90).
    - Société : acomptes de l'année suivante = 3 × 25 % de l'impôt dû (art. 91).
    - Contribution spéciale sur le bénéfice : 2 % du bénéfice après impôt
      (loi n° 009-2023, LF 2024 art. 50), en plus de l'impôt dû.
    - CA HT inférieur à 15 millions : utiliser plutôt calculer_cme.

    Args:
        benefice_imposable: Bénéfice fiscal annuel (négatif en cas de déficit).
        chiffre_affaires_ht: Chiffre d'affaires annuel hors taxes.
        regime: "RNI" (réel normal) ou "RSI" (réel simplifié).
        forme: "societe" (IS) ou "entreprise_individuelle" (IBICA).
        adherent_cga: Adhérent d'un centre de gestion agréé.
        premier_exercice: True s'il s'agit du premier exercice d'exploitation.
        inclure_contribution_speciale: False pour ne pas calculer la
            contribution spéciale sur le bénéfice.

    Returns:
        dict avec l'impôt sur les bénéfices, le MFP, l'impôt dû, les acomptes,
        la contribution spéciale, le détail et les sources.
    """
    t = _Traceur()
    _verifier_positif("chiffre_affaires_ht", chiffre_affaires_ht)

    # Cohérence régime / chiffre d'affaires (art. 527, 529, 533)
    seuils = t.v("regimes.seuils_ca_ht")
    if chiffre_affaires_ht < seuils["RSI_min"]:
        t.avertir("CA inférieur à 15 000 000 FCFA : l'entreprise relève en principe de la "
                  "contribution des micro-entreprises (art. 533, outil calculer_cme), et non "
                  "de l'IS ou de l'IBICA. Le calcul ci-dessous n'est valable qu'en cas "
                  "d'option pour le réel (art. 535).")
    elif regime == "RSI" and chiffre_affaires_ht >= seuils["RNI_min"]:
        t.avertir("CA ≥ 50 000 000 FCFA : l'entreprise relève du réel normal (art. 527).")
    elif regime == "RNI" and chiffre_affaires_ht < seuils["RNI_min"]:
        t.avertir("CA < 50 000 000 FCFA : régime du réel simplifié, sauf option pour le "
                  "RNI (art. 529 et 530).")

    detail: dict = {}
    base = max(0.0, benefice_imposable)

    # Impôt sur les bénéfices
    if forme == "societe":
        base_arr = _arrondi_inferieur(base, t.v("is.arrondi_base"))
        impot_benef = base_arr * t.v("is.taux")
        if adherent_cga and regime == "RSI":
            reduction = impot_benef * t.v("ibica.reduction_cga")
            impot_benef -= reduction
            detail["reduction_cga"] = round(reduction)
    elif forme == "entreprise_individuelle":
        base_arr = _arrondi_inferieur(base, t.v("ibica.arrondi_base"))
        impot_benef, detail["tranches"] = _appliquer_tranches(base_arr, t.v("ibica.tranches"))
        if adherent_cga:
            reduction = impot_benef * t.v("ibica.reduction_cga")
            impot_benef -= reduction
            detail["reduction_cga"] = round(reduction)
    else:
        raise ValueError("'forme' doit valoir 'societe' ou 'entreprise_individuelle'.")
    detail["benefice_arrondi"] = base_arr
    if benefice_imposable < 0:
        detail["deficit_reportable"] = round(-benefice_imposable)
        t.avertir("Déficit reportable sur les 5 exercices suivants (art. 83).")

    # Minimum forfaitaire de perception
    if premier_exercice and t.v("mfp.exoneration_premier_exercice"):
        mfp = 0.0
        detail["mfp_calcul"] = "Exonéré : premier exercice (art. 27 et 90)."
    else:
        ca_arr = _arrondi_inferieur(chiffre_affaires_ht, t.v("mfp.arrondi_ca"))
        mfp_proportionnel = ca_arr * t.v("mfp.taux")
        minimum = t.v("mfp.minimum")[regime]
        mfp = max(mfp_proportionnel, minimum)
        etapes = (f"max({formater_nombre(t.v('mfp.taux') * 100, 1)} % × "
                  f"{formater_nombre(ca_arr)} = "
                  f"{formater_nombre(round(mfp_proportionnel))} ; minimum {regime} "
                  f"{formater_nombre(minimum)}) = {formater_nombre(round(mfp))}")
        if adherent_cga:
            detail["mfp_avant_reduction_cga"] = round(mfp)
            reduction_mfp = t.v("mfp.reduction_cga")
            mfp *= (1 - reduction_mfp)
            etapes += (f", puis réduction CGA de {round(reduction_mfp * 100)} % "
                       f"= {formater_nombre(round(mfp))}")
        detail.update({"ca_arrondi": ca_arr, "mfp_proportionnel": round(mfp_proportionnel),
                       "mfp_minimum_regime": minimum, "mfp_calcul": etapes})

    impot_du = max(impot_benef, mfp)
    detail["impot_retenu"] = ("impôt sur les bénéfices" if impot_benef >= mfp
                              else "MFP (supérieur à l'impôt sur les bénéfices)")

    resultat = {
        "impot_sur_benefices": int(round(impot_benef)),
        "mfp": int(round(mfp)),
        "impot_du": int(round(impot_du)),
        "taux_effectif_sur_benefice": (round(impot_du / benefice_imposable, 4)
                                       if benefice_imposable > 0 else None),
    }
    if forme == "societe":
        p_ac = t.v("is.acomptes")
        acompte = impot_du * p_ac["base_pct_impot_reference"] / p_ac["nombre"]
        resultat["acomptes_exercice_suivant"] = [
            {"echeance": e, "montant": int(round(acompte))} for e in p_ac["echeances"]]
        t.avertir("Les acomptes sont calculés sur l'impôt dû de l'exercice (art. 91). "
                  "Les retenues et prélèvements subis s'imputent dessus (art. 203 et 209).")

    # Contribution spéciale sur le bénéfice après impôt (loi n° 009-2023)
    if inclure_contribution_speciale:
        benefice_apres_impot = max(0.0, benefice_imposable - impot_du)
        csb = benefice_apres_impot * t.v("csb.taux")
        detail["benefice_apres_impot_estime"] = round(benefice_apres_impot)
        resultat["contribution_speciale_benefice"] = int(round(csb))
        resultat["total_impots_sur_benefice"] = int(round(impot_du + csb))
        t.avertir("Contribution spéciale estimée sur (bénéfice fiscal − impôt dû) ; la base "
                  "légale est le bénéfice COMPTABLE net après impôt, qui peut différer. "
                  "Elle n'est pas déductible de l'impôt sur les bénéfices.")

    return t.emballer("calculer_impot_societe", resultat, detail)


# ---------------------------------------------------------------------------
# 6. Amortissement
# ---------------------------------------------------------------------------
def calculer_amortissement(
    valeur_origine: float,
    duree_annees: int,
    methode: Literal["lineaire", "degressif"] = "lineaire",
    date_mise_en_service: Optional[str] = None,
    bien_neuf: bool = True,
) -> dict:
    """Construit le plan d'amortissement fiscal d'une immobilisation.

    - Moins de 100 000 FCFA : déductible en charges l'année d'acquisition
      (art. 75-3), pas de plan.
    - Linéaire : taux = 1 / durée, prorata à partir de la mise en service
      jusqu'au 31/12 (art. 75-5).
    - Dégressif (art. 78) : biens neufs, durée ≥ 3 ans, liste limitative.
      Coefficient 1,5 (3-4 ans), 2 (5-6 ans), 2,5 (plus de 6 ans). Départ au
      1er jour du mois d'acquisition. Bascule sur le linéaire quand l'annuité
      dégressive devient inférieure à VNC / années restantes.
    L'exercice est clos au 31 décembre (art. 49).

    La durée d'utilisation doit être fournie : le CGI ne fixe pas de durées
    par catégorie de bien (art. 75-1 renvoie aux usages de la profession).

    Args:
        valeur_origine: Coût d'acquisition HT en FCFA.
        duree_annees: Durée d'utilisation en années (entier ≥ 1).
        methode: "lineaire" ou "degressif".
        date_mise_en_service: Date au format AAAA-MM-JJ (mise en service pour
            le linéaire, acquisition pour le dégressif).
        bien_neuf: False si le bien était usagé à l'acquisition.

    Returns:
        dict avec le tableau d'amortissement (exercice, base, taux, annuité,
        cumul, VNC), le détail et les sources. « visuels » contient les
        marqueurs d'un tableau et d'une courbe de VNC DÉJÀ PRÊTS : les insérer
        tels quels, sans appeler d'autre outil de visualisation.
    """
    t = _Traceur()
    _verifier_positif("valeur_origine", valeur_origine)
    if not isinstance(duree_annees, int) or duree_annees < 1:
        raise ValueError("'duree_annees' doit être un entier ≥ 1.")

    seuil = t.v("amort.seuil_charge_directe")
    if valeur_origine < seuil:
        return t.emballer(
            "calculer_amortissement",
            {"traitement": "charge_deductible", "montant_deductible": int(round(valeur_origine))},
            {"explication": f"Valeur inférieure à {seuil} FCFA : déductible en charges "
                            f"l'année d'acquisition (art. 75-3)."},
        )

    d: Optional[date] = None
    if date_mise_en_service:
        try:
            d = date.fromisoformat(date_mise_en_service)
        except ValueError as e:
            raise ValueError("'date_mise_en_service' doit être au format AAAA-MM-JJ.") from e
    else:
        t.avertir("Date non fournie : première annuité calculée sur une année entière. "
                  "Le CGI prévoit un prorata (art. 75-5 et 78-3).")

    lignes: list[dict] = []
    vnc, cumul = float(valeur_origine), 0.0

    def _ajouter(idx: int, taux: float, annuite: float, mode: str) -> None:
        nonlocal vnc, cumul
        base = vnc
        cumul += annuite
        vnc -= annuite
        lignes.append({
            "exercice": (d.year + idx) if d else f"Année {idx + 1}",
            "vnc_debut": round(base), "taux": round(taux, 4),
            "annuite": round(annuite), "cumul": round(cumul),
            "vnc_fin": round(max(vnc, 0)), "mode": mode,
        })

    detail: dict = {"methode": methode}

    if methode == "lineaire":
        taux = 1 / duree_annees
        annuite_pleine = valeur_origine * taux
        if d:
            jours = (date(d.year, 12, 31) - d).days + 1
            prorata = jours / (366 if calendar.isleap(d.year) else 365)
            t.avertir("Prorata calculé en jours calendaires : l'art. 75-5 impose un prorata "
                      "sans préciser la base de décompte.")
        else:
            prorata = 1.0
        idx = 0
        while vnc > 0.5:
            a = min(annuite_pleine * (prorata if idx == 0 else 1), vnc)
            _ajouter(idx, taux, a, "linéaire")
            idx += 1
        detail.update({"taux_lineaire": round(taux, 4), "prorata_premier_exercice": round(prorata, 4)})

    elif methode == "degressif":
        if not bien_neuf:
            raise ValueError("Les biens usagés à l'acquisition sont exclus du dégressif (art. 78-1).")
        duree_min = t.v("amort.duree_min_degressif")
        if duree_annees < duree_min:
            raise ValueError(f"Dégressif impossible : durée inférieure à {duree_min} ans (art. 78-1).")
        coef = next(c for dmin, dmax, c in t.v("amort.coefficients_degressif")
                    if duree_annees >= dmin and (dmax is None or duree_annees <= dmax))
        t.v("amort.biens_eligibles_degressif")
        t.avertir("Vérifier que le bien figure dans la liste limitative de l'art. 78-1. "
                  "Un tableau spécial est à joindre à la déclaration de résultats (art. 78-5).")
        taux_deg = coef / duree_annees
        prorata = (12 - d.month + 1) / 12 if d else 1.0
        bascule, annuite_bascule = False, 0.0
        for idx in range(duree_annees):
            restantes = duree_annees - idx
            if idx == duree_annees - 1:
                _ajouter(idx, 1.0, vnc, "solde")
            elif bascule:
                _ajouter(idx, 1 / restantes, annuite_bascule, "linéaire (bascule)")
            else:
                a_deg = vnc * taux_deg * (prorata if idx == 0 else 1)
                a_lin = vnc / restantes
                if idx > 0 and a_deg < a_lin:
                    bascule, annuite_bascule = True, a_lin
                    _ajouter(idx, 1 / restantes, a_lin, "linéaire (bascule)")
                else:
                    _ajouter(idx, taux_deg, a_deg, "dégressif")
        detail.update({"coefficient": coef, "taux_degressif": round(taux_deg, 4),
                       "prorata_premier_exercice_mois": round(prorata, 4)})
    else:
        raise ValueError("'methode' doit valoir 'lineaire' ou 'degressif'.")

    def _visuels_amortissement() -> dict:
        titre = (f"Plan d'amortissement {methode} : {formater_nombre(valeur_origine)} FCFA "
                 f"sur {duree_annees} ans")
        tableau = tableau_formate(
            titre,
            ["Exercice", "VNC début", "Taux", "Annuité", "Cumul", "VNC fin", "Mode"],
            [[str(l["exercice"]), l["vnc_debut"], f"{formater_nombre(l['taux'] * 100, 2)} %",
              l["annuite"], l["cumul"], l["vnc_fin"], l["mode"]] for l in lignes],
            colonnes_montants=[1, 3, 4, 5],
            source_donnees=t.source_courte(),
        )
        courbe = graphique_courbe(
            "Valeur nette comptable",
            ["Origine"] + [str(l["exercice"]) for l in lignes],
            ["VNC en fin d'exercice"],
            [[round(valeur_origine)] + [l["vnc_fin"] for l in lignes]],
            titre_axe_x="Exercice",
            source_donnees=t.source_courte(),
        )
        return {"tableau": tableau["marqueur"], "graphique": courbe["marqueur"]}

    return t.emballer(
        "calculer_amortissement",
        {"tableau": lignes, "total_amorti": int(round(cumul)), "nombre_exercices": len(lignes)},
        detail,
        visuels=t.visuels(_visuels_amortissement),
    )


# ---------------------------------------------------------------------------
# 7. Echéancier de crédit
# ---------------------------------------------------------------------------
_PERIODES_PAR_AN = {"mensuelle": 12, "trimestrielle": 4, "semestrielle": 2, "annuelle": 1}
_LIBELLES_PERIODE = {"mensuelle": "Mois", "trimestrielle": "Trimestre",
                     "semestrielle": "Semestre", "annuelle": "Année"}


def calculer_echeancier_credit(
    montant: float,
    taux_annuel_pct: float,
    duree_mois: int,
    mode: Literal["annuites_constantes", "amortissement_constant"] = "annuites_constantes",
    periodicite: Literal["mensuelle", "trimestrielle", "semestrielle", "annuelle"] = "mensuelle",
    appliquer_taf: bool = True,
    frais_dossier: float = 0,
) -> dict:
    """Construit le tableau d'amortissement d'un prêt bancaire.

    - Annuités constantes : échéance hors taxe fixe.
    - Amortissement constant : capital remboursé fixe, intérêts dégressifs.
    - Taux périodique = taux annuel / nombre de périodes (taux proportionnel).
    - TAF de 17 % sur les intérêts et les frais (CGI art. 392-5 et 392-7),
      ajoutée par défaut. Mettre appliquer_taf=False pour les crédits
      exonérés (art. 392-4 : premier logement ≤ 15 M HT, crédits agricoles
      de masse, SFD, Etat…).

    Args:
        montant: Capital emprunté en FCFA.
        taux_annuel_pct: Taux nominal annuel EN POURCENTAGE (ex. 9 pour 9 %).
        duree_mois: Durée totale en mois (multiple de la périodicité).
        mode: "annuites_constantes" ou "amortissement_constant".
        periodicite: "mensuelle", "trimestrielle", "semestrielle" ou "annuelle".
        appliquer_taf: True pour ajouter la TAF aux intérêts et aux frais.
        frais_dossier: Frais de dossier bancaires HT (facultatif).

    Returns:
        dict avec le tableau par période (intérêts, TAF, capital, échéance,
        capital restant), les totaux (coût du crédit) et les sources.
        « visuels » contient les marqueurs d'un tableau d'échéancier et d'une
        courbe du capital restant dû DÉJÀ PRÊTS : les insérer tels quels, sans
        appeler d'autre outil de visualisation.
    """
    t = _Traceur()
    _verifier_positif("montant", montant)
    _verifier_positif("frais_dossier", frais_dossier)
    if not 0 <= taux_annuel_pct <= 100:
        raise ValueError("'taux_annuel_pct' doit être en pourcentage entre 0 et 100 (ex. 9 pour 9 %).")
    if periodicite not in _PERIODES_PAR_AN:
        raise ValueError(f"'periodicite' doit être l'une de : {list(_PERIODES_PAR_AN)}.")
    ppa = _PERIODES_PAR_AN[periodicite]
    mois_par_periode = 12 // ppa
    if duree_mois < 1 or duree_mois % mois_par_periode:
        raise ValueError(f"'duree_mois' doit être un multiple de {mois_par_periode} "
                         f"pour une périodicité {periodicite}.")
    n = duree_mois // mois_par_periode
    i = taux_annuel_pct / 100 / ppa
    taux_taf = t.v("credit.taf_taux") if appliquer_taf else 0.0

    # Vérification facultative du taux d'usure (barème éventuellement absent)
    try:
        usure = t.v("credit.taux_usure")
        if taux_annuel_pct > usure * 100:
            t.avertir(f"Taux supérieur au taux d'usure ({usure * 100:.2f} %).")
    except BaremeManquantError:
        t.avertir("Taux d'usure non vérifié : barème absent de la base documentaire.")

    if mode == "annuites_constantes":
        echeance_ht = montant / n if i == 0 else montant * i / (1 - (1 + i) ** -n)
    elif mode != "amortissement_constant":
        raise ValueError("'mode' doit valoir 'annuites_constantes' ou 'amortissement_constant'.")

    crd = float(montant)
    lignes, tot_int, tot_taf = [], 0.0, 0.0
    for k in range(1, n + 1):
        interet = crd * i
        capital = (echeance_ht - interet) if mode == "annuites_constantes" else montant / n
        if k == n:
            capital = crd  # solde exact à la dernière échéance
        taf = interet * taux_taf
        crd_debut = crd
        crd -= capital
        tot_int += interet
        tot_taf += taf
        lignes.append({
            "periode": k, "capital_debut": round(crd_debut), "interets": round(interet),
            "taf": round(taf), "capital_rembourse": round(capital),
            "echeance_ttc": round(capital + interet + taf), "capital_restant": round(max(crd, 0)),
        })

    taf_frais = frais_dossier * taux_taf
    cout_total = tot_int + tot_taf + frais_dossier + taf_frais
    if appliquer_taf:
        t.avertir("TAF de 17 % ajoutée aux intérêts (art. 392-5 et 392-7). Vérifier les "
                  "exonérations de l'art. 392-4 (premier logement, crédits agricoles…).")

    def _visuels_credit() -> dict:
        libelle = _LIBELLES_PERIODE[periodicite]
        titre = (f"Échéancier : {formater_nombre(montant)} FCFA à "
                 f"{formater_nombre(taux_annuel_pct)} % sur {duree_mois} mois")
        colonnes = [libelle, "Capital début", "Intérêts", "TAF", "Capital remboursé",
                    "Échéance TTC", "Capital restant"]
        cles = ["periode", "capital_debut", "interets", "taf", "capital_rembourse",
                "echeance_ttc", "capital_restant"]
        if not appliquer_taf:
            colonnes.pop(3)
            cles.pop(3)
        tableau = tableau_formate(
            titre, colonnes, [[l[c] for c in cles] for l in lignes],
            colonnes_montants=list(range(1, len(colonnes))),
            source_donnees=t.source_courte(),
        )
        # Courbe du capital restant dû ; au-delà de MAX_POINTS périodes, un
        # point par année (fin de chaque année).
        points = [(libelle[:1] + str(l["periode"]), l["capital_restant"]) for l in lignes]
        if len(points) + 1 > MAX_POINTS:
            points = [(f"Année {k + 1}", l["capital_restant"])
                      for k, l in enumerate(lignes[ppa - 1::ppa])]
        courbe = graphique_courbe(
            "Capital restant dû",
            ["Début"] + [e for e, _ in points],
            ["Capital restant dû"],
            [[round(montant)] + [v for _, v in points]],
            titre_axe_x=libelle,
            source_donnees=t.source_courte(),
        )
        return {"tableau": tableau["marqueur"], "graphique": courbe["marqueur"]}

    return t.emballer(
        "calculer_echeancier_credit",
        {
            "echeance_premiere_periode": lignes[0]["echeance_ttc"],
            "total_interets": int(round(tot_int)),
            "total_taf": int(round(tot_taf + taf_frais)),
            "frais_dossier": int(round(frais_dossier)),
            "cout_total_credit": int(round(cout_total)),
            "total_rembourse": int(round(montant + cout_total)),
            "tableau": lignes,
        },
        {"nombre_periodes": n, "taux_periodique": round(i, 6),
         "note_taux": "Taux proportionnel (taux annuel / périodes) ; le TEG n'est pas calculé."},
        visuels=t.visuels(_visuels_credit),
    )


# ---------------------------------------------------------------------------
# 8. Contribution des micro-entreprises (CME)
# ---------------------------------------------------------------------------
def _normaliser_localite(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return "".join(c for c in sans_accents.lower() if c.isalnum())


def calculer_cme(
    chiffre_affaires: float,
    zone_ou_localite: str = "",
    forme: Literal["personne_physique", "personne_morale"] = "personne_physique",
    ambulant: Optional[Literal["vehicule_automobile", "engin_deux_ou_trois_roues",
                               "velo", "autre_moyen", "a_pied"]] = None,
    nombre_engins: int = 1,
    profession_liberale: bool = False,
) -> dict:
    """Calcule la contribution des micro-entreprises (CME), impôt annuel des
    petites entreprises dont le chiffre d'affaires est inférieur à 15 millions
    (CGI art. 533 à 540).

    - Personnes physiques : CME-régime du forfait si CA < 5 millions, sinon
      CME-régime déclaratif. Personnes morales : régime déclaratif.
    - Montant annuel fixe selon la classe de chiffre d'affaires (8 classes)
      et la zone : A = Ouagadougou, Bobo-Dioulasso ; B = Banfora, Dédougou,
      Fada N'gourma, Gaoua, Kaya, Koudougou, Koupéla, Ouahigouya, Pô,
      Tenkodogo, Manga, Ziniaré, Dori, Pouytenga ; C = autres chefs-lieux de
      provinces et communes urbaines ; D = autres localités (art. 536).
    - Activités ambulantes : tarif selon le moyen de déplacement (art. 538).
    - La CME remplace tous les impôts de l'année pour l'activité (art. 535).
      Elle ne s'applique pas aux professions libérales (art. 534).

    Args:
        chiffre_affaires: Chiffre d'affaires (ou recette) annuel en FCFA.
        zone_ou_localite: Zone "A", "B", "C" ou "D", ou nom de la ville
            (reconnu automatiquement pour les zones A et B). Inutile pour un
            ambulant.
        forme: "personne_physique" ou "personne_morale".
        ambulant: Moyen de déplacement pour une activité ambulante, sinon vide.
        nombre_engins: Nombre de véhicules ou engins (activité ambulante).
        profession_liberale: True pour une profession libérale (exclue).

    Returns:
        dict avec le régime, la classe, la zone, le montant annuel et le
        montant de chaque quart, le détail et les sources.
    """
    t = _Traceur()
    _verifier_positif("chiffre_affaires", chiffre_affaires)
    if profession_liberale:
        raise ValueError("Les professions libérales ne relèvent pas de la CME (art. 534) : "
                         "elles sont imposées au régime réel (IBNC ou IS).")
    seuils = t.v("cme.seuils")
    if chiffre_affaires >= seuils["cme_max"]:
        raise ValueError("Chiffre d'affaires d'au moins 15 000 000 FCFA : l'entreprise relève "
                         "du réel simplifié (art. 529). Utiliser calculer_impot_societe.")

    regime = ("CME-régime du forfait"
              if forme == "personne_physique" and chiffre_affaires < seuils["forfait_max"]
              else "CME-régime déclaratif")
    detail: dict = {"regime": regime}

    if ambulant:
        tarifs = t.v("cme.ambulants")
        if nombre_engins < 1:
            raise ValueError("'nombre_engins' doit être au moins 1.")
        montant = tarifs[ambulant] * nombre_engins
        detail.update({"activite": "ambulante", "tarif_unitaire": tarifs[ambulant],
                       "nombre_engins": nombre_engins})
        classe, zone = None, None
    else:
        zone = _zone_cme(t, zone_ou_localite)
        classe = next(c for borne, incluse, c in t.v("cme.classes")
                      if chiffre_affaires < borne or (incluse and chiffre_affaires == borne))
        montant = t.v("cme.tarifs")[zone][classe]
        detail.update({"activite": "à demeure", "zone": zone, "classe": classe})

    t.avertir("La CME est représentative de tous les impôts dus au titre de l'année pour "
              "l'activité (art. 535). Option possible pour le réel simplifié avant le "
              "1er février, irrévocable 3 ans (art. 535).")
    if regime == "CME-régime déclaratif":
        t.avertir("Déclaration à déposer au plus tard le 31 mars (art. 539).")

    return t.emballer("calculer_cme", {
        "regime": regime,
        "zone": zone,
        "classe": classe,
        "cme_annuelle": int(montant),
        "paiement_par_quart": int(round(montant / 4)),
    }, {**detail, "echeances_quarts": "10 premiers jours d'avril, juillet, octobre et "
                                      "janvier (art. 537-3)"})


def _zone_cme(t: _Traceur, zone_ou_localite: str) -> str:
    saisie = (zone_ou_localite or "").strip()
    if saisie.upper() in ("A", "B", "C", "D"):
        return saisie.upper()
    cle = _normaliser_localite(saisie)
    if cle:
        for zone, villes in t.v("cme.zones").items():
            if cle in {_normaliser_localite(v) for v in villes}:
                return zone
    raise ValueError(f"Zone CME non déterminée pour « {saisie} ». Préciser la zone : C pour "
                     "un autre chef-lieu de province ou une autre commune urbaine, D pour "
                     "une autre localité (art. 536).")


# ---------------------------------------------------------------------------
# 9. Contribution des patentes
# ---------------------------------------------------------------------------
def calculer_patente(
    chiffre_affaires_ht: float,
    valeur_locative_annuelle: float,
    profession_liberale: bool = False,
) -> dict:
    """Calcule la contribution des patentes annuelle (CGI art. 237 à 241).

    - Droit fixe selon le chiffre d'affaires HT de l'exercice précédent
      (prévisionnel pour une entreprise nouvelle) : tableau A (cas général)
      ou tableau B (professions libérales) de l'art. 239.
    - Droit proportionnel : 8 % de la valeur locative annuelle des locaux
      professionnels, sans pouvoir être inférieur au cinquième du droit fixe
      (art. 240 et 241).
    - Non gérés : tableau C (grossistes en boissons locales, stations-service,
      distributeurs de recharges, etc.), droit fixe par véhicule des
      transporteurs, prorata temporis (art. 236).

    Args:
        chiffre_affaires_ht: Chiffre d'affaires HT annuel en FCFA.
        valeur_locative_annuelle: Valeur locative annuelle des locaux
            professionnels (0 si aucun local).
        profession_liberale: True pour appliquer le tableau B.

    Returns:
        dict avec le droit fixe, le droit proportionnel, la patente totale, le
        détail et les sources.
    """
    t = _Traceur()
    _verifier_positif("chiffre_affaires_ht", chiffre_affaires_ht)
    _verifier_positif("valeur_locative_annuelle", valeur_locative_annuelle)

    tableau = t.v("patente.tableau_b" if profession_liberale else "patente.tableau_a")
    tranche = next(((plafond, d) for plafond, d in tableau["tranches"]
                    if chiffre_affaires_ht <= plafond), None)
    if tranche:
        droit_fixe = tranche[1]
        if tranche[0] in tableau.get("tranches_a_confirmer", []):
            t.avertir(f"Droit fixe de cette classe imprimé de façon ambiguë dans le CGI 2025 : "
                      f"{formater_nombre(droit_fixe)} F retenu, à confirmer auprès du service "
                      f"des impôts.")
    else:
        dernier_plafond, dernier_droit = tableau["tranches"][-1]
        sup = tableau["supplement"]
        nb = math.ceil((chiffre_affaires_ht - dernier_plafond) / sup["tranche"])
        droit_fixe = dernier_droit + nb * sup["par_tranche"]

    p = t.v("patente.droit_proportionnel")
    proportionnel_brut = valeur_locative_annuelle * p["taux"]
    minimum = droit_fixe * p["minimum_fraction_droit_fixe"]
    droit_proportionnel = max(proportionnel_brut, minimum)

    if chiffre_affaires_ht < t.v("cme.seuils")["cme_max"] and not profession_liberale:
        t.avertir("CA inférieur à 15 000 000 FCFA : si l'entreprise relève de la CME, "
                  "celle-ci est représentative de tous les impôts de l'année (art. 535). "
                  "Vérifier le régime avant de retenir la patente.")
    t.avertir("Cas non couverts : activités du tableau C, droit fixe par véhicule des "
              "transporteurs, prorata temporis en cas de début ou de fin d'activité (art. 236).")

    return t.emballer("calculer_patente", {
        "droit_fixe": int(droit_fixe),
        "droit_proportionnel": int(round(droit_proportionnel)),
        "patente_totale": int(round(droit_fixe + droit_proportionnel)),
    }, {
        "tableau": "B (professions libérales)" if profession_liberale else "A (cas général)",
        "proportionnel_8_pct": round(proportionnel_brut),
        "minimum_un_cinquieme_droit_fixe": round(minimum),
        "note_arrondi": NOTE_ARRONDI_IMPOT,
    })


# ---------------------------------------------------------------------------
# 10. Retenues à la source sur les sommes versées
# ---------------------------------------------------------------------------
_CAS_RETENUE = {
    "prestataire_avec_ifu": ("retenue.prestations_residents", "prestataire_avec_ifu"),
    "travaux_immobiliers_publics": ("retenue.prestations_residents",
                                    "travaux_immobiliers_publics"),
    "travail_temporaire": ("retenue.prestations_residents", "travail_temporaire"),
    "prestataire_sans_ifu": ("retenue.prestations_residents", "prestataire_sans_ifu"),
    "non_determine_vacation_ou_prestation_manuelle": ("retenue.non_determines",
                                                      "vacation_ou_prestation_manuelle"),
    "non_determine_entite_publique_ou_non_lucrative": ("retenue.non_determines",
                                                       "entite_publique_ou_non_lucrative"),
    "non_determine_prestation_intellectuelle": ("retenue.non_determines",
                                                "prestation_intellectuelle_occasionnelle"),
}


def calculer_retenue_source(
    montant: float,
    cas: Literal[
        "prestataire_avec_ifu", "travaux_immobiliers_publics", "travail_temporaire",
        "prestataire_sans_ifu", "non_determine_vacation_ou_prestation_manuelle",
        "non_determine_entite_publique_ou_non_lucrative",
        "non_determine_prestation_intellectuelle",
    ],
) -> dict:
    """Calcule la retenue à la source sur une somme versée à un prestataire.

    Prestataires résidents (CGI art. 207, taux inchangés par la LF 2026) :
      - prestataire_avec_ifu : 5 % du montant HT ;
      - travaux_immobiliers_publics : 1 % (travaux immobiliers et publics) ;
      - travail_temporaire : 2 % (entreprises de travail temporaire) ;
      - prestataire_sans_ifu : 25 % (personne non salariée sans IFU).
    Contribuables du régime non déterminé, retenue libératoire (art. 221) :
      - non_determine_vacation_ou_prestation_manuelle : 2 % ;
      - non_determine_entite_publique_ou_non_lucrative : 5 % ;
      - non_determine_prestation_intellectuelle : 10 % (prestation
        intellectuelle occasionnelle, vacations médicales, salariés).
    La retenue est à verser au plus tard le 15 du mois suivant (art. 208).

    Args:
        montant: Montant versé en FCFA (hors taxes pour les prestataires avec IFU).
        cas: Situation du bénéficiaire (voir la liste ci-dessus).

    Returns:
        dict avec le taux, la retenue, le montant net versé, le détail et les
        sources.
    """
    t = _Traceur()
    _verifier_positif("montant", montant)
    if cas not in _CAS_RETENUE:
        raise ValueError(f"'cas' doit être l'un de : {list(_CAS_RETENUE)}.")
    cle, sous_cle = _CAS_RETENUE[cas]
    taux = t.v(cle)[sous_cle]
    retenue = montant * taux
    if cle == "retenue.non_determines":
        t.avertir("Retenue libératoire : elle ne peut pas être prise en charge par le "
                  "débiteur (art. 221).")
    return t.emballer("calculer_retenue_source", {
        "taux": taux,
        "retenue": int(round(retenue)),
        "montant_net_verse": int(round(montant - retenue)),
    }, {"cas": cas, "note_arrondi": NOTE_ARRONDI_IMPOT})


# ---------------------------------------------------------------------------
# 11. Impôt sur les revenus fonciers (loyers)
# ---------------------------------------------------------------------------
def calculer_irf(loyer_mensuel_ht: float) -> dict:
    """Calcule l'impôt sur les revenus fonciers (IRF) d'un loyer mensuel.

    - Revenu net imposable = loyer brut HT − abattement forfaitaire de 50 %
      (CGI art. 125).
    - Barème progressif par location et par mois : 18 % jusqu'à 100 000,
      25 % au-delà (art. 126).
    - Si le locataire relève du réel, de l'Etat, d'une ONG, etc., il retient
      cet impôt sur le loyer et le reverse le 10 du mois suivant (art. 215 à
      217) ; sinon le bailleur déclare et paie le 10 du mois suivant (art. 127).

    Args:
        loyer_mensuel_ht: Loyer brut mensuel hors TVA d'une location, en FCFA.

    Returns:
        dict avec la base imposable, l'IRF mensuel, le loyer net perçu en cas de
        retenue, le détail et les sources.
    """
    t = _Traceur()
    _verifier_positif("loyer_mensuel_ht", loyer_mensuel_ht)
    base = loyer_mensuel_ht * (1 - t.v("irf.abattement"))
    irf, tranches = _appliquer_tranches(base, t.v("irf.tranches"))
    return t.emballer("calculer_irf", {
        "base_imposable": int(round(base)),
        "irf_mensuel": int(round(irf)),
        "loyer_net_percu_si_retenue": int(round(loyer_mensuel_ht - irf)),
    }, {"tranches": tranches, "note_arrondi": NOTE_ARRONDI_IMPOT})


# ---------------------------------------------------------------------------
# 12. Impôt sur le revenu des capitaux mobiliers (dividendes, intérêts)
# ---------------------------------------------------------------------------
def calculer_ircm(
    montant_brut: float,
    nature: Literal["dividendes", "obligations", "creances", "comptes_depot"],
    societe_nouvelle: bool = False,
) -> dict:
    """Calcule l'impôt sur le revenu des capitaux mobiliers (IRCM, CGI art. 140).

    - dividendes : 12,5 % (produits des actions, parts d'intérêts et autres
      produits de valeurs mobilières), réduit de moitié pour les distributions
      des 3 premiers exercices d'une société nouvelle, 42 mois au plus
      (art. 141) ;
    - obligations : 6 % (obligations émises au Burkina Faso) ;
    - creances : 25 % (prêts, dépôts, cautionnements, comptes courants) ;
    - comptes_depot : 12,5 % (comptes de dépôt et comptes courants bancaires).
    Sous réserve des conventions fiscales internationales.

    Args:
        montant_brut: Montant brut distribué ou versé en FCFA.
        nature: "dividendes", "obligations", "creances" ou "comptes_depot".
        societe_nouvelle: True si la société distributrice est dans ses 3
            premiers exercices (dividendes seulement).

    Returns:
        dict avec le taux, l'impôt, le montant net perçu, le détail et les
        sources.
    """
    t = _Traceur()
    _verifier_positif("montant_brut", montant_brut)
    taux_tous = t.v("ircm.taux")
    if nature not in taux_tous:
        raise ValueError(f"'nature' doit être l'une de : {list(taux_tous)}.")
    taux = taux_tous[nature]
    if societe_nouvelle:
        if nature != "dividendes":
            raise ValueError("La réduction pour société nouvelle ne vise que les dividendes "
                             "(art. 141).")
        taux *= (1 - t.v("ircm.reduction_societes_nouvelles")["reduction"])
    impot = montant_brut * taux
    t.avertir("Taux sous réserve des conventions fiscales internationales (art. 140).")
    return t.emballer("calculer_ircm", {
        "taux": round(taux, 5),
        "ircm": int(round(impot)),
        "montant_net_percu": int(round(montant_brut - impot)),
    }, {"nature": nature, "societe_nouvelle": societe_nouvelle,
        "note_arrondi": NOTE_ARRONDI_IMPOT})


# ---------------------------------------------------------------------------
# Liste exportée pour l'enregistrement auprès de chatlas (étape 4)
# ---------------------------------------------------------------------------
OUTILS_CALCUL = [
    calculer_iuts,
    calculer_cotisations_sociales,
    calculer_salaire_net,
    calculer_tva,
    calculer_impot_societe,
    calculer_amortissement,
    calculer_echeancier_credit,
    calculer_cme,
    calculer_patente,
    calculer_retenue_source,
    calculer_irf,
    calculer_ircm,
]


if __name__ == "__main__":
    # Contrôle manuel : python outils_calcul.py
    # Cas : base 200 000, logement 50 000, transport 25 000, CNSS 15 125, 2 charges.
    # Attendu : base imposable 146 800 → IUTS brut 17 801 → IUTS net 16 021.
    r = calculer_iuts(salaire_base=200_000, indemnite_logement=50_000,
                      indemnite_transport=25_000, retenue_retraite=15_125, nb_charges=2)
    print(r["resultat"], r["avertissements"], sep="\n")