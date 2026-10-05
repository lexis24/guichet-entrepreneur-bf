"""
exports.py — Module d'export professionnel pour "Le Guichet de l'Entrepreneur"
Développé par Hakili Lab

Usage:
    from exports import generer_word, generer_pdf

    fichier_word = generer_word(historique)
    fichier_pdf  = generer_pdf(historique)
"""

# =============================================================================
# IMPORTS
# =============================================================================

import io
import re
from datetime import datetime

# Word
from docx import Document
from docx.shared import Pt, Cm, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# PDF
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    ListFlowable, ListItem, HRFlowable, KeepTogether
)
from reportlab.platypus import Image as ImagePDF
from reportlab.platypus.flowables import Flowable
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader

# Markdown
from markdown_it import MarkdownIt

# Lien « Ouvrir en interactif » ajouté sous les graphiques du chat : il n'a
# pas de sens dans un document exporté et n'y est pas repris.
PREFIXE_LIEN_INTERACTIF = "#interactif-"

# Largeur maximale d'un graphique dans les exports
LARGEUR_IMAGE_EXPORT_CM = 16


def _png_depuis_source(source: str):
    """Octets PNG d'une image du chat (base64 ou « graphique/<id>.png »), ou None."""
    try:
        from outils_graphiques import png_depuis_source
    except ImportError:
        return None
    return png_depuis_source(source)


# =============================================================================
# CONSTANTES DE COULEUR
# =============================================================================

# Palette professionnelle Hakili Lab
BLEU_PRINCIPAL   = HexColor("#1A56DB")   # Bleu professionnel
BLEU_CLAIR       = HexColor("#EBF5FF")   # Fond message utilisateur
GRIS_CLAIR       = HexColor("#F9FAFB")   # Fond message assistant
GRIS_BORDURE     = HexColor("#E5E7EB")   # Bordures
TEXTE_PRINCIPAL  = HexColor("#111827")   # Texte principal
TEXTE_SECONDAIRE = HexColor("#6B7280")   # Texte secondaire
BLEU_LIEN        = HexColor("#1A56DB")   # Liens
CITATION_FOND    = HexColor("#F3F4F6")   # Fond citations
CITATION_BORDURE = HexColor("#9CA3AF")   # Bordure gauche citations
ENTETE_TABLE     = HexColor("#1E3A5F")   # Header tableaux

# Équivalents RGBColor pour python-docx
WORD_BLEU_PRINCIPAL   = RGBColor(0x1A, 0x56, 0xDB)
WORD_BLEU_CLAIR       = RGBColor(0xEB, 0xF5, 0xFF)
WORD_GRIS_CLAIR       = RGBColor(0xF9, 0xFA, 0xFB)
WORD_GRIS_BORDURE     = RGBColor(0xE5, 0xE7, 0xEB)
WORD_TEXTE_PRINCIPAL  = RGBColor(0x11, 0x18, 0x27)
WORD_ENTETE_TABLE     = RGBColor(0x1E, 0x3A, 0x5F)
WORD_BLANC            = RGBColor(0xFF, 0xFF, 0xFF)


# =============================================================================
# MARKDOWN PARSER
# =============================================================================

