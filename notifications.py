"""Gestion des notifications par e-mail pour le Guichet de l'Entrepreneur."""

import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path


def envoyer_notification_suggestion(nom: str, email: str, description: str, nom_fichier: str, chemin_fichier: str = None) -> bool:
    """
    Envoie un e-mail de notification à un ou plusieurs administrateurs
    lorsqu'une suggestion de document est soumise.
    """
    try:
        # ---------------------------------------------------------------------
        # Configuration SMTP
        # ---------------------------------------------------------------------
        smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        smtp_port = int(os.getenv("SMTP_PORT", "587"))
        smtp_user = os.getenv("SMTP_USER")
        smtp_pass = os.getenv("SMTP_PASS")
        destinataires_brut = os.getenv("NOTIF_EMAIL", "")

        if not all([smtp_user, smtp_pass, destinataires_brut]):
            print("[NOTIFICATIONS] Variables SMTP manquantes — e-mail non envoyé.")
            return False

        # ---------------------------------------------------------------------
        # Parsing des destinataires
        # ---------------------------------------------------------------------
        destinataires = [
            addr.strip()
            for addr in destinataires_brut.replace(";", ",").split(",")
            if addr.strip()
        ]

        if not destinataires:
            print("[NOTIFICATIONS] Aucune adresse de notification valide trouvée.")
            return False

        # ---------------------------------------------------------------------
        # Construction du message multipart
        # ---------------------------------------------------------------------
        sujet = f"📄 Nouvelle suggestion de document — {nom or 'Anonyme'}"

        corps_html = f"""
        <html>
          <body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#2c3e50;">
            <h2 style="color:#1a5276;">Nouvelle suggestion de document</h2>
            <table style="border-collapse:collapse;width:100%;max-width:520px;">
              <tr>
                <td style="padding:10px;border:1px solid #e2e8f0;"><strong>Nom</strong></td>
                <td style="padding:10px;border:1px solid #e2e8f0;">{nom or '—'}</td>
              </tr>
              <tr>
                <td style="padding:10px;border:1px solid #e2e8f0;"><strong>E-mail</strong></td>
                <td style="padding:10px;border:1px solid #e2e8f0;">{email or '—'}</td>
              </tr>
              <tr>
                <td style="padding:10px;border:1px solid #e2e8f0;"><strong>Fichier joint</strong></td>
                <td style="padding:10px;border:1px solid #e2e8f0;">{nom_fichier}</td>
              </tr>
              <tr>
                <td style="padding:10px;border:1px solid #e2e8f0;"><strong>Description</strong></td>
                <td style="padding:10px;border:1px solid #e2e8f0;">{description or '—'}</td>
              </tr>
            </table>
            <p style="margin-top:16px;font-size:0.85rem;color:#95a5a6;">
              Le Guichet de l'Entrepreneur — Burkina Faso
            </p>
          </body>
        </html>
        """

        # Créer le message
        msg = MIMEMultipart("mixed")
        msg["Subject"] = sujet
        msg["From"] = smtp_user
        msg["To"] = ", ".join(destinataires)

        # Attacher le corps HTML
        msg.attach(MIMEText(corps_html, "html", "utf-8"))

        # ---------------------------------------------------------------------
        # AJOUTER LE FICHIER EN PIÈCE JOINTE
        # ---------------------------------------------------------------------
        if chemin_fichier and Path(chemin_fichier).exists():
            try:
                # Lire le fichier
                with open(chemin_fichier, "rb") as f:
                    part = MIMEBase("application", "octet-stream")
                    part.set_payload(f.read())
                    encoders.encode_base64(part)
                    
                    # Utiliser le nom original
                    nom_piece_jointe = nom_fichier or Path(chemin_fichier).name
                    part.add_header(
                        "Content-Disposition",
                        f"attachment; filename=\"{nom_piece_jointe}\""
                    )
                    msg.attach(part)
                    print(f"[NOTIFICATIONS] 📎 Fichier joint : {nom_piece_jointe}")
            except Exception as e:
                print(f"[NOTIFICATIONS] ⚠️ Erreur attachement : {e}")
        else:
            print(f"[NOTIFICATIONS] ⚠️ Fichier non trouvé : {chemin_fichier}")

        # ---------------------------------------------------------------------
        # Envoi
        # ---------------------------------------------------------------------
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, destinataires, msg.as_string())

        print(f"[NOTIFICATIONS] ✅ E-mail envoyé à {len(destinataires)} destinataire(s) : {', '.join(destinataires)}")
        return True

    except Exception as e:
        print(f"[NOTIFICATIONS] ❌ Erreur : {e}")
        return False