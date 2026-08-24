from shiny import ui, reactive
from datetime import datetime as dt
import os
import shutil
from pathlib import Path

# ── CHEMIN RELATIF : marche partout (Windows, Linux, serveur) ──
UPLOAD_DIR = Path(__file__).parent / "uploads"
SHEET_TAB_NAME = "Suggestions_Docs"


# ─── UI : contenu de l'onglet ──────────────────────────────────

def suggestion_tab_ui():
    """Retourne le contenu HTML de l'onglet 'Suggérer un document'."""
    return ui.TagList(
        ui.h3("Vous souhaitez nous suggérer un document?"),
        ui.p("Vous ne trouvez pas une information qui vous intéresse? Aidez-nous à enrichir notre base de données !"),
        ui.br(),

        ui.input_text(
            "doc_name",
            "Nom du document *",
            placeholder="Ex : Code du travail Burkina 2024"
        ),

        ui.input_text_area(
            "doc_description",
            "Description (optionnelle)",
            placeholder="Dites-nous en plus sur ce document..."
        ),

        ui.input_file(
            "doc_file",
            "Uploader le fichier (PDF, Word, Excel…)",
            multiple=False,
            accept=[".pdf", ".docx", ".doc", ".txt", ".xlsx", ".pptx", ".zip"]
        ),

        ui.p(
            ui.tags.small(
                "ℹ️ Si vous n'avez pas le fichier sous la main, indiquez simplement son nom et nous le rechercherons.",
                style="color: #666;"
            )
        ),

        ui.input_action_button(
            "submit_suggestion",
            "Envoyer la suggestion",
            class_="btn btn-primary",
            style="margin-top: 10px;"
        )
    )


# ─── Logique serveur ───────────────────────────────────────────

def _ensure_upload_dir():
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return UPLOAD_DIR


def _save_to_sheets(doc_name, description, filename, has_file, chemin_complet, get_sheet_fn):
    try:
        import threading

        def _do_save():
            try:
                spreadsheet = get_sheet_fn().spreadsheet
                try:
                    worksheet = spreadsheet.worksheet(SHEET_TAB_NAME)
                except Exception:
                    worksheet = spreadsheet.add_worksheet(
                        title=SHEET_TAB_NAME, rows=1000, cols=6
                    )
                    worksheet.append_row([
                        "Date", "Nom_Document", "Description",
                        "Fichier_Uploadé", "Statut", "Chemin_Local"
                    ])

                timestamp = dt.now().strftime("%Y-%m-%d %H:%M:%S")
                worksheet.append_row([
                    timestamp,
                    doc_name,
                    description or "",
                    filename if has_file else "Non fourni",
                    "En attente",
                    str(chemin_complet) if has_file else ""
                ])
                print(f"[Suggestions] ✅ Sheets : {doc_name}")

            except Exception as e:
                print(f"[Suggestions] ❌ Sheets : {type(e).__name__} — {e}")

        threading.Thread(target=_do_save, daemon=True).start()

    except Exception as e:
        print(f"[Suggestions] ❌ Erreur thread : {e}")


def register_suggestion_handlers(input, output, session, get_sheet_fn):
    @reactive.effect
    @reactive.event(input.submit_suggestion)
    def _handle_submit():
        doc_name = input.doc_name().strip()
        description = input.doc_description().strip()
        file_info = input.doc_file()

        if not doc_name:
            ui.notification_show(
                "Veuillez indiquer le nom du document.",
                type="error",
                duration=4
            )
            return

        _ensure_upload_dir()

        saved_filename = None
        chemin_complet = None
        has_file = False

        if file_info is not None and len(file_info) > 0:
            row = file_info[0]
            
            # ── CORRECTION DOUBLE EXTENSION ──
            nom_original = row["name"]
            nom_sans_ext = Path(nom_original).stem      # "IMG_5282" (pas "IMG_5282.pdf")
            ext = Path(nom_original).suffix             # ".pdf"
            
            # Nom propre : timestamp + nom du doc (sans ext) + extension unique
            saved_filename = f"{dt.now().strftime('%Y%m%d_%H%M%S')}_{doc_name[:30].replace(' ', '_')}{ext}"
            chemin_complet = UPLOAD_DIR / saved_filename

            try:
                shutil.copy(row["datapath"], str(chemin_complet))
                has_file = True
                print(f"[Suggestions] 📁 Fichier sauvé : {chemin_complet}")
            except Exception as e:
                print(f"[Suggestions] ❌ Fichier : {e}")

        _save_to_sheets(doc_name, description, saved_filename, has_file, chemin_complet, get_sheet_fn)

        msg = "Merci ! Votre suggestion a été enregistrée."
        if has_file:
            msg += " Le fichier a été transmis à l'équipe."
        ui.notification_show(msg, type="message", duration=5)

        ui.update_text("doc_name", value="")
        ui.update_text_area("doc_description", value="")