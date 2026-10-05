"""
outils_graphiques.py — Graphiques et tableaux pour le chatbot (function calling)
================================================================================

Principe (marqueurs) :
    1. Claude appelle un outil (ex. graphique_barres) avec des données.
    2. L'outil génère un PNG (matplotlib, backend "Agg") ou un tableau
       Markdown, le stocke dans un registre en mémoire et renvoie un
       MARQUEUR court, ex. [[GRAPHIQUE:3f9a1c2b7d4e]].
    3. Claude insère ce marqueur dans sa réponse.
    4. app.py remplace les marqueurs par le contenu réel au moment de
       l'affichage : remplacer_marqueurs() ou FiltreMarqueursStream en
       streaming.

Avantage : Claude ne manipule jamais de base64 (coût, latence et risque de
corruption évités).

Contraintes respectées :
    - matplotlib uniquement, API objet (Figure) sans pyplot : aucun état
      global partagé entre les sessions Shiny ;
    - charte : #1a5276, #2e6da4, #d6eaf8, fond #f4f6f8, texte #2c3e50 ;
    - montants en FCFA avec séparateur de milliers, libellés en français ;
    - largeur de l'image : 800 px exactement.
"""

from __future__ import annotations

import base64
import copy
import io
import math
import re
import threading
import time
import uuid
from typing import Literal, Optional, Union

import matplotlib

matplotlib.use("Agg")  # backend sans écran : obligatoire en serveur / Docker

from matplotlib.figure import Figure  # noqa: E402  (après matplotlib.use)
from matplotlib.ticker import FuncFormatter  # noqa: E402

# ---------------------------------------------------------------------------
# Charte graphique
# ---------------------------------------------------------------------------
COULEUR_PRINCIPALE = "#1a5276"
COULEUR_SECONDAIRE = "#2e6da4"
COULEUR_CLAIRE = "#d6eaf8"
COULEUR_FOND = "#f4f6f8"
COULEUR_TEXTE = "#2c3e50"
COULEUR_BORDURE = "#c8d1d9"

# Couleurs des séries : charte d'abord, puis nuances intermédiaires de la
# même teinte (#5b9bd5, #8fbce6) et deux neutres. Ordre = ordre des séries.
PALETTE_SERIES = [
    COULEUR_PRINCIPALE, COULEUR_SECONDAIRE, "#5b9bd5", "#8fbce6",
    COULEUR_TEXTE, "#95a5a6",
]

# Dimensions : 800 x 450 px exactement (pas de bbox "tight" à l'export)
LARGEUR_PX, HAUTEUR_PX, DPI = 800, 450, 100

# Garde-fous sur les entrées
MAX_SERIES = 6
MAX_POINTS = 240
MAX_PARTS_CAMEMBERT = 6
MAX_LIGNES_TABLEAU = 60

ESPACE = "\u00a0"  # espace insécable : séparateur de milliers (police DejaVu)

_STYLE = {
    "font.family": "DejaVu Sans",  # police embarquée par matplotlib
    "font.size": 10,
    "figure.facecolor": COULEUR_FOND,
    "axes.facecolor": "white",
    "axes.edgecolor": COULEUR_BORDURE,
    "axes.labelcolor": COULEUR_TEXTE,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.titlecolor": COULEUR_PRINCIPALE,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": COULEUR_CLAIRE,
    "grid.linewidth": 0.8,
    "xtick.color": COULEUR_TEXTE,
    "ytick.color": COULEUR_TEXTE,
    "text.color": COULEUR_TEXTE,
    "legend.frameon": False,
}

UNITES = ("FCFA", "%", "nombre")


# ---------------------------------------------------------------------------
# Formatage des nombres (français)
# ---------------------------------------------------------------------------
def formater_nombre(valeur: float, decimales: Optional[int] = None) -> str:
    """Formate un nombre à la française : 1 250 000 ou 12,5.

    Si `decimales` vaut None : 0 décimale pour un entier, 2 sinon.
    """
    if decimales is None:
        decimales = 0 if float(valeur).is_integer() else 2
    brut = f"{valeur:,.{decimales}f}"  # ex. 1,250,000.50
    return brut.replace(",", "X").replace(".", ",").replace("X", ESPACE)