class MarkdownParser:
    """
    Parse le Markdown en une liste de blocs structurés exploitables
    par les fonctions d'export Word et PDF.

    Chaque bloc est un dict avec au moins une clé "type".
    Types supportés : heading, paragraph, bullet_list, ordered_list,
                      blockquote, table, hr, code_block, image.
    """

    def __init__(self):
        self.md = MarkdownIt("commonmark").enable("table")

    # ------------------------------------------------------------------
    # API publique
    # ------------------------------------------------------------------

    def parse(self, texte: str) -> list:
        """Retourne une liste de blocs structurés."""
        tokens = self.md.parse(texte or "")
        return self._tokens_vers_blocs(tokens)

    # ------------------------------------------------------------------
    # Conversion des tokens markdown-it
    # ------------------------------------------------------------------

    def _tokens_vers_blocs(self, tokens: list) -> list:
        blocs = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]

            if tok.type == "heading_open":
                niveau = int(tok.tag[1])           # h1→1, h2→2, h3→3
                inline = tokens[i + 1]
                texte  = self._inline_content(inline.children or [])
                blocs.append({"type": "heading", "level": niveau, "content": texte})
                i += 3

            elif tok.type == "paragraph_open":
                inline  = tokens[i + 1]
                enfants = inline.children or []
                # Images (graphiques du chat) : un bloc dédié chacune
                images  = [c for c in enfants if c.type == "image"]
                for img in images:
                    blocs.append({"type": "image",
                                  "src": dict(img.attrs or []).get("src", ""),
                                  "alt": img.content})
                texte = self._inline_content([c for c in enfants if c.type != "image"])
                # Paragraphe vidé (image seule, lien « interactif » retiré)
                if MarkdownParser.segments_vers_texte(texte).strip() or not (
                        images or self._contient_lien_interactif(enfants)):
                    blocs.append({"type": "paragraph", "content": texte})
                i += 3

            elif tok.type == "bullet_list_open":
                items, i = self._lire_liste(tokens, i, ordered=False)
                blocs.append({"type": "bullet_list", "items": items})

            elif tok.type == "ordered_list_open":
                items, i = self._lire_liste(tokens, i, ordered=True)
                blocs.append({"type": "ordered_list", "items": items})

            elif tok.type == "blockquote_open":
                textes, i = self._lire_blockquote(tokens, i)
                blocs.append({"type": "blockquote", "content": textes})

            elif tok.type == "table_open":
                tableau, i = self._lire_table(tokens, i)
                blocs.append({"type": "table", "rows": tableau})

            elif tok.type == "hr":
                blocs.append({"type": "hr"})
                i += 1

            elif tok.type in ("fence", "code_block"):
                blocs.append({"type": "code_block", "content": tok.content})
                i += 1

            else:
                i += 1

        return blocs

    # ------------------------------------------------------------------
    # Lecture de blocs composés
    # ------------------------------------------------------------------

    def _lire_liste(self, tokens, start, ordered):
        """Lit tous les list_item entre open et close."""
        tag_open  = "ordered_list_open"  if ordered else "bullet_list_open"
        tag_close = "ordered_list_close" if ordered else "bullet_list_close"
        items = []
        depth = 0
        i = start
        while i < len(tokens):
            tok = tokens[i]
            if tok.type == tag_open:
                depth += 1
                i += 1
            elif tok.type == tag_close:
                depth -= 1
                if depth == 0:
                    i += 1
                    break
                i += 1
            elif tok.type == "inline" and depth == 1:
                items.append(self._inline_content(tok.children or []))
                i += 1
            else:
                i += 1
        return items, i

    def _lire_blockquote(self, tokens, start):
        """Lit le contenu d'un blockquote."""
        textes = []
        i = start + 1
        while i < len(tokens):
            tok = tokens[i]
            if tok.type == "blockquote_close":
                i += 1
                break
            elif tok.type == "inline":
                textes.append(self._inline_content(tok.children or []))
            i += 1
        return textes, i

    def _lire_table(self, tokens, start):
        """Lit un tableau et retourne une liste de lignes (liste de cellules)."""
        rows  = []
        row   = []
        in_th = False
        in_td = False
        i = start + 1
        while i < len(tokens):
            tok = tokens[i]
            if tok.type == "table_close":
                i += 1
                break
            elif tok.type == "tr_open":
                row = []
            elif tok.type == "tr_close":
                if row:
                    rows.append(row)
            elif tok.type == "th_open":
                in_th = True
            elif tok.type == "td_open":
                in_td = True
            elif tok.type == "inline" and (in_th or in_td):
                cell_text = self._inline_content(tok.children or [])
                row.append({"text": cell_text, "header": in_th})
                in_th = False
                in_td = False
            i += 1
        return rows, i

    # ------------------------------------------------------------------
    # Formatage inline (gras, italique, liens, code)
    # ------------------------------------------------------------------

    def _inline_content(self, children: list) -> list:
        """
        Retourne une liste de segments inline :
            {"text": str, "bold": bool, "italic": bool, "link": str|None, "code": bool}
        """
        segments = []
        bold   = False
        italic = False
        link   = None
        ignorer = False   # texte d'un lien « Ouvrir en interactif » : sans objet

        for child in children:
            if ignorer and child.type != "link_close":
                continue
            if child.type == "strong_open":
                bold = True
            elif child.type == "strong_close":
                bold = False
            elif child.type == "em_open":
                italic = True
            elif child.type == "em_close":
                italic = False
            elif child.type == "link_open":
                attrs = dict(child.attrs or [])
                link  = attrs.get("href", "")
                ignorer = link.startswith(PREFIXE_LIEN_INTERACTIF)
            elif child.type == "link_close":
                link = None
                ignorer = False
            elif child.type in ("text", "code_inline"):
                is_code = (child.type == "code_inline")
                segments.append({
                    "text":   child.content,
                    "bold":   bold,
                    "italic": italic,
                    "link":   link,
                    "code":   is_code,
                })
            elif child.type == "softbreak":
                segments.append({"text": " ", "bold": False, "italic": False, "link": None, "code": False})
            elif child.type == "hardbreak":
                segments.append({"text": "\n", "bold": False, "italic": False, "link": None, "code": False})

        return segments

    @staticmethod
    def _contient_lien_interactif(children: list) -> bool:
        return any(c.type == "link_open"
                   and dict(c.attrs or []).get("href", "").startswith(PREFIXE_LIEN_INTERACTIF)
                   for c in children)

    # ------------------------------------------------------------------
    # Conversion en texte brut (utilitaire)
    # ------------------------------------------------------------------

    @staticmethod
    def segments_vers_texte(segments: list) -> str:
        """Extrait le texte brut d'une liste de segments inline."""
        return "".join(s["text"] for s in segments)

    @staticmethod
    def segments_vers_html(segments: list) -> str:
        """Convertit les segments inline en HTML simple (pour ReportLab Paragraph)."""
        parts = []
        for seg in segments:
            txt = seg["text"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if seg.get("code"):
                txt = f'<font name="Courier">{txt}</font>'
            if seg.get("bold"):
                txt = f"<b>{txt}</b>"
            if seg.get("italic"):
                txt = f"<i>{txt}</i>"
            # Une ancre interne (« #… ») ferait échouer ReportLab : texte simple.
            if seg.get("link") and not seg["link"].startswith("#"):
                url = seg["link"]
                txt = f'<a href="{url}" color="#1A56DB"><u>{txt}</u></a>'
            parts.append(txt)
        return "".join(parts)


# =============================================================================
# UTILITAIRES
# =============================================================================

def _normaliser_message(msg) -> dict:
    """
    Normalise un message vers {"role": str, "content": str}.
    Accepte : str, dict avec "role"/"content", dict avec "type"/"message".
    """
    if isinstance(msg, str):
        return {"role": "user", "content": msg}

    if isinstance(msg, dict):
        role    = msg.get("role", msg.get("type", "user"))
        content = msg.get("content", msg.get("message", ""))
        return {"role": role, "content": str(content)}

    return {"role": "user", "content": str(msg)}


def _nettoyer_markdown(texte: str) -> str:
    """Nettoyage léger du Markdown avant parsing."""
    if not texte:
        return ""
    # Normaliser les fins de ligne
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    # Supprimer les espaces en trop en fin de ligne
    lignes = [l.rstrip() for l in texte.split("\n")]
    return "\n".join(lignes).strip()


def _date_formatee() -> str:
    """Retourne la date actuelle formatée en français."""
    mois = [
        "", "janvier", "février", "mars", "avril", "mai", "juin",
        "juillet", "août", "septembre", "octobre", "novembre", "décembre"
    ]
    now = datetime.now()
    return f"{now.day} {mois[now.month]} {now.year} à {now.strftime('%H:%M')}"


# =============================================================================
# EXPORT WORD — STYLES & HELPERS
# =============================================================================

def _configurer_styles_word(doc: Document):
    """Ajoute/modifie les styles Word dans le document."""
    styles = doc.styles

    # --- Style Normal ---
    normal = styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.font.color.rgb = WORD_TEXTE_PRINCIPAL
    normal.paragraph_format.space_after = Pt(6)

    # --- Heading 1 ---
    h1 = styles["Heading 1"]
    h1.font.name = "Calibri"
    h1.font.size = Pt(16)
    h1.font.bold = True
    h1.font.color.rgb = WORD_BLEU_PRINCIPAL
    h1.paragraph_format.space_before = Pt(12)
    h1.paragraph_format.space_after  = Pt(6)

    # --- Heading 2 ---
    h2 = styles["Heading 2"]
    h2.font.name = "Calibri"
    h2.font.size = Pt(13)
    h2.font.bold = True
    h2.font.color.rgb = WORD_ENTETE_TABLE
    h2.paragraph_format.space_before = Pt(10)
    h2.paragraph_format.space_after  = Pt(4)

    # --- Heading 3 ---
    h3 = styles["Heading 3"]
    h3.font.name = "Calibri"
    h3.font.size = Pt(11)
    h3.font.bold = True
    h3.font.italic = True
    h3.paragraph_format.space_before = Pt(8)
    h3.paragraph_format.space_after  = Pt(2)


def _ajouter_shading_word(cellule, hex_couleur: str):
    """Ajoute une couleur de fond à une cellule ou paragraphe Word."""
    tc = cellule._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"),   "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"),  hex_couleur.lstrip("#"))
    tcPr.append(shd)


def _ajouter_bordure_paragraphe(para, hex_couleur: str = "E5E7EB", epaisseur: str = "4"):
    """Ajoute une bordure gauche à un paragraphe (pour les citations)."""
    pPr = para._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"),   "single")
    left.set(qn("w:sz"),    epaisseur)
    left.set(qn("w:space"), "4")
    left.set(qn("w:color"), hex_couleur.lstrip("#"))
    pBdr.append(left)
    pPr.append(pBdr)


def _ajouter_run_formate(para, segment: dict):
    """Ajoute un run formaté (gras, italique, lien) dans un paragraphe Word."""
    run = para.add_run(segment["text"])
    run.bold   = segment.get("bold",   False)
    run.italic = segment.get("italic", False)
    if segment.get("code"):
        run.font.name = "Courier New"
        run.font.size = Pt(9.5)
    if segment.get("link"):
        # Lien cliquable via relation hyperlink
        run.font.color.rgb = WORD_BLEU_PRINCIPAL
        run.underline = True


def _ajouter_segments_dans_para(para, segments: list):
    """Ajoute tous les segments inline dans un paragraphe Word."""
    for seg in segments:
        _ajouter_run_formate(para, seg)


def _creer_table_word(doc: Document, rows: list):
    """
    Crée un tableau Word à partir d'une liste de lignes.
    La première ligne est considérée comme l'en-tête.
    """
    if not rows:
        return

    nb_cols = max(len(r) for r in rows)
    table = doc.add_table(rows=0, cols=nb_cols)
    table.style = "Table Grid"

    for idx_ligne, ligne in enumerate(rows):
        row_cells = table.add_row().cells
        is_header = (idx_ligne == 0)

        for idx_col, cellule in enumerate(ligne):
            if idx_col >= nb_cols:
                break
            cell = row_cells[idx_col]
            para = cell.paragraphs[0]

            # cellule["text"] est une liste de segments inline
            cell_segments = cellule.get("text", []) if isinstance(cellule, dict) else []
            if isinstance(cell_segments, list):
                for seg in cell_segments:
                    run = para.add_run(seg["text"] if isinstance(seg, dict) else str(seg))
                    if isinstance(seg, dict):
                        run.bold   = seg.get("bold", False)
                        run.italic = seg.get("italic", False)
            else:
                run = para.add_run(str(cell_segments))

            if is_header:
                run.bold = True
                run.font.color.rgb = WORD_BLANC
                _ajouter_shading_word(cell, "#1E3A5F")
            else:
                if idx_ligne % 2 == 0:
                    _ajouter_shading_word(cell, "#F9FAFB")

    # Largeur auto
    for col in table.columns:
        for cell in col.cells:
            cell.width = Inches(6.0 / nb_cols)


def _ajouter_numeros_pages(doc: Document):
    """Ajoute la numérotation des pages dans le pied de page."""
    section = doc.sections[0]
    footer  = section.footer
    para    = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.clear()

    # Texte fixe + numéro de page
    run = para.add_run("Hakili Lab — Le Guichet de l'Entrepreneur   |   Page ")
    run.font.size = Pt(9)
    run.font.color.rgb = WORD_TEXTE_PRINCIPAL

    # Champ PAGE
    fldChar1 = OxmlElement("w:fldChar")
    fldChar1.set(qn("w:fldCharType"), "begin")

    instrText = OxmlElement("w:instrText")
    instrText.text = "PAGE"

    fldChar2 = OxmlElement("w:fldChar")
    fldChar2.set(qn("w:fldCharType"), "end")

    run2 = para.add_run()
    run2.font.size = Pt(9)
    run2.font.color.rgb = WORD_TEXTE_PRINCIPAL
    run2._r.append(fldChar1)
    run2._r.append(instrText)
    run2._r.append(fldChar2)


def _ajouter_bloc_message_word(doc: Document, role: str, blocs: list):
    """
    Ajoute un bloc de message (utilisateur ou assistant) dans le document Word.
    """
    parser = MarkdownParser()

    # Étiquette du rôle
    label = "Vous" if role == "user" else "Assistant"
    bg    = "EBF5FF" if role == "user" else "F3F4F6"
    align = WD_ALIGN_PARAGRAPH.RIGHT if role == "user" else WD_ALIGN_PARAGRAPH.LEFT

    # Paragraphe d'étiquette
    p_label = doc.add_paragraph()
    p_label.alignment = align
    run_label = p_label.add_run(f"{'▶ ' if role == 'user' else '◀ '}{label}")
    run_label.bold = True
    run_label.font.size = Pt(9)
    run_label.font.color.rgb = WORD_BLEU_PRINCIPAL if role == "user" else RGBColor(0x6B, 0x72, 0x80)
    p_label.paragraph_format.space_after  = Pt(2)
    p_label.paragraph_format.space_before = Pt(10)

    # Contenu du message
    for bloc in blocs:
        btype = bloc["type"]

        if btype == "heading":
            niveau = min(bloc["level"], 3)
            style  = f"Heading {niveau}"
            para   = doc.add_paragraph(style=style)
            para.alignment = align
            _ajouter_segments_dans_para(para, bloc["content"])

        elif btype == "paragraph":
            para = doc.add_paragraph()
            para.alignment = align
            para.paragraph_format.left_indent  = Cm(0.5)
            para.paragraph_format.right_indent = Cm(0.5)
            _ajouter_segments_dans_para(para, bloc["content"])

        elif btype == "bullet_list":
            for item in bloc["items"]:
                para = doc.add_paragraph(style="List Bullet")
                para.alignment = align
                _ajouter_segments_dans_para(para, item)

        elif btype == "ordered_list":
            for item in bloc["items"]:
                para = doc.add_paragraph(style="List Number")
                para.alignment = align
                _ajouter_segments_dans_para(para, item)

        elif btype == "blockquote":
            for ligne in bloc["content"]:
                para = doc.add_paragraph()
                para.paragraph_format.left_indent  = Cm(1)
                para.paragraph_format.right_indent = Cm(1)
                para.paragraph_format.space_before = Pt(4)
                para.paragraph_format.space_after  = Pt(4)
                _ajouter_bordure_paragraphe(para, "9CA3AF", "12")
                for seg in ligne:
                    run = para.add_run(seg["text"])
                    run.italic = True
                    run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

        elif btype == "table":
            _creer_table_word(doc, bloc["rows"])

        elif btype == "hr":
            para = doc.add_paragraph()
            _ajouter_bordure_paragraphe(para, "E5E7EB", "6")

        elif btype == "code_block":
            para = doc.add_paragraph()
            run  = para.add_run(bloc["content"])
            run.font.name = "Courier New"
            run.font.size = Pt(9)

        elif btype == "image":
            png = _png_depuis_source(bloc["src"])
            para = doc.add_paragraph()
            para.alignment = align
            if png:
                para.add_run().add_picture(io.BytesIO(png), width=Cm(LARGEUR_IMAGE_EXPORT_CM))
            else:
                run = para.add_run(f"(Graphique non disponible : {bloc['alt']})")
                run.italic = True
                run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    # Ligne de séparation visuelle
    sep = doc.add_paragraph()
    sep.paragraph_format.space_after  = Pt(4)
    sep.paragraph_format.space_before = Pt(2)


# =============================================================================
# EXPORT PDF — STYLES & HELPERS
# =============================================================================

def _construire_styles_pdf() -> dict:
    """Construit et retourne tous les styles ReportLab."""
    base = getSampleStyleSheet()

    styles = {}

    # --- Corps de texte ---
    styles["normal"] = ParagraphStyle(
        "HakiliNormal",
        parent    = base["Normal"],
        fontName  = "Helvetica",
        fontSize  = 10,
        leading   = 15,
        textColor = TEXTE_PRINCIPAL,
        spaceAfter = 6,
    )

    # --- Titres ---
    styles["h1"] = ParagraphStyle(
        "HakiliH1",
        parent    = base["Heading1"],
        fontName  = "Helvetica-Bold",
        fontSize  = 16,
        leading   = 20,
        textColor = BLEU_PRINCIPAL,
        spaceBefore = 12,
        spaceAfter  = 6,
    )
    styles["h2"] = ParagraphStyle(
        "HakiliH2",
        parent    = base["Heading2"],
        fontName  = "Helvetica-Bold",
        fontSize  = 13,
        leading   = 17,
        textColor = ENTETE_TABLE,
        spaceBefore = 10,
        spaceAfter  = 4,
    )
    styles["h3"] = ParagraphStyle(
        "HakiliH3",
        parent    = base["Heading3"],
        fontName  = "Helvetica-BoldOblique",
        fontSize  = 11,
        leading   = 15,
        textColor = ENTETE_TABLE,
        spaceBefore = 8,
        spaceAfter  = 2,
    )

    # --- Bulle Utilisateur ---
    styles["user"] = ParagraphStyle(
        "HakiliUser",
        parent      = base["Normal"],
        fontName    = "Helvetica",
        fontSize    = 10,
        leading     = 14,
        textColor   = TEXTE_PRINCIPAL,
        backColor   = BLEU_CLAIR,
        alignment   = TA_RIGHT,
        leftIndent  = 60,
        rightIndent = 8,
        spaceBefore = 4,
        spaceAfter  = 4,
        borderPadding = (6, 8, 6, 8),
    )

    # --- Bulle Assistant ---
    styles["assistant"] = ParagraphStyle(
        "HakiliAssistant",
        parent      = base["Normal"],
        fontName    = "Helvetica",
        fontSize    = 10,
        leading     = 14,
        textColor   = TEXTE_PRINCIPAL,
        backColor   = GRIS_CLAIR,
        alignment   = TA_LEFT,
        leftIndent  = 8,
        rightIndent = 60,
        spaceBefore = 4,
        spaceAfter  = 4,
        borderPadding = (6, 8, 6, 8),
    )

    # --- Étiquette rôle ---
    styles["label_user"] = ParagraphStyle(
        "HakiliLabelUser",
        parent    = base["Normal"],
        fontName  = "Helvetica-Bold",
        fontSize  = 8,
        textColor = BLEU_PRINCIPAL,
        alignment = TA_RIGHT,
        spaceBefore = 10,
        spaceAfter  = 2,
    )
    styles["label_assistant"] = ParagraphStyle(
        "HakiliLabelAssistant",
        parent    = base["Normal"],
        fontName  = "Helvetica-Bold",
        fontSize  = 8,
        textColor = TEXTE_SECONDAIRE,
        alignment = TA_LEFT,
        spaceBefore = 10,
        spaceAfter  = 2,
    )

    # --- Citation ---
    styles["blockquote"] = ParagraphStyle(
        "HakiliBlockquote",
        parent      = base["Normal"],
        fontName    = "Helvetica-Oblique",
        fontSize    = 10,
        leading     = 14,
        textColor   = TEXTE_SECONDAIRE,
        backColor   = CITATION_FOND,
        leftIndent  = 20,
        rightIndent = 8,
        spaceBefore = 4,
        spaceAfter  = 4,
        borderPadding = (4, 8, 4, 8),
    )

    # --- Code ---
    styles["code"] = ParagraphStyle(
        "HakiliCode",
        parent    = base["Normal"],
        fontName  = "Courier",
        fontSize  = 9,
        leading   = 12,
        textColor = TEXTE_PRINCIPAL,
        backColor = HexColor("#F1F5F9"),
        leftIndent  = 8,
        rightIndent = 8,
        spaceBefore = 4,
        spaceAfter  = 4,
        borderPadding = (4, 6, 4, 6),
    )

    # --- Titre document (page de garde) ---
    styles["titre_doc"] = ParagraphStyle(
        "HakiliTitreDoc",
        parent    = base["Normal"],
        fontName  = "Helvetica-Bold",
        fontSize  = 22,
        leading   = 28,
        textColor = BLEU_PRINCIPAL,
        alignment = TA_CENTER,
        spaceAfter = 8,
    )
    styles["sous_titre_doc"] = ParagraphStyle(
        "HakiliSousTitreDoc",
        parent    = base["Normal"],
        fontName  = "Helvetica",
        fontSize  = 13,
        leading   = 18,
        textColor = TEXTE_SECONDAIRE,
        alignment = TA_CENTER,
        spaceAfter = 6,
    )
    styles["date_doc"] = ParagraphStyle(
        "HakiliDateDoc",
        parent    = base["Normal"],
        fontName  = "Helvetica",
        fontSize  = 10,
        textColor = TEXTE_SECONDAIRE,
        alignment = TA_CENTER,
        spaceAfter = 20,
    )

    return styles


class _RectangleFond(Flowable):
    """Flowable dessinant un rectangle de fond (pour les bulles de conversation)."""

    def __init__(self, largeur, hauteur, couleur, rayon=4):
        super().__init__()
        self.largeur  = largeur
        self.hauteur  = hauteur
        self.couleur  = couleur
        self.rayon    = rayon

    def draw(self):
        self.canv.saveState()
        self.canv.setFillColor(self.couleur)
        self.canv.roundRect(0, 0, self.largeur, self.hauteur, self.rayon, fill=1, stroke=0)
        self.canv.restoreState()


def _creer_table_pdf(rows: list, largeur_dispo: float) -> Table:
    """Crée un tableau ReportLab à partir des lignes parsées."""
    if not rows:
        return None

    data = []
    for ligne in rows:
        cells = [
            Paragraph(
                MarkdownParser.segments_vers_html(c["text"]) if isinstance(c.get("text"), list)
                else str(c.get("text", "")),
                ParagraphStyle(
                    "CellStyle",
                    fontName  = "Helvetica-Bold" if c.get("header") else "Helvetica",
                    fontSize  = 9,
                    leading   = 13,
                    textColor = colors.white if c.get("header") else TEXTE_PRINCIPAL,
                )
            )
            for c in ligne
        ]
        data.append(cells)

    nb_cols = max(len(r) for r in rows)
    col_width = largeur_dispo / nb_cols

    table = Table(data, colWidths=[col_width] * nb_cols, repeatRows=1)

    # Style du tableau
    ts = TableStyle([
        # En-tête
        ("BACKGROUND", (0, 0), (-1, 0), ENTETE_TABLE),
        ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
        ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",   (0, 0), (-1, 0), 9),
        # Corps
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRIS_CLAIR]),
        ("FONTNAME",   (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE",   (0, 1), (-1, -1), 9),
        # Général
        ("ALIGN",      (0, 0), (-1, -1), "LEFT"),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
        ("GRID",       (0, 0), (-1, -1), 0.5, GRIS_BORDURE),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING",   (0, 0), (-1, -1), 6),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 6),
        # Bordure externe
        ("BOX",        (0, 0), (-1, -1), 1, GRIS_BORDURE),
    ])
    table.setStyle(ts)
    return table


def _blocs_vers_flowables_pdf(blocs: list, styles: dict, role: str, largeur_dispo: float) -> list:
    """Convertit des blocs parsés en flowables ReportLab."""
    flowables = []
    style_para = styles["user"] if role == "user" else styles["assistant"]
    align = TA_RIGHT if role == "user" else TA_LEFT

    for bloc in blocs:
        btype = bloc["type"]

        if btype == "heading":
            niveau = min(bloc["level"], 3)
            clé    = f"h{niveau}"
            html   = MarkdownParser.segments_vers_html(bloc["content"])
            st     = ParagraphStyle(
                f"HeadingMsg{niveau}",
                parent    = styles[clé],
                alignment = align,
            )
            flowables.append(Paragraph(html, st))

        elif btype == "paragraph":
            html = MarkdownParser.segments_vers_html(bloc["content"])
            st   = ParagraphStyle(
                "ParaMsg",
                parent    = style_para,
                alignment = align,
            )
            flowables.append(Paragraph(html, st))

        elif btype in ("bullet_list", "ordered_list"):
            ordered = (btype == "ordered_list")
            items   = []
            for item in bloc["items"]:
                html = MarkdownParser.segments_vers_html(item)
                items.append(
                    ListItem(Paragraph(html, styles["normal"]), bulletColor=BLEU_PRINCIPAL)
                )
            lf = ListFlowable(
                items,
                bulletType  = "1" if ordered else "bullet",
                bulletColor = BLEU_PRINCIPAL,
                leftIndent  = 20,
                spaceBefore = 4,
                spaceAfter  = 4,
            )
            flowables.append(lf)

        elif btype == "blockquote":
            for ligne in bloc["content"]:
                html = MarkdownParser.segments_vers_html(ligne)
                flowables.append(Paragraph(html, styles["blockquote"]))

        elif btype == "table":
            tbl = _creer_table_pdf(bloc["rows"], largeur_dispo)
            if tbl:
                flowables.append(Spacer(1, 4))
                flowables.append(tbl)
                flowables.append(Spacer(1, 4))

        elif btype == "hr":
            flowables.append(HRFlowable(width="100%", thickness=0.5, color=GRIS_BORDURE))

        elif btype == "code_block":
            code = bloc["content"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            flowables.append(Paragraph(f'<font name="Courier">{code}</font>', styles["code"]))

        elif btype == "image":
            png = _png_depuis_source(bloc["src"])
            if png:
                largeur_px, hauteur_px = ImageReader(io.BytesIO(png)).getSize()
                largeur = min(largeur_dispo, LARGEUR_IMAGE_EXPORT_CM * cm)
                flowables.append(Spacer(1, 4))
                flowables.append(ImagePDF(io.BytesIO(png), width=largeur,
                                          height=largeur * hauteur_px / largeur_px))
                flowables.append(Spacer(1, 4))
            else:
                alt = bloc["alt"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                flowables.append(Paragraph(f"<i>(Graphique non disponible : {alt})</i>",
                                           style_para))

    return flowables


class _PiedPageNumerote:
    """Canvas maker pour le pied de page numéroté dans ReportLab."""

    def __init__(self, nb_pages=None):
        self.nb_pages = nb_pages

    def __call__(self, canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(TEXTE_SECONDAIRE)

        largeur, _ = A4
        bas = 1.2 * cm

        # Ligne de séparation
        canvas.setStrokeColor(GRIS_BORDURE)
        canvas.setLineWidth(0.5)
        canvas.line(2 * cm, bas + 14, largeur - 2 * cm, bas + 14)

        # Texte gauche
        canvas.drawString(2 * cm, bas, "Hakili Lab — Le Guichet de l'Entrepreneur")

        # Numéro de page (droite)
        page_txt = f"Page {doc.page}"
        canvas.drawRightString(largeur - 2 * cm, bas, page_txt)

        canvas.restoreState()


# =============================================================================
# EXPORT WORD — FONCTION PRINCIPALE
# =============================================================================

def generer_word(historique: list) -> bytes:
    """
    Génère un document Word professionnel à partir de l'historique de conversation.

    Args:
        historique: liste de messages {"role": str, "content": str}

    Returns:
        bytes du fichier .docx
    """
    parser = MarkdownParser()
    doc    = Document()

    # --- Configuration des marges ---
    for section in doc.sections:
        section.top_margin    = Cm(2.5)
        section.bottom_margin = Cm(2.5)
        section.left_margin   = Cm(2.5)
        section.right_margin  = Cm(2.5)

    # --- Styles ---
    _configurer_styles_word(doc)

    # --- Page de garde ---
    titre = doc.add_paragraph()
    titre.alignment = WD_ALIGN_PARAGRAPH.CENTER
    titre.paragraph_format.space_before = Pt(40)
    titre.paragraph_format.space_after  = Pt(10)
    run_t = titre.add_run("Le Guichet de l'Entrepreneur")
    run_t.bold = True
    run_t.font.size = Pt(22)
    run_t.font.color.rgb = WORD_BLEU_PRINCIPAL
    run_t.font.name = "Calibri"

    sous_titre = doc.add_paragraph()
    sous_titre.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sous_titre.paragraph_format.space_after = Pt(6)
    run_st = sous_titre.add_run("Conversation exportée automatiquement")
    run_st.font.size = Pt(13)
    run_st.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    run_st.font.name = "Calibri"

    sous_titre2 = doc.add_paragraph()
    sous_titre2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sous_titre2.paragraph_format.space_after = Pt(6)
    run_st2 = sous_titre2.add_run("Hakili Lab")
    run_st2.font.size = Pt(11)
    run_st2.bold = True
    run_st2.font.color.rgb = WORD_BLEU_PRINCIPAL
    run_st2.font.name = "Calibri"

    date_para = doc.add_paragraph()
    date_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    date_para.paragraph_format.space_after = Pt(30)
    run_date = date_para.add_run(f"Exporté le {_date_formatee()}")
    run_date.font.size = Pt(10)
    run_date.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    # Ligne de séparation
    sep = doc.add_paragraph()
    _ajouter_bordure_paragraphe(sep, "1A56DB", "8")
    sep.paragraph_format.space_after = Pt(20)

    # Statistiques
    nb_msgs = len(historique) if historique else 0
    stats = doc.add_paragraph()
    stats.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_s = stats.add_run(f"{nb_msgs} message{'s' if nb_msgs > 1 else ''} dans cette conversation")
    run_s.font.size = Pt(9)
    run_s.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    stats.paragraph_format.space_after = Pt(30)

    # Saut de page
    doc.add_page_break()

    # --- Corps de la conversation ---
    for msg_brut in (historique or []):
        msg   = _normaliser_message(msg_brut)
        role  = msg["role"]
        texte = _nettoyer_markdown(msg["content"])
        blocs = parser.parse(texte)

        _ajouter_bloc_message_word(doc, role, blocs)

    # --- Pied de page ---
    _ajouter_numeros_pages(doc)

    # --- Export en bytes ---
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# =============================================================================
# EXPORT PDF — FONCTION PRINCIPALE
# =============================================================================

def generer_pdf(historique: list) -> bytes:
    """
    Génère un document PDF professionnel à partir de l'historique de conversation.

    Args:
        historique: liste de messages {"role": str, "content": str}

    Returns:
        bytes du fichier .pdf
    """
    parser = MarkdownParser()
    buffer = io.BytesIO()

    # Marges : 2 cm
    marge = 2 * cm
    doc   = SimpleDocTemplate(
        buffer,
        pagesize     = A4,
        leftMargin   = marge,
        rightMargin  = marge,
        topMargin    = marge + 0.5 * cm,
        bottomMargin = marge + 1 * cm,
        title        = "Le Guichet de l'Entrepreneur — Conversation",
        author       = "Hakili Lab",
    )

    largeur_dispo = A4[0] - 2 * marge
    styles        = _construire_styles_pdf()
    flowables     = []

    # --- Page de garde ---
    flowables.append(Spacer(1, 2 * cm))
    flowables.append(Paragraph("Le Guichet de l'Entrepreneur", styles["titre_doc"]))
    flowables.append(Paragraph("Conversation exportée automatiquement", styles["sous_titre_doc"]))
    flowables.append(Paragraph("Hakili Lab", ParagraphStyle(
        "HakiliLab",
        parent    = styles["sous_titre_doc"],
        textColor = BLEU_PRINCIPAL,
        fontName  = "Helvetica-Bold",
        fontSize  = 11,
    )))
    flowables.append(Spacer(1, 0.3 * cm))
    flowables.append(Paragraph(f"Exporté le {_date_formatee()}", styles["date_doc"]))

    # Ligne de séparation
    flowables.append(HRFlowable(width="100%", thickness=2, color=BLEU_PRINCIPAL, spaceBefore=6, spaceAfter=6))

    # Statistiques
    nb_msgs = len(historique) if historique else 0
    flowables.append(Paragraph(
        f"{nb_msgs} message{'s' if nb_msgs > 1 else ''} dans cette conversation",
        ParagraphStyle("Stats", parent=styles["normal"], alignment=TA_CENTER, textColor=TEXTE_SECONDAIRE, fontSize=9)
    ))
    flowables.append(Spacer(1, 1 * cm))

    # Saut de page
    from reportlab.platypus import PageBreak
    flowables.append(PageBreak())

    # --- Corps de la conversation ---
    for msg_brut in (historique or []):
        msg   = _normaliser_message(msg_brut)
        role  = msg["role"]
        texte = _nettoyer_markdown(msg["content"])
        blocs = parser.parse(texte)

        # Étiquette
        label  = "▶ Vous" if role == "user" else "◀ Assistant"
        st_lbl = styles["label_user"] if role == "user" else styles["label_assistant"]
        flowables.append(Paragraph(label, st_lbl))

        # Contenu parsé
        contenu = _blocs_vers_flowables_pdf(blocs, styles, role, largeur_dispo)
        if contenu:
            flowables.extend(contenu)
        else:
            # Message vide — afficher quand même
            st = styles["user"] if role == "user" else styles["assistant"]
            flowables.append(Paragraph("(message vide)", st))

        flowables.append(Spacer(1, 0.3 * cm))

    # --- Construction du PDF ---
    pied = _PiedPageNumerote()
    doc.build(flowables, onFirstPage=pied, onLaterPages=pied)

    return buffer.getvalue()


# =============================================================================
# POINT D'ENTRÉE TEST (optionnel)
# =============================================================================

if __name__ == "__main__":
    """Test rapide du module exports.py"""

    historique_test = [
        {
            "role": "user",
            "content": "Bonjour, comment créer une entreprise au Burkina Faso ?"
        },
        {
            "role": "assistant",
            "content": """
# Création d'entreprise au Burkina Faso

Bienvenue ! Voici les étapes clés pour **créer votre entreprise** dans le cadre du droit **OHADA**.

## 1. Choisir le statut juridique

Les formes les plus courantes :

- **EI** — Entreprise Individuelle *(démarrage rapide)*
- **SARL** — Société à Responsabilité Limitée
- **SA** — Société Anonyme

## 2. Documents nécessaires

| Document | Description | Délai |
|---|---|---|
| RCCM | Registre du Commerce et du Crédit Mobilier | 3-5 jours |
| IFU | Identifiant Financier Unique | 24-48h |
| NIF | Numéro d'Identification Fiscale | 24-48h |

## 3. Étapes administratives

1. Rédiger les statuts de la société
2. Déposer le capital social à la banque
3. S'immatriculer au RCCM
4. Obtenir l'IFU et le NIF
5. Publier au *Journal Officiel*

> **Important :** Le droit OHADA uniformise les règles commerciales dans 17 pays africains, dont le Burkina Faso.

Pour plus d'informations : [CEFORE](https://www.cefore.bf)

---

Je suis disponible pour vous accompagner dans chaque étape !
"""
        },
        {
            "role": "user",
            "content": "Quel est le capital minimum pour une SARL ?"
        },
        {
            "role": "assistant",
            "content": """
## Capital minimum SARL

Depuis la révision de l'**Acte Uniforme OHADA** en 2014, le capital minimum pour une SARL a été **supprimé**.

*Vous pouvez donc créer une SARL avec 1 FCFA symbolique*, bien qu'un capital réaliste soit conseillé.

**Recommandations pratiques :**

- Capital entre **100 000 et 500 000 FCFA** pour crédibiliser l'entreprise
- Libérer au moins **1/5 du capital** à la constitution

> Consultez toujours un notaire ou un conseiller juridique pour votre situation spécifique.
"""
        }
    ]

    print("Génération du fichier Word...")
    word_bytes = generer_word(historique_test)
    with open("test_export.docx", "wb") as f:
        f.write(word_bytes)
    print(f"✅ Word généré : {len(word_bytes):,} octets")

    print("Génération du fichier PDF...")
    pdf_bytes = generer_pdf(historique_test)
    with open("test_export.pdf", "wb") as f:
        f.write(pdf_bytes)
    print(f"✅ PDF généré  : {len(pdf_bytes):,} octets")
