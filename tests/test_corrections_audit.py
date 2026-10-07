"""Non-régression des trois défauts relevés par l'audit de bout en bout.

1. Les outils doivent s'enregistrer réellement auprès de chatlas (le schéma
   pydantic échouait sur « Literal », ce qui arrêtait chaque session).
2. Dans le chat, les graphiques sont servis par URL (shinychat retire les
   images « data: ») : route /graphique/<id>.png.
3. Les exports Word et PDF incluent les graphiques et ignorent le lien
   « Ouvrir en interactif » (qui faisait échouer le PDF).
"""

from __future__ import annotations

import io
import re
import zipfile

import pytest

from outils_graphiques import (
    FiltreMarqueursStream,
    graphique_barres,
    obtenir_png,
    png_depuis_source,
    remplacer_marqueurs,
    tableau_formate,
)
from outils_registre import TOUS_LES_OUTILS, JournalOutils, enregistrer_outils


def _graphique() -> dict:
    return graphique_barres("Du brut au net", ["Brut", "IUTS", "Net"], ["Montant"],
                            [[275_000, 16_021, 243_854]])


def _id(resultat: dict) -> str:
    return resultat["marqueur"][-14:-2]


# 1. Enregistrement réel des outils
def test_enregistrement_reel_des_outils():
    from models import create_chat_model

    modele = create_chat_model()
    enregistrer_outils(modele, JournalOutils())
    outils = {t.name: t for t in modele.get_tools()}
    assert len(outils) == len(TOUS_LES_OUTILS) == 16
    regime = outils["calculer_cotisations_sociales"].schema["function"]["parameters"][
        "properties"]["regime"]
    assert regime["enum"] == ["CNSS", "CARFO"]


# 2. Images par URL dans le chat
def test_images_en_url_dans_le_chat():
    r = _graphique()
    texte = remplacer_marqueurs(r["marqueur"], images_en_url=True)
    assert f"](graphique/{_id(r)}.png)" in texte
    assert "base64" not in texte
    assert f"(#interactif-{_id(r)})" in texte


def test_filtre_stream_images_en_url():
    m = _graphique()["marqueur"]
    filtre = FiltreMarqueursStream(images_en_url=True)
    sortie = filtre.traiter(m[:5]) + filtre.traiter(m[5:]) + filtre.vider()
    assert "](graphique/" in sortie and "base64" not in sortie


def test_png_depuis_registre_et_source():
    r = _graphique()
    png = obtenir_png(_id(r))
    assert png.startswith(b"\x89PNG")
    assert png_depuis_source(f"graphique/{_id(r)}.png") == png
    assert png_depuis_source("graphique/000000000000.png") is None
    assert png_depuis_source("https://exemple.org/x.png") is None


def test_route_graphique():
    from starlette.testclient import TestClient

    import app as application

    client = TestClient(application.app)
    r = _graphique()
    reponse = client.get(f"/graphique/{_id(r)}.png")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "image/png"
    assert reponse.content.startswith(b"\x89PNG")
    assert client.get("/graphique/000000000000.png").status_code == 404
    assert client.get("/graphique/pas-un-id.png").status_code == 404


# 3. Exports
@pytest.fixture
def historique() -> list:
    g = _graphique()
    t = tableau_formate("Echéancier", ["Période", "Intérêts"], [[1, 12_000], [2, 11_000]],
                        colonnes_montants=[1])
    contenu = remplacer_marqueurs(
        f"Voici.\n\n{g['marqueur']}\n\n{t['marqueur']}\n\nFin.", images_en_url=True)
    return [{"role": "user", "content": "Question"},
            {"role": "assistant", "content": contenu}]


def test_export_pdf_avec_graphique(historique):
    from exports import generer_pdf

    pdf = generer_pdf(historique)
    assert pdf.startswith(b"%PDF")
    assert b"/Subtype /Image" in pdf


def test_export_word_avec_graphique(historique):
    from exports import generer_word

    archive = zipfile.ZipFile(io.BytesIO(generer_word(historique)))
    assert any(n.startswith("word/media/") for n in archive.namelist())
    xml = archive.read("word/document.xml").decode("utf-8")
    assert "Ouvrir en interactif" not in xml
    assert "<w:tbl>" in xml


def test_export_graphique_expire():
    from exports import generer_pdf, generer_word

    historique = [{"role": "assistant",
                   "content": "![Graphique ancien](graphique/000000000000.png)"}]
    assert b"%PDF" in generer_pdf(historique)[:8]
    xml = zipfile.ZipFile(io.BytesIO(generer_word(historique))).read(
        "word/document.xml").decode("utf-8")
    assert re.search(r"Graphique non disponible", xml)