def formater_valeur(valeur: float, unite: str = "FCFA") -> str:
    """Formate une valeur avec son unité : « 1 250 000 FCFA », « 18,0 % »."""
    if unite == "FCFA":
        return f"{formater_nombre(round(valeur), 0)}{ESPACE}FCFA"
    if unite == "%":
        return f"{formater_nombre(valeur, 1)}{ESPACE}%"
    return formater_nombre(valeur)


def _echelle(valeurs: list[float], unite: str) -> tuple[float, str]:
    """Choisit l'échelle de l'axe : millions de FCFA si les montants l'exigent."""
    maxi = max((abs(v) for v in valeurs), default=0)
    if unite == "FCFA" and maxi >= 1_000_000:
        return 1_000_000, "millions de FCFA"
    return 1, {"FCFA": "FCFA", "%": "%", "nombre": ""}[unite]


def _formateur_axe(facteur: float) -> FuncFormatter:
    def _f(v, _pos):
        x = v / facteur
        return formater_nombre(x, 0 if float(x).is_integer() else 1)
    return FuncFormatter(_f)


# ---------------------------------------------------------------------------
# Registre des éléments générés (partagé entre sessions, protégé par verrou)
# ---------------------------------------------------------------------------
DUREE_VIE_S = 3600          # un élément est conservé 1 heure
MAX_ELEMENTS = 200          # plafond mémoire (environ 20 Mo au pire)
# identifiant -> (horodatage, contenu Markdown, spécification des données)
_REGISTRE: dict[str, tuple[float, str, Optional[dict]]] = {}
_VERROU = threading.Lock()
_MOTIF_MARQUEUR = re.compile(r"\[\[(GRAPHIQUE|TABLEAU):([0-9a-f]{12})\]\]")
_LONGUEUR_MAX_MARQUEUR = len("[[GRAPHIQUE:") + 12 + 2

# Emplacement INVENTÉ par le modèle au lieu d'appeler un outil (constaté :
# « <<<TABLEAU_1>>> », « [[GRAPHIQUE_PLACEHOLDER]] »). Remplacé par une
# mention visible, jamais laissé brut. Un vrai marqueur n'est pas concerné.
_MOT_VISUEL = r"(?:TABLEAU|GRAPHIQUE|TABLE|GRAPH|CHART|IMAGE)"
_MOTIF_FACTICE = re.compile(
    rf"<<<[^<>\n]{{0,40}}?{_MOT_VISUEL}[^<>\n]{{0,40}}>>>"
    rf"|\[\[(?!(?:GRAPHIQUE|TABLEAU):[0-9a-f]{{12}}\]\])"
    rf"[^\[\]\n]{{0,40}}?{_MOT_VISUEL}[^\[\]\n]{{0,40}}\]\]",
    re.IGNORECASE)
_LONGUEUR_MAX_FACTICE = 90
MESSAGE_ELEMENT_NON_GENERE = "\n\n*(élément visuel non généré)*\n\n"

# Texte du lien affiché sous chaque élément dans le chat. Le lien pointe vers
# « #interactif-<id> » ; app.py intercepte le clic (étape 4) pour ouvrir le
# panneau interactif.
LIBELLES_LIEN = {
    "GRAPHIQUE": "Ouvrir en interactif (zoom, filtres, export)",
    "TABLEAU": "Ouvrir le tableau filtrable",
}
PREFIXE_ANCRE = "interactif-"

# Dans le chat, shinychat retire l'attribut src des images « data: » : les
# graphiques y sont donc affichés par URL (route servie par app.py), et non
# en base64. Chemin RELATIF, pour fonctionner aussi derrière un sous-chemin.
PREFIXE_URL_IMAGE = "graphique/"
_MOTIF_IMAGE_DATA = re.compile(r"\]\(data:image/png;base64,([A-Za-z0-9+/=]+)\)")
_MOTIF_URL_IMAGE = re.compile(r"^/?graphique/([0-9a-f]{12})\.png$")


def _purger() -> None:
    """Supprime les éléments expirés puis, si besoin, les plus anciens."""
    maintenant = time.time()
    for cle in [c for c, (ts, *_) in _REGISTRE.items() if maintenant - ts > DUREE_VIE_S]:
        del _REGISTRE[cle]
    while len(_REGISTRE) > MAX_ELEMENTS:
        del _REGISTRE[min(_REGISTRE, key=lambda c: _REGISTRE[c][0])]


