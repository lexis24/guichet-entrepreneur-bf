"""
graphiques_interactifs.py — Rendu Plotly des graphiques du chatbot
==================================================================

Rôle : reconstruire en Plotly, à partir des données conservées dans le
registre de outils_graphiques.py, un graphique déjà affiché en image fixe
dans le chat. La version interactive s'affiche dans un panneau latéral
(intégration dans app.py à l'étape 4).

Interactions proposées à l'utilisateur :
    - zoom et déplacement (glisser), double-clic pour réinitialiser ;
    - export PNG haute définition (icône appareil photo) ;
    - filtre des séries ou des parts par clic sur la légende ;
    - curseur de période sous les courbes longues (plus de 12 points) ;
    - infobulles au survol, montants au format français.

Ce module n'est PAS un outil appelé par Claude : il est utilisé uniquement
par l'interface.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Optional

import plotly.graph_objects as go
import plotly.io as pio
from plotly.offline import get_plotlyjs_version

from outils_graphiques import (
    COULEUR_BORDURE,
    COULEUR_CLAIRE,
    COULEUR_FOND,
    COULEUR_PRINCIPALE,
    COULEUR_TEXTE,
    ESPACE,
    PALETTE_SERIES,
    formater_nombre,
    formater_valeur,
    obtenir_specification,
)

# Séparateurs Plotly : 1er caractère = décimale, 2e = milliers → 1 250 000,5
SEPARATEURS = "," + ESPACE

# Format des nombres (syntaxe d3-format) et suffixe selon l'unité
FORMATS = {"FCFA": (",.0f", f"{ESPACE}FCFA"), "%": (",.1f", f"{ESPACE}%"),
           "nombre": (",.2~f", "")}

# Configuration de la barre d'outils Plotly
CONFIG_PLOTLY = {
    "displaylogo": False,
    "responsive": True,
    "locale": "fr",  # nécessite le script de langue URL_LOCALE_FR
    "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d"],
    "toImageButtonOptions": {
        "format": "png",
        "filename": "graphique_guichet_entrepreneur",
        "width": 1200, "height": 675, "scale": 2,
    },
}

# plotly.js est servi par l'application elle-même (www/plotly/), dans sa
# version « basic » : barres, courbes et camemberts, soit tout ce que le
# chatbot produit, pour 1,1 Mo au lieu de 4,9 Mo (0,37 Mo compressé au lieu
# de 1,5 Mo). Il n'est chargé qu'à l'ouverture du premier graphique
# interactif (voir app.py) : sur mobile, le télécharger avec la page
# retardait tout l'affichage, et le panneau restait vide quand le
# téléchargement n'était pas fini ou échouait.
#
# Les noms de fichiers portent la version du paquet Python, pour que les
# figures et le moteur de rendu restent synchrones (test dédié) et que le
# navigateur puisse les garder en cache indéfiniment.
VERSION_PLOTLY_JS = get_plotlyjs_version()
DOSSIER_PLOTLY_JS = Path(__file__).resolve().parent / "www" / "plotly"
FICHIER_PLOTLY_JS = f"plotly-basic-{VERSION_PLOTLY_JS}.min.js"
FICHIER_LOCALE_FR = f"plotly-locale-fr-{VERSION_PLOTLY_JS}.js"
URL_LOCALE_FR = f"plotly/{FICHIER_LOCALE_FR}"


def url_plotly_js() -> str:
    """URL (relative à l'application) de plotly.js, version du paquet Python."""
    return f"plotly/{FICHIER_PLOTLY_JS}"


def _couleur(i: int) -> str:
    return PALETTE_SERIES[i % len(PALETTE_SERIES)]


def _mise_en_page(fig: go.Figure, titre: str, source: str) -> None:
    """Applique la charte graphique commune à toutes les figures."""
    fig.update_layout(
        title={"text": f"<b>{html.escape(titre)}</b>", "x": 0.01,
               "font": {"color": COULEUR_PRINCIPALE, "size": 16}},
        paper_bgcolor=COULEUR_FOND,
        plot_bgcolor="white",
        font={"family": "DejaVu Sans, Arial, sans-serif", "color": COULEUR_TEXTE,
              "size": 12},
        separators=SEPARATEURS,
        legend={"orientation": "h", "yanchor": "top", "y": -0.18, "x": 0},
        margin={"l": 70, "r": 20, "t": 60, "b": 100},
        height=480,
        hoverlabel={"bgcolor": "white", "bordercolor": COULEUR_BORDURE},
    )
    fig.update_xaxes(gridcolor=COULEUR_CLAIRE, linecolor=COULEUR_BORDURE)
    fig.update_yaxes(gridcolor=COULEUR_CLAIRE, linecolor=COULEUR_BORDURE)
    if source:
        fig.add_annotation(text=f"<i>Source : {html.escape(source)}</i>",
                           xref="paper", yref="paper", x=0, y=-0.32,
                           xanchor="left", showarrow=False, font={"size": 10})


def _courbe(spec: dict) -> go.Figure:
    fmt, suffixe = FORMATS[spec["unite"]]
    n = len(spec["etiquettes_x"])
    fig = go.Figure()
    for i, (nom, serie) in enumerate(zip(spec["series_noms"], spec["series_valeurs"])):
        fig.add_trace(go.Scatter(
            x=spec["etiquettes_x"], y=serie, name=nom,
            mode="lines+markers" if n <= 24 else "lines",
            line={"color": _couleur(i), "width": 2.5}, marker={"size": 6},
            hovertemplate=f"%{{y:{fmt}}}{suffixe}",
        ))
    _mise_en_page(fig, spec["titre"], spec["source_donnees"])
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(type="category", title_text=spec.get("titre_axe_x", ""),
                     rangeslider={"visible": n > 12, "thickness": 0.08})
    fig.update_yaxes(tickformat=fmt, ticksuffix=suffixe)
    return fig


def _barres(spec: dict) -> go.Figure:
    fmt, suffixe = FORMATS[spec["unite"]]
    horizontal, empile = spec["horizontal"], spec["empile"]
    nb_barres = len(spec["etiquettes"]) * len(spec["series_noms"])
    avec_valeurs = spec.get("afficher_valeurs", True) and not empile and nb_barres <= 16
    fig = go.Figure()
    for i, (nom, serie) in enumerate(zip(spec["series_noms"], spec["series_valeurs"])):
        x, y = (serie, spec["etiquettes"]) if horizontal else (spec["etiquettes"], serie)
        fig.add_trace(go.Bar(
            x=x, y=y, name=nom, orientation="h" if horizontal else "v",
            marker_color=_couleur(i),
            text=[formater_valeur(v, spec["unite"]) for v in serie] if avec_valeurs else None,
            textposition="outside", cliponaxis=False,
            hovertemplate=f"%{{{'x' if horizontal else 'y'}:{fmt}}}{suffixe}"
                          f"<extra>{html.escape(nom)}</extra>",
        ))
    _mise_en_page(fig, spec["titre"], spec["source_donnees"])
    fig.update_layout(barmode="stack" if empile else "group",
                      showlegend=len(spec["series_noms"]) > 1)
    axe_valeurs = fig.update_xaxes if horizontal else fig.update_yaxes
    axe_valeurs(tickformat=fmt, ticksuffix=suffixe)
    if horizontal:
        fig.update_yaxes(type="category", autorange="reversed")
    else:
        fig.update_xaxes(type="category")
    return fig


def _camembert(spec: dict) -> go.Figure:
    fmt, suffixe = FORMATS[spec["unite"]]
    total = sum(spec["valeurs"])
    fig = go.Figure(go.Pie(
        labels=spec["etiquettes"], values=spec["valeurs"], hole=0.45, sort=True,
        direction="clockwise",
        marker={"colors": [_couleur(i) for i in range(len(spec["valeurs"]))],
                "line": {"color": "white", "width": 2}},
        textinfo="percent",
        hovertemplate=f"%{{label}}<br>%{{value:{fmt}}}{suffixe}<br>%{{percent}}"
                      "<extra></extra>",
    ))
    _mise_en_page(fig, spec["titre"], spec["source_donnees"])
    fig.update_layout(legend={"orientation": "v", "y": 0.5, "x": 1.02},
                      margin={"r": 180})
    fig.add_annotation(text=f"<b>Total</b><br>{formater_valeur(total, spec['unite'])}",
                       x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False,
                       font={"color": COULEUR_PRINCIPALE, "size": 13})
    return fig


def _nettoyer(valeur):
    """Retire « < » et « > » de tous les textes d'une spécification (anti-injection)."""
    if isinstance(valeur, str):
        return valeur.replace("<", "").replace(">", "")
    if isinstance(valeur, list):
        return [_nettoyer(v) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _nettoyer(v) for k, v in valeur.items()}
    return valeur


_CONSTRUCTEURS = {"courbe": _courbe, "barres": _barres, "camembert": _camembert}


def construire_figure(spec: dict) -> go.Figure:
    """Construit la figure Plotly correspondant à une spécification du registre."""
    constructeur = _CONSTRUCTEURS.get(spec.get("type"))
    if constructeur is None:
        raise ValueError(f"Type de graphique non géré en interactif : {spec.get('type')!r}.")
    return constructeur(_nettoyer(spec))


def figure_depuis_identifiant(identifiant: str) -> Optional[go.Figure]:
    """Figure Plotly d'un graphique du registre ; None s'il a expiré ou si c'est un tableau."""
    spec = obtenir_specification(identifiant)
    if spec is None or spec.get("type") == "tableau":
        return None
    return construire_figure(spec)


def figure_vers_html(fig: go.Figure, div_id: str) -> str:
    """Fragment HTML de la figure, SANS plotly.js.

    Le dessin est confié à ``window.gcAfficherFigure`` (app.py), qui charge
    plotly.js à la première utilisation, affiche « Chargement… » en attendant,
    propose « Réessayer » en cas d'échec et adapte la figure aux écrans
    tactiles. Appeler ``Plotly.newPlot`` directement, comme le fait
    ``fig.to_html``, laissait le panneau vide si plotly.js n'était pas prêt.
    """
    figure = json.loads(pio.to_json(fig, validate=False))
    figure["config"] = CONFIG_PLOTLY
    # « </ » fermerait la balise <script> (titres en <b>…</b>) : on l'échappe,
    # ce qui reste du JSON valide.
    charge = json.dumps(figure, ensure_ascii=False).replace("</", "<\\/")
    ident = json.dumps(div_id)
    return (f'<div id="{html.escape(div_id)}" class="gc-plotly"></div>'
            f"<script>window.gcAfficherFigure && window.gcAfficherFigure({ident}, {charge});"
            f"</script>")


_TEXTE_CHIFFRE = re.compile(r"[\s  \d.,+\-−%()]*(FCFA|F|%)?[\s  %]*")


def tableau_vers_html(spec: dict) -> str:
    """Tableau HTML lisible sur mobile : montants formatés (15 000 000),
    première colonne figée, défilement horizontal pour le reste.

    Sur ordinateur, le tableau filtrable (DataGrid) est affiché à la place :
    ses filtres par colonne sont inutilisables sur un petit écran.
    """
    montants = set(spec.get("colonnes_montants", []))

    def _cellule(valeur, i: int) -> str:
        if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
            texte = formater_nombre(round(valeur) if i in montants else valeur,
                                    0 if i in montants else None)
            return f'<td class="gc-num">{html.escape(texte)}</td>'
        texte = str(valeur)
        # Valeur chiffrée déjà mise en forme (« 20,00 % », « 1 250 FCFA ») :
        # jamais coupée sur deux lignes.
        if len(texte) <= 24 and _TEXTE_CHIFFRE.fullmatch(texte.strip()) and any(
                c.isdigit() for c in texte):
            return f'<td class="gc-num-texte">{html.escape(texte)}</td>'
        return f"<td>{html.escape(texte)}</td>"

    entetes = "".join(
        f"<th>{html.escape(str(c))}{' (FCFA)' if i in montants else ''}</th>"
        for i, c in enumerate(spec["colonnes"]))
    corps = "".join(
        "<tr>" + "".join(_cellule(v, i) for i, v in enumerate(ligne)) + "</tr>"
        for ligne in spec["lignes"])
    source = spec.get("source_donnees")
    note = (f'<p class="gc-tableau-source">Source : {html.escape(source)}</p>'
            if source else "")
    return (f'<div class="gc-tableau-mobile"><div class="gc-tableau-defilement">'
            f"<table><thead><tr>{entetes}</tr></thead><tbody>{corps}</tbody></table>"
            f"</div>{note}</div>")


def tableau_vers_dataframe(spec: dict):
    """Convertit une spécification « tableau » en DataFrame pandas.

    Destiné au composant Shiny DataGrid (tri, filtres par colonne). Les
    montants restent numériques pour que le tri fonctionne.
    """
    try:
        import pandas as pd
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pandas est requis pour le tableau filtrable (DataGrid).") from e
    montants = set(spec.get("colonnes_montants", []))
    colonnes = [f"{c} (FCFA)" if i in montants else c
                for i, c in enumerate(spec["colonnes"])]
    return pd.DataFrame(spec["lignes"], columns=colonnes)


if __name__ == "__main__":
    # Démo : python graphiques_interactifs.py, puis ouvrir demo_interactif.html
    from outils_graphiques import graphique_barres, graphique_camembert, graphique_courbe

    ids = []
    for r in (
        graphique_barres("Du brut au net (exemple)",
                         ["Brut", "Cotisation CNSS", "IUTS", "Net"], ["Montant"],
                         [[275_000, 15_125, 16_021, 243_854]],
                         source_donnees="CGI 2025, art. 105 à 113"),
        graphique_camembert("Répartition des charges (exemple)",
                            ["Salaires", "Loyer", "Energie", "Transport", "Assurances",
                             "Fournitures", "Télécom", "Divers"],
                            [900_000, 250_000, 120_000, 90_000, 60_000, 40_000, 30_000, 10_000]),
        graphique_courbe("Capital restant dû (exemple)",
                         [f"M{i}" for i in range(1, 37)], ["Capital restant dû"],
                         [[3_600_000 - 100_000 * i for i in range(1, 37)]]),
    ):
        ids.append(r["marqueur"][-14:-2])

    morceaux = [figure_vers_html(figure_depuis_identifiant(i), f"graph-{i}") for i in ids]
    page = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<script src='www/{url_plotly_js()}'></script>"
        f"<script src='www/{URL_LOCALE_FR}'></script>"
        "<script>window.gcAfficherFigure = (id, f) => "
        "Plotly.newPlot(id, f.data, f.layout, f.config);</script>"
        f"</head><body style='background:{COULEUR_FOND};max-width:900px;margin:auto'>"
        + "".join(morceaux) + "</body></html>"
    )
    with open("demo_interactif.html", "w", encoding="utf-8") as f:
        f.write(page)
    print("demo_interactif.html généré.")