"""Affichage mobile et ordinateur : plotly.js servi par l'application et
chargé à la demande, figure dessinée par gcAfficherFigure, tableau mobile,
notation en étoiles, en-tête mobile, texte de saisie.

Le rendu réel (iPhone, Android, ordinateur) est vérifié dans un navigateur ;
ces tests verrouillent les fondations côté serveur.
"""

from __future__ import annotations

import json
import re

import pytest

from graphiques_interactifs import (
    DOSSIER_PLOTLY_JS,
    FICHIER_LOCALE_FR,
    FICHIER_PLOTLY_JS,
    VERSION_PLOTLY_JS,
    construire_figure,
    figure_vers_html,
    tableau_vers_html,
    url_plotly_js,
)
from outils_graphiques import graphique_courbe, obtenir_specification, tableau_formate

def _id(resultat: dict) -> str:
    return resultat["marqueur"][-14:-2]

@pytest.fixture(scope="module")
def client():
    from starlette.testclient import TestClient

    import app as application

    return TestClient(application.app)

# ── A1. plotly.js local, version du paquet Python, chargé à la demande ──
def test_fichiers_plotly_presents_pour_la_version_installee():
    """Une mise à jour du paquet plotly sans nouveau fichier casserait les graphiques."""
    assert (DOSSIER_PLOTLY_JS / FICHIER_PLOTLY_JS).exists(), FICHIER_PLOTLY_JS
    assert (DOSSIER_PLOTLY_JS / FICHIER_LOCALE_FR).exists(), FICHIER_LOCALE_FR
    entete = (DOSSIER_PLOTLY_JS / FICHIER_PLOTLY_JS).read_bytes()[:200].decode("utf-8")
    assert f"v{VERSION_PLOTLY_JS}" in entete and "basic" in entete
    assert url_plotly_js() == f"plotly/{FICHIER_PLOTLY_JS}"

def test_route_plotly_compressee_et_mise_en_cache(client):
    r = client.get(f"/plotly/{FICHIER_PLOTLY_JS}", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers["content-encoding"] == "gzip"
    assert "immutable" in r.headers["cache-control"]
    assert r.headers["content-type"].startswith("text/javascript")
    assert int(r.headers["content-length"]) < 500_000          # ≈ 0,37 Mo
    assert r.content.startswith(b"/**")                         # décompressé par le client
    assert client.get("/plotly/inconnu.js").status_code == 404
    assert client.get("/plotly/..%2Fapp.py").status_code == 404

def test_route_plotly_sans_compression(client):
    r = client.get(f"/plotly/{FICHIER_LOCALE_FR}", headers={"Accept-Encoding": "identity"})
    assert r.status_code == 200 and "content-encoding" not in r.headers
    assert b"moduleType" in r.content

def test_page_ne_charge_plus_plotly_d_office(client):
    page = client.get("/").text
    assert "cdn.plot.ly" not in page
    assert f'<script src="plotly/{FICHIER_PLOTLY_JS}"' not in page
    assert json.dumps(url_plotly_js()) in page        # adresse transmise au chargeur

def test_figure_confiee_au_chargeur():
    r = graphique_courbe("Capital <b>restant</b>", ["M1", "M2"], ["Capital"],
                         [[100_000, 50_000]])
    fragment = figure_vers_html(construire_figure(obtenir_specification(_id(r))), "gc-x")
    assert fragment.startswith('<div id="gc-x" class="gc-plotly"></div><script>')
    assert "window.gcAfficherFigure" in fragment
    assert "Plotly.newPlot" not in fragment
    script = fragment.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    assert "</" not in script                          # ne ferme pas la balise
    charge = json.loads(re.search(r'"gc-x", (.*)\);$', script).group(1))
    assert charge["config"]["locale"] == "fr"
    assert charge["data"][0]["type"] == "scatter"

# ── B3. Tableau mobile ──────────────────────────────────────────────
def test_tableau_mobile_formate_et_echappe():
    t = tableau_formate("Plan", ["Exercice", "Annuité", "Taux", "Note"],
                        [[2026, 3_000_000, "20,00 %", "<script>x</script>"]],
                        colonnes_montants=[1], source_donnees="CGI 2025")
    html = tableau_vers_html(obtenir_specification(_id(t)))
    assert "<th>Annuité (FCFA)</th>" in html
    assert '<td class="gc-num">3 000 000</td>' in html
    assert '<td class="gc-num-texte">20,00 %</td>' in html        # jamais coupé
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "Source : CGI 2025" in html

# ── B4, B5, C1, C2. Interface ───────────────────────────────────────
def test_feuille_de_style_versionnee(client):
    """Sans suffixe, le navigateur gardait l'ancienne app.css après un
    déploiement : nouveau HTML, ancien style (deux titres superposés)."""
    import re as _re

    from app import url_statique

    page = client.get("/").text
    lien = _re.search(r'href="(app\.css\?v=\d+)"', page)
    assert lien, "la feuille de style doit porter un suffixe de version"
    assert client.get("/" + lien.group(1)).status_code == 200
    assert url_statique("fichier-inexistant.css") == "fichier-inexistant.css"


def test_interface_mobile_et_notation(client):
    page = client.get("/").text
    assert 'placeholder="Posez votre question…"' in page
    assert page.count('class="gc-etoile"') == 5
    barre = page.split('id="gc-rating-bar"')[1][:2000]
    assert 'type="radio"' not in barre and 'value="0"' not in barre   # plus de « 0 » coché
    assert 'class="export-toggle"' in page
    assert 'class="header-title-court"' in page
    # Un seul bouton d'export : les libellés Word / PDF vivent dans son menu.
    assert page.count('class="export-menu"') == 1
    assert "Word (.docx)" in page and "PDF (.pdf)" in page