def _enregistrer(type_element: str, contenu_markdown: str,
                 specification: Optional[dict] = None) -> str:
    """Stocke le contenu et ses données, puis retourne le marqueur à insérer.

    La spécification est copiée en profondeur : une modification ultérieure
    des listes passées en entrée ne l'altère pas.
    """
    identifiant = uuid.uuid4().hex[:12]
    with _VERROU:
        _REGISTRE[identifiant] = (time.time(), contenu_markdown,
                                  copy.deepcopy(specification))
        _purger()
    return f"[[{type_element}:{identifiant}]]"


def remplacer_marqueurs(texte: str, images_en_url: bool = False) -> str:
    """Remplace chaque marqueur par son contenu, suivi du lien « interactif ».

    Un marqueur inconnu ou expiré est remplacé par un message visible, jamais
    supprimé silencieusement ; de même pour un emplacement inventé par le
    modèle (« <<<TABLEAU_1>>> »).

    Avec images_en_url=True (affichage dans le chat), l'image est référencée
    par l'URL « graphique/<id>.png » au lieu d'être incluse en base64.
    """
    def _sub(m: re.Match) -> str:
        type_element, identifiant = m.group(1), m.group(2)
        with _VERROU:
            element = _REGISTRE.get(identifiant)
        if element is None:
            return "\n\n*(élément graphique expiré ou introuvable : relancer la demande)*\n\n"
        contenu, specification = element[1], element[2]
        if images_en_url:
            contenu = _MOTIF_IMAGE_DATA.sub(
                lambda _: f"]({PREFIXE_URL_IMAGE}{identifiant}.png)", contenu)
        lien = (f"\n\n[{LIBELLES_LIEN[type_element]}](#{PREFIXE_ANCRE}{identifiant})"
                if specification else "")
        return f"\n\n{contenu}{lien}\n\n"
    texte = _MOTIF_FACTICE.sub(lambda _: MESSAGE_ELEMENT_NON_GENERE, texte)
    return _MOTIF_MARQUEUR.sub(_sub, texte)


def obtenir_png(identifiant: str) -> Optional[bytes]:
    """Octets PNG d'un graphique du registre ; None s'il a expiré ou n'en a pas."""
    with _VERROU:
        element = _REGISTRE.get(identifiant)
    if element is None:
        return None
    m = _MOTIF_IMAGE_DATA.search(element[1])
    return base64.b64decode(m.group(1)) if m else None


def png_depuis_source(source: str) -> Optional[bytes]:
    """Octets PNG d'une source d'image Markdown : « data:… » ou « graphique/<id>.png ».

    Utilisé par les exports Word et PDF. None si la source est inconnue ou si
    le graphique a expiré.
    """
    source = (source or "").strip()
    if source.startswith("data:image/png;base64,"):
        try:
            return base64.b64decode(source.split(",", 1)[1])
        except ValueError:
            return None
    m = _MOTIF_URL_IMAGE.match(source)
    return obtenir_png(m.group(1)) if m else None


def obtenir_specification(identifiant: str) -> Optional[dict]:
    """Retourne une copie des données d'un élément, ou None s'il a expiré."""
    with _VERROU:
        element = _REGISTRE.get(identifiant)
    return None if element is None else copy.deepcopy(element[2])


def extraire_identifiants(texte: str) -> list[str]:
    """Identifiants des marqueurs d'un texte BRUT (avant remplacement).

    Ils sont renvoyés dans l'ordre d'apparition, sans doublon. app.py s'en
    sert pour lister les graphiques de la session courante.
    """
    vus: list[str] = []
    for m in _MOTIF_MARQUEUR.finditer(texte):
        if m.group(2) not in vus:
            vus.append(m.group(2))
    return vus


class FiltreMarqueursStream:
    """Remplace les marqueurs dans un flux de texte découpé en morceaux.

    Un marqueur peut arriver coupé entre deux morceaux (« [[GRAPH » puis
    « IQUE:ab12…]] »). Le filtre retient alors la fin du texte jusqu'au
    morceau suivant.

    Usage :
        filtre = FiltreMarqueursStream()
        for morceau in flux:
            yield filtre.traiter(morceau)
        yield filtre.vider()
    """

    def __init__(self, images_en_url: bool = False) -> None:
        self._tampon = ""
        self._images_en_url = images_en_url

    def traiter(self, morceau: str) -> str:
        texte = self._tampon + morceau
        # Retient la fin du texte si elle peut être le début d'un marqueur
        # (« [[… ») ou d'un emplacement inventé à masquer (« <<<… »).
        coupe = len(texte)
        for ouvrant, fermant, longueur_max in (("[[", "]]", _LONGUEUR_MAX_FACTICE),
                                               ("<<<", ">>>", _LONGUEUR_MAX_FACTICE)):
            debut = texte.rfind(ouvrant)
            if debut != -1 and fermant not in texte[debut:] \
                    and len(texte) - debut < longueur_max:
                coupe = min(coupe, debut)
        if coupe == len(texte):
            for suffixe in ("<<", "<", "["):
                if texte.endswith(suffixe):
                    coupe = len(texte) - len(suffixe)
                    break
        self._tampon, texte = texte[coupe:], texte[:coupe]
        return remplacer_marqueurs(texte, self._images_en_url)

    def vider(self) -> str:
        reste, self._tampon = self._tampon, ""
        return remplacer_marqueurs(reste, self._images_en_url)

# ---------------------------------------------------------------------------
# Utilitaires de rendu
# ---------------------------------------------------------------------------
def _nouvelle_figure() -> Figure:
    return Figure(figsize=(LARGEUR_PX / DPI, HAUTEUR_PX / DPI), dpi=DPI,
                  layout="constrained")


def _ajouter_source(fig: Figure, source_donnees: str) -> None:
    if source_donnees:
        fig.text(0.01, 0.005, f"Source : {source_donnees}", fontsize=8,
                 style="italic", color=COULEUR_TEXTE, ha="left", va="bottom")


def _figure_vers_markdown(fig: Figure, titre: str) -> str:
    """Exporte la figure en PNG (800 px de large) puis en image Markdown."""
    tampon = io.BytesIO()
    fig.savefig(tampon, format="png", dpi=DPI, facecolor=fig.get_facecolor())
    donnees = base64.b64encode(tampon.getvalue()).decode("ascii")
    texte_alt = titre.replace("[", "(").replace("]", ")")
    return f"![{texte_alt}](data:image/png;base64,{donnees})"


def _texte_contraste(couleur_hex: str) -> str:
    """Blanc sur fond foncé, couleur texte de la charte sur fond clair."""
    r, g, b = (int(couleur_hex[i:i + 2], 16) for i in (1, 3, 5))
    return "white" if (0.299 * r + 0.587 * g + 0.114 * b) < 150 else COULEUR_TEXTE


def _verifier_unite(unite: str) -> None:
    if unite not in UNITES:
        raise ValueError(f"'unite' doit être l'une de : {list(UNITES)}.")


def _verifier_series(etiquettes: list[str], noms: list[str],
                     valeurs: list[list[float]]) -> None:
    if not etiquettes:
        raise ValueError("La liste des étiquettes est vide.")
    if len(etiquettes) > MAX_POINTS:
        raise ValueError(f"Trop de points ({len(etiquettes)}) : maximum {MAX_POINTS}. "
                         "Agréger les données (par exemple par année).")
    if not noms or len(noms) != len(valeurs):
        raise ValueError("'series_noms' et 'series_valeurs' doivent avoir la même "
                         "longueur (une liste de valeurs par série).")
    if len(noms) > MAX_SERIES:
        raise ValueError(f"Trop de séries ({len(noms)}) : maximum {MAX_SERIES}.")
    for nom, serie in zip(noms, valeurs):
        if len(serie) != len(etiquettes):
            raise ValueError(f"La série « {nom} » a {len(serie)} valeurs pour "
                             f"{len(etiquettes)} étiquettes.")
        if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in serie):
            raise ValueError(f"La série « {nom} » contient une valeur non numérique.")


def _resultat(outil: str, marqueur: str, resume: dict) -> dict:
    return {
        "outil": outil,
        "marqueur": marqueur,
        "consigne": ("Recopie ce marqueur EXACTEMENT, seul sur sa propre ligne, à "
                     "l'endroit où l'élément doit apparaître dans ta réponse. "
                     "N'invente jamais de marqueur."),
        "resume": resume,
    }


# ---------------------------------------------------------------------------
# 1. Courbe
# ---------------------------------------------------------------------------
def graphique_courbe(
    titre: str,
    etiquettes_x: list[str],
    series_noms: list[str],
    series_valeurs: list[list[float]],
    unite: Literal["FCFA", "%", "nombre"] = "FCFA",
    titre_axe_x: str = "",
    source_donnees: str = "",
) -> dict:
    """Trace une courbe d'évolution (une ou plusieurs séries).

    A utiliser pour une évolution dans le temps : capital restant dû d'un
    crédit, VNC d'un amortissement, projection de chiffre d'affaires…
    Les valeurs doivent provenir d'un outil de calcul ou de l'utilisateur,
    jamais d'une estimation.

    Args:
        titre: Titre du graphique, en français.
        etiquettes_x: Libellés de l'axe horizontal (ex. ["2025", "2026"] ou
            ["Mois 1", "Mois 2"]).
        series_noms: Nom de chaque série (ex. ["Capital restant dû"]).
        series_valeurs: Une liste de valeurs par série, de même longueur que
            etiquettes_x.
        unite: "FCFA" (montants), "%" (valeurs en pourcentage, 18 pour 18 %)
            ou "nombre".
        titre_axe_x: Titre de l'axe horizontal (facultatif).
        source_donnees: Source à afficher sous le graphique (ex. « CGI 2025,
            art. 392-7 »).

    Returns:
        dict contenant un « marqueur » à recopier tel quel dans la réponse.
    """
    _verifier_unite(unite)
    _verifier_series(etiquettes_x, series_noms, series_valeurs)
    facteur, libelle_unite = _echelle([v for s in series_valeurs for v in s], unite)

    with matplotlib.rc_context(_STYLE):
        fig = _nouvelle_figure()
        ax = fig.add_subplot()
        x = list(range(len(etiquettes_x)))
        avec_marqueurs = len(x) <= 24
        for i, (nom, serie) in enumerate(zip(series_noms, series_valeurs)):
            ax.plot(x, serie, label=nom, color=PALETTE_SERIES[i], linewidth=2.2,
                    marker="o" if avec_marqueurs else None, markersize=4)
        pas = max(1, math.ceil(len(x) / 12))  # au plus 12 libellés lisibles
        ax.set_xticks(x[::pas], [etiquettes_x[k] for k in x[::pas]],
                      rotation=30 if max(len(e) for e in etiquettes_x) > 8 else 0)
        ax.yaxis.set_major_formatter(_formateur_axe(facteur))
        ax.set_ylabel(libelle_unite)
        ax.set_xlabel(titre_axe_x)
        ax.set_title(titre, loc="left")
        ax.grid(axis="x", visible=False)
        if len(series_noms) > 1:
            ax.legend(loc="best")
        _ajouter_source(fig, source_donnees)
        specification = {
            "type": "courbe", "titre": titre, "etiquettes_x": etiquettes_x,
            "series_noms": series_noms, "series_valeurs": series_valeurs,
            "unite": unite, "titre_axe_x": titre_axe_x,
            "source_donnees": source_donnees,
        }
        marqueur = _enregistrer("GRAPHIQUE", _figure_vers_markdown(fig, titre),
                                specification)

    return _resultat("graphique_courbe", marqueur,
                     {"titre": titre, "series": series_noms, "nb_points": len(x)})


# ---------------------------------------------------------------------------
# 2. Barres
# ---------------------------------------------------------------------------
def graphique_barres(
    titre: str,
    etiquettes: list[str],
    series_noms: list[str],
    series_valeurs: list[list[float]],
    unite: Literal["FCFA", "%", "nombre"] = "FCFA",
    horizontal: bool = False,
    empile: bool = False,
    afficher_valeurs: bool = True,
    source_donnees: str = "",
) -> dict:
    """Trace un diagramme en barres (groupées ou empilées).

    A utiliser pour comparer des montants : charges selon deux régimes,
    salaire brut / cotisations / IUTS / net, impôt selon plusieurs
    hypothèses… Les valeurs doivent provenir d'un outil de calcul ou de
    l'utilisateur.

    Args:
        titre: Titre du graphique, en français.
        etiquettes: Libellé de chaque catégorie (ex. ["RNI", "RSI"]).
        series_noms: Nom de chaque série (ex. ["IS", "MFP"]).
        series_valeurs: Une liste de valeurs par série, de même longueur que
            etiquettes.
        unite: "FCFA", "%" (18 pour 18 %) ou "nombre".
        horizontal: True pour des barres horizontales (libellés longs).
        empile: True pour empiler les séries au lieu de les juxtaposer.
        afficher_valeurs: Affiche la valeur sur chaque barre (si peu de barres).
        source_donnees: Source à afficher sous le graphique.

    Returns:
        dict contenant un « marqueur » à recopier tel quel dans la réponse.
    """
    _verifier_unite(unite)
    _verifier_series(etiquettes, series_noms, series_valeurs)
    toutes = [v for s in series_valeurs for v in s]
    if empile:
        toutes += [sum(col) for col in zip(*series_valeurs)]
    facteur, libelle_unite = _echelle(toutes, unite)

    with matplotlib.rc_context(_STYLE):
        fig = _nouvelle_figure()
        ax = fig.add_subplot()
        n_cat, n_ser = len(etiquettes), len(series_noms)
        positions = list(range(n_cat))
        largeur = 0.7 if empile else 0.8 / n_ser
        cumul = [0.0] * n_cat
        tracer = ax.barh if horizontal else ax.bar
        for i, (nom, serie) in enumerate(zip(series_noms, series_valeurs)):
            if empile:
                pos = positions
                kw = {"left": cumul} if horizontal else {"bottom": cumul}
            else:
                decalage = (i - (n_ser - 1) / 2) * largeur
                pos = [p + decalage for p in positions]
                kw = {}
            conteneur = tracer(pos, serie, largeur, label=nom,
                               color=PALETTE_SERIES[i], **kw)
            if afficher_valeurs and not empile and n_cat * n_ser <= 16:
                ax.bar_label(conteneur, labels=[formater_valeur(v, unite) for v in serie],
                             padding=3, fontsize=8, color=COULEUR_TEXTE)
            if empile:
                cumul = [c + v for c, v in zip(cumul, serie)]

        if horizontal:
            ax.set_yticks(positions, etiquettes)
            ax.invert_yaxis()  # première catégorie en haut
            ax.xaxis.set_major_formatter(_formateur_axe(facteur))
            ax.set_xlabel(libelle_unite)
            ax.grid(axis="y", visible=False)
        else:
            ax.set_xticks(positions, etiquettes,
                          rotation=30 if max(len(e) for e in etiquettes) > 12 else 0)
            ax.yaxis.set_major_formatter(_formateur_axe(facteur))
            ax.set_ylabel(libelle_unite)
            ax.grid(axis="x", visible=False)
        ax.margins(x=0.12) if horizontal else ax.margins(y=0.12)  # place pour les valeurs
        ax.set_title(titre, loc="left")
        if n_ser > 1:
            ax.legend(loc="best")
        _ajouter_source(fig, source_donnees)
        specification = {
            "type": "barres", "titre": titre, "etiquettes": etiquettes,
            "series_noms": series_noms, "series_valeurs": series_valeurs,
            "unite": unite, "horizontal": horizontal, "empile": empile,
            "afficher_valeurs": afficher_valeurs,
            "source_donnees": source_donnees,
        }
        marqueur = _enregistrer("GRAPHIQUE", _figure_vers_markdown(fig, titre),
                                specification)

    return _resultat("graphique_barres", marqueur,
                     {"titre": titre, "categories": etiquettes, "series": series_noms})


# ---------------------------------------------------------------------------
# 3. Camembert (anneau)
# ---------------------------------------------------------------------------
def graphique_camembert(
    titre: str,
    etiquettes: list[str],
    valeurs: list[float],
    unite: Literal["FCFA", "nombre"] = "FCFA",
    source_donnees: str = "",
) -> dict:
    """Trace un graphique en anneau montrant la répartition d'un total.

    A utiliser pour une ventilation : composition du coût employeur,
    répartition des charges d'une entreprise, part des impôts dans un prix…
    Au-delà de 6 parts, les plus petites sont regroupées dans « Autres »
    (indiqué dans le résumé). Les valeurs doivent être positives.

    Args:
        titre: Titre du graphique, en français.
        etiquettes: Libellé de chaque part.
        valeurs: Montant de chaque part (même longueur que etiquettes).
        unite: "FCFA" ou "nombre".
        source_donnees: Source à afficher sous le graphique.

    Returns:
        dict contenant un « marqueur » à recopier tel quel dans la réponse.
    """
    if unite not in ("FCFA", "nombre"):
        raise ValueError("'unite' doit valoir 'FCFA' ou 'nombre' pour un camembert.")
    if not etiquettes or len(etiquettes) != len(valeurs):
        raise ValueError("'etiquettes' et 'valeurs' doivent être non vides et de même longueur.")
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in valeurs):
        raise ValueError("Toutes les valeurs d'un camembert doivent être des nombres positifs.")
    total = sum(valeurs)
    if total <= 0:
        raise ValueError("La somme des valeurs doit être strictement positive.")

    # Tri décroissant et regroupement éventuel en « Autres »
    parts = sorted(zip(etiquettes, valeurs), key=lambda p: p[1], reverse=True)
    regroupees: list[str] = []
    if len(parts) > MAX_PARTS_CAMEMBERT:
        gardees = parts[:MAX_PARTS_CAMEMBERT - 1]
        reste = parts[MAX_PARTS_CAMEMBERT - 1:]
        regroupees = [e for e, _ in reste]
        parts = gardees + [("Autres", sum(v for _, v in reste))]
    libelles = [e for e, _ in parts]
    montants = [v for _, v in parts]
    couleurs = PALETTE_SERIES[:len(parts)]

    with matplotlib.rc_context(_STYLE):
        fig = _nouvelle_figure()
        ax = fig.add_subplot()
        ax.grid(False)
        _, _, autotextes = ax.pie(
            montants, colors=couleurs, startangle=90, counterclock=False,
            wedgeprops={"width": 0.45, "edgecolor": "white", "linewidth": 2},
            autopct=lambda p: f"{formater_nombre(p, 1)}{ESPACE}%" if p >= 4 else "",
            pctdistance=0.78, textprops={"fontsize": 9},
        )
        for texte, couleur in zip(autotextes, couleurs):
            texte.set_color(_texte_contraste(couleur))
        ax.text(0, 0, f"Total\n{formater_valeur(total, unite)}", ha="center",
                va="center", fontsize=10, fontweight="bold", color=COULEUR_PRINCIPALE)
        ax.set_aspect("equal")
        legende = [f"{e} : {formater_valeur(v, unite)} "
                   f"({formater_nombre(100 * v / total, 1)}{ESPACE}%)"
                   for e, v in parts]
        ax.legend(ax.patches, legende, loc="center left", bbox_to_anchor=(1.0, 0.5),
                  fontsize=9)
        ax.set_title(titre, loc="left")
        _ajouter_source(fig, source_donnees)
        specification = {
            "type": "camembert", "titre": titre, "etiquettes": etiquettes,
            "valeurs": valeurs, "unite": unite,
            "source_donnees": source_donnees,
        }
        marqueur = _enregistrer("GRAPHIQUE", _figure_vers_markdown(fig, titre),
                                specification)

    resume = {"titre": titre, "total": round(total), "parts": libelles}
    if regroupees:
        resume["regroupees_dans_autres"] = regroupees
    return _resultat("graphique_camembert", marqueur, resume)


# ---------------------------------------------------------------------------
# 4. Tableau Markdown
# ---------------------------------------------------------------------------
Cellule = Union[str, float, int]


def tableau_formate(
    titre: str,
    colonnes: list[str],
    lignes: list[list[Cellule]],
    colonnes_montants: Optional[list[int]] = None,
    source_donnees: str = "",
) -> dict:
    """Met en forme un tableau Markdown (montants FCFA, alignement, source).

    A utiliser pour afficher un échéancier de crédit, un plan
    d'amortissement, un bulletin de paie simplifié ou une comparaison
    chiffrée. Au-delà de 60 lignes, seules les 24 premières et les 12
    dernières sont affichées, avec une mention visible du nombre de lignes
    masquées.

    Args:
        titre: Titre du tableau, en français.
        colonnes: En-têtes de colonnes.
        lignes: Liste de lignes ; chaque ligne a autant de cellules que de
            colonnes.
        colonnes_montants: Indices (à partir de 0) des colonnes en FCFA ;
            « (FCFA) » est ajouté à leur en-tête.
        source_donnees: Source affichée sous le tableau.

    Returns:
        dict contenant un « marqueur » à recopier tel quel dans la réponse.
    """
    if not colonnes:
        raise ValueError("'colonnes' ne peut pas être vide.")
    for k, ligne in enumerate(lignes):
        if len(ligne) != len(colonnes):
            raise ValueError(f"La ligne {k + 1} a {len(ligne)} cellules pour "
                             f"{len(colonnes)} colonnes.")
    montants = set(colonnes_montants or [])
    if any(i < 0 or i >= len(colonnes) for i in montants):
        raise ValueError("'colonnes_montants' contient un indice hors limites.")

    def _cellule(valeur: Cellule, i: int) -> str:
        if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
            return formater_nombre(round(valeur) if i in montants else valeur,
                                   0 if i in montants else None)
        return str(valeur).replace("|", "\\|")

    def _est_numerique(i: int) -> bool:
        return bool(lignes) and all(isinstance(l[i], (int, float)) for l in lignes)

    entetes = [f"{c} (FCFA)" if i in montants else c for i, c in enumerate(colonnes)]
    alignements = ["---:" if _est_numerique(i) else ":---" for i in range(len(colonnes))]

    note = ""
    lignes_affichees: list[Optional[list[Cellule]]] = list(lignes)
    if len(lignes) > MAX_LIGNES_TABLEAU:
        masquees = len(lignes) - 36
        lignes_affichees = list(lignes[:24]) + [None] + list(lignes[-12:])
        note = (f"*{masquees} lignes intermédiaires masquées ({len(lignes)} lignes au "
                f"total).*")

    md = [f"**{titre}**", "",
          "| " + " | ".join(entetes) + " |",
          "| " + " | ".join(alignements) + " |"]
    for ligne in lignes_affichees:
        if ligne is None:
            md.append("| " + " | ".join("…" for _ in colonnes) + " |")
        else:
            md.append("| " + " | ".join(_cellule(v, i) for i, v in enumerate(ligne)) + " |")
    if note:
        md += ["", note]
    if source_donnees:
        md += ["", f"*Source : {source_donnees}*"]

    specification = {
        "type": "tableau", "titre": titre, "colonnes": colonnes,
        "lignes": lignes, "colonnes_montants": sorted(montants),
        "source_donnees": source_donnees,
    }
    marqueur = _enregistrer("TABLEAU", "\n".join(md), specification)
    return _resultat("tableau_formate", marqueur,
                     {"titre": titre, "nb_lignes": len(lignes), "colonnes": colonnes,
                      "lignes_masquees": max(0, len(lignes) - 36) if note else 0})


# ---------------------------------------------------------------------------
# Liste exportée pour l'enregistrement auprès de chatlas (étape 4)
# ---------------------------------------------------------------------------
OUTILS_GRAPHIQUES = [graphique_courbe, graphique_barres, graphique_camembert,
                     tableau_formate]


if __name__ == "__main__":
    # Démo : python outils_graphiques.py, puis ouvrir demo_graphiques.html
    r1 = graphique_barres(
        "Du brut au net (exemple)", ["Brut", "Cotisation CNSS", "IUTS", "Net"],
        ["Montant"], [[275_000, 15_125, 16_021, 243_854]],
        source_donnees="CGI 2025, art. 105 à 113")
    r2 = graphique_camembert(
        "Répartition du brut (exemple)", ["Net", "IUTS", "CNSS"],
        [243_854, 16_021, 15_125])
    r3 = graphique_courbe(
        "Capital restant dû (exemple)", [f"M{i}" for i in range(1, 13)],
        ["Capital restant dû"], [[1_200_000 - 100_000 * i for i in range(1, 13)]])
    r4 = tableau_formate(
        "Echéancier (extrait)", ["Période", "Intérêts", "TAF", "Echéance"],
        [[1, 12_000, 2_040, 114_040], [2, 11_000, 1_870, 112_870]],
        colonnes_montants=[1, 2, 3], source_donnees="CGI 2025, art. 392-7")
    texte = "\n\n".join(r["marqueur"] for r in (r1, r2, r3, r4))
    with open("demo_graphiques.html", "w", encoding="utf-8") as f:
        import html as _html
        f.write("<meta charset='utf-8'><pre>" + _html.escape(remplacer_marqueurs(texte))[:500]
                + "…</pre>")
        for r in (r1, r2, r3):
            md = remplacer_marqueurs(r["marqueur"]).strip()
            uri = md[md.index("(") + 1:-1]
            f.write(f"<p><img src='{uri}'></p>")
    print("demo_graphiques.html généré.")