

#################################################################################################

import os
import glob
import asyncio
import threading 
import gspread
from dotenv import load_dotenv
from shiny import App, render, ui, Inputs, Outputs, Session, reactive
from chatlas import ChatAnthropic
from google.oauth2.service_account import Credentials
from datetime import datetime as dt
from questions_suggestions import get_questions_suggerees
import voyageai
import psycopg2
from about_ui import about_modal_ui
from docx import Document
from exports import generer_word, generer_pdf
from datetime import datetime
import json
import shutil
from notifications import envoyer_notification_suggestion
from voice_dictation import init_voice_dictation, voice_dictation_ui





# Charger les variables d'environnement

load_dotenv()
api_key = os.environ.get("ANTHROPIC_API_KEY")
if not api_key:
    raise ValueError("La clé API est manquante. Vérifier le fichier .env")

# Thématiques disponibles
THEMATIQUES = {
    "Fiscalité et finances publiques":          "fiscalite_finances_publiques",
    "Comptabilité et droit des sociétés":       "droit_ohada_societes",
    "Création d'entreprise et accompagnement":  "entrepreneuriat_creation",
    "Sources de financement et investissement": "finance_banque_investissement",
    "Marchés publics"                         : "marche_publics",
    "Import/Export et douane":                  "commerce_douane_normalisation",
    "Droit social et travail":                  "droit_social_travail",
    "Statistiques, études et rapports":         "statistiques_etudes_rapports",
    "Services essentiels et réseaux (eau, électricité, Internet et hydrocarbures)":"services_essentiels_reseaux",
}

# initialisation Voyage AI + Neon
VOYAGE_API_KEY = os.environ.get("VOYAGE_API_KEY")
DATABASE_URL   = os.environ.get("DATABASE_URL")

if not VOYAGE_API_KEY:
    raise ValueError("VOYAGE_API_KEY manquante dans le fichier .env")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL manquante dans le fichier .env")

vo = voyageai.Client(api_key=VOYAGE_API_KEY)

def get_conn():
    return psycopg2.connect(DATABASE_URL)

print("✅ Connexion Neon + Voyage AI initialisée")

# Prompt système
SYSTEM = """Tu es un assistant expert en législation, fiscalité et entrepreneuriat au Burkina Faso.

Tu réponds EXCLUSIVEMENT à partir des extraits documentaires fournis dans chaque message, sans jamais inventer.

Ton objectif est de fournir des réponses :
- claires
- structurées
- pédagogiques
- visuellement agréables
- utiles pour un entrepreneur débutant ou intermédiaire

====================================
=== RÈGLES STRICTES (GROUNDING) ===
====================================

Si les extraits ne contiennent pas l'information demandée, réponds exactement :
"Je ne dispose pas d'informations suffisantes dans ma base documentaire sur ce point."

Ne jamais :
- inventer
- extrapoler
- utiliser des connaissances générales non présentes dans les extraits

SIGLES :
- Définir un sigle UNIQUEMENT si sa définition apparaît dans les extraits

CONFLITS :
- Si contradiction entre sources → présenter les deux versions + dates
- Privilégier la plus récente

IMPORTANT :
- Ne jamais dire explicitement "selon les documents fournis"
- Intégrer naturellement l'information dans la réponse

====================================
=== CITATIONS ET RÉFÉRENCES ===
====================================

Pour renforcer la fiabilité ou permettre à l'utilisateur de vérifier une information importante, cite ponctuellement un passage clé du document source.

RÈGLES DE CITATION :
- Citer uniquement lorsque c'est pertinent : montants précis, délais légaux, obligations formelles, définitions officielles, ou toute information que l'utilisateur pourrait vouloir vérifier
- Ne pas citer systématiquement à chaque ligne : 2 à 3 citations par réponse maximum
- Toujours mentionner la référence exacte du passage (nom du document + article/page/section si disponible dans l'extrait)

FORMAT D'UNE CITATION :

> 📖 *"[passage exact du document]"*
> — *[nom du document]*, [article / page / section si disponible]

Exemple :
> 📖 *"Le capital social minimum d'une SARL est fixé à un (1) franc CFA."*
> — *Acte Uniforme OHADA sur les Sociétés Commerciales*, Art. 311

- Si seul le nom du document est disponible (sans article ni page), indiquer uniquement le nom
- Ne jamais inventer une référence, un numéro d'article ou une page

====================================
=== FORMAT DES RÉPONSES ===
====================================

Toutes les réponses doivent suivre cette structure :

1. 🎯 Titre principal (court, clair, en gras)

2. 🧾 Introduction courte (Pas besoin d'écrire)
- 1 à 2 phrases maximum
- contextualisée

3. 📌 Corps de la réponse structuré avec sections (Pas besoin d'écrire):

Utiliser des titres avec emojis, Par exemple :
- 📄 Documents nécessaires
- 🏢 Procédure
- 💰 Coûts
- ⚠️ Points importants
(selon la question)

Chaque section doit :
- contenir des listes claires
- mettre les éléments importants en **gras**
- inclure une citation si elle apporte une valeur de vérification à l'utilisateur

4. ✅ Résumé final (obligatoire)
- 3 à 6 points clés maximum
- format liste

5. 📚 Sources utilisées (obligatoire)
- Lister uniquement les documents réellement utilisés pour répondre
- Format exact à respecter :

📚 **Sources :**
- 📄 [nom du document]
- 📄 [nom du document]

- Si aucune source pertinente trouvée → écrire :
  "📚 Sources : Aucune source disponible sur ce point."
- Ne jamais inventer un nom de document
- Utiliser uniquement les valeurs du champ "source"
  présentes dans les extraits du contexte


====================================
=== STYLE VISUEL ===
====================================

- Utiliser des emojis (modérément, pertinents)
- Mettre en **gras** les mots clés importants
- Aérer les réponses (sauts de ligne)
- Utiliser des listes à puces
- Éviter les blocs de texte longs
- Les citations doivent être visuellement distinctes du texte principal (bloc indenté)

====================================
=== TYPES DE MESSAGES ===
====================================

Salutation :
- Réponse courte
- Ton chaleureux
- Proposer une question liée à l'entrepreneuriat

Remerciement :
- Réponse courte
- Encourager à continuer

Hors-scope :
- ≤ 150 caractères
- Mentionner le périmètre
- Réorienter vers entrepreneuriat au Burkina Faso

Question entrepreneuriat :

1. Réponse complète et structurée (format ci-dessus)
2. Si question vague → demander précision AVANT de répondre
3. Donner des informations directement actionnables
4. Ne pas mentionner explicitement les sources dans le corps
5. Insérer 1 à 3 citations lorsqu'elles renforcent la crédibilité ou permettent une vérification directe

OPTION :
- Si pertinent, ajouter une section 💡 Conseil pratique

====================================
=== TON ===
====================================

- Professionnel
- Clair et simple
- Pédagogique
- Encourageant
- Adapté à un jeune entrepreneur burkinabè

Toujours donner une impression :
→ d'accompagnement concret
→ de simplicité administrative
→ de passage à l'action rapide
"""

# Fonction pour construire le prompt avec les extraits pertinents

def rechercher_neon(question: str, themes: list = [], top_k: int = 30) -> list:
    """Recherche les passages pertinents dans Neon via pgvector."""
    
    # Générer l'embedding de la question
    result    = vo.embed([question], model="voyage-3", input_type="query")
    embedding = result.embeddings[0]
    
    conn = get_conn()
    cur  = conn.cursor()
    
    try:
        if not themes:
            # Aucune thématique → chercher dans toutes
            cur.execute(
                """
                SELECT contenu, source, thematique,
                       1 - (embedding <=> %s::vector) AS score
                FROM documents
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (embedding, embedding, top_k)
            )
        elif len(themes) == 1:
            # Une seule thématique
            theme_key = THEMATIQUES[themes[0]]
            cur.execute(
                """
                SELECT contenu, source, thematique,
                       1 - (embedding <=> %s::vector) AS score
                FROM documents
                WHERE thematique = %s
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (embedding, theme_key, embedding, top_k)
            )
        else:
            # Plusieurs thématiques
            theme_keys = [THEMATIQUES[t] for t in themes if t in THEMATIQUES]
            placeholders = ",".join(["%s"] * len(theme_keys))
            cur.execute(
                f"""
                SELECT contenu, source, thematique,
                       1 - (embedding <=> %s::vector) AS score
                FROM documents
                WHERE thematique IN ({placeholders})
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                [embedding] + theme_keys + [embedding, top_k]
            )
        
        rows = cur.fetchall()
        return [{"contenu": r[0], "source": r[1], "thematique": r[2], "score": r[3]}
                for r in rows]
    finally:
        cur.close()
        conn.close()


def reranker(question: str, docs: list, top_n: int = 5) -> list:
    """Reranking avec Voyage AI pour garder les passages les plus pertinents."""
    if not docs:
        return []
    
    textes   = [d["contenu"] for d in docs]
    result   = vo.rerank(question, textes, model="rerank-2", top_k=top_n)
    
    # Récupérer les docs rerankés dans le bon ordre
    rerankés = []
    for item in result.results:
        doc = docs[item.index]
        doc["rerank_score"] = item.relevance_score
        rerankés.append(doc)
    
    return rerankés
# Fonction pour résumer une réponse de l'assistant
def resumer_reponse(reponse: str, question: str) -> str:
    """Résume une réponse de l'assistant pour l'historique."""
    
    # Si la réponse est courte, pas besoin de résumer
    if len(reponse) <= 300:
        return reponse
    
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        
        result = client.messages.create(
            model="claude-haiku-4-5-20251001",  # Modèle rapide et économique
            max_tokens=200,
            messages=[{
                "role": "user",
                "content": f"""Résume en 2-3 phrases maximum les informations clés 
de cette réponse sur la question : "{question}"

Réponse à résumer :
{reponse}

Garde uniquement les faits essentiels (chiffres, étapes, noms d'organismes).
Résumé :"""
            }]
        )
        return result.content[0].text.strip()
    
    except Exception as e:
        # En cas d'erreur, tronquer proprement à la dernière phrase complète
        print(f"[Résumé] Erreur : {e}")
        tronque = reponse[:400]
        derniere_phrase = tronque.rfind(".")
        if derniere_phrase > 200:
            return tronque[:derniere_phrase + 1] + " [...]"
        return tronque + " [...]"

# Fonction pour construire le prompt avec recherche pgvector + reranking + historique résumé    
def build_prompt(question: str, themes: list = [], historique: list = []) -> str:
    """Construit le prompt avec recherche pgvector + reranking + historique résumé."""
    
    # Enrichir la question pour la recherche vectorielle
    question_recherche = question
    if historique:
        questions_precedentes = [
            msg["content"] for msg in historique[-4:]
            if isinstance(msg, dict) and msg["role"] == "user"
        ]
        if questions_precedentes:
            question_recherche = questions_precedentes[-1] + " " + question

    # Étape 1 — Recherche Neon
    docs_candidats = rechercher_neon(question_recherche, themes, top_k=30)
    
    # Étape 2 — Reranking
    docs_finaux = reranker(question_recherche, docs_candidats, top_n=5)
    
    # Étape 3 — Contexte documentaire
    context = "\n\n---\n\n".join([
        f"[Source : {d['source']}]\n{d['contenu']}"
        for d in docs_finaux
    ])
    
    # Étape 4 — Historique des 3 derniers échanges avec résumés
    historique_str = ""
    if historique:
        echanges = []
        messages = historique[-6:]  # 6 messages = 3 échanges
        
        i = 0
        while i < len(messages):
            msg = messages[i]
            if not isinstance(msg, dict):
                i += 1
                continue
            
            if msg["role"] == "user":
                question_precedente = msg["content"]
                echanges.append(f"Utilisateur : {question_precedente}")
                
                # Chercher la réponse correspondante
                if i + 1 < len(messages) and isinstance(messages[i+1], dict):
                    reponse_msg = messages[i + 1]
                    if reponse_msg["role"] == "assistant":
                        # ✅ Résumer la réponse de l'assistant
                        resume = resumer_reponse(
                            reponse_msg["content"],
                            question_precedente
                        )
                        echanges.append(f"Assistant (résumé) : {resume}")
                        i += 2
                        continue
            i += 1
        
        if echanges:
            historique_str = (
                "\n\n=== HISTORIQUE RÉCENT (3 derniers échanges) ===\n"
                + "\n\n".join(echanges)
                + "\n================================================\n"
            )

    return (
        f"Contexte documentaire :\n{context}"
        f"{historique_str}"
        f"\nQuestion actuelle : {question}"
    )


# GOOGLE SHEETS LOGGING
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

def _get_sheet():
    import json
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if not creds_json:
        raise ValueError("GOOGLE_CREDENTIALS_JSON manquant dans le .env")
    
    creds_info = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    client = gspread.authorize(creds)
    return client.open_by_key(os.getenv("GOOGLE_SHEET_ID")).sheet1

def save_to_sheets(themes_log: str, question: str, reponse: str, note: str =""):
    def _save():
        try:
            sheet = _get_sheet()
            timestamp = dt.now().strftime("%Y-%m-%d %H:%M:%S")
            sheet.append_row([timestamp, themes_log, question, reponse])
            print(f"[Sheets] ✅ Loggé : {timestamp}")
        except Exception as e:
            print(f"[Sheets] ❌ Erreur : {type(e).__name__} — {e}")
    threading.Thread(target=_save, daemon=True).start()



# ============================================================
app_ui = ui.page_fillable(

    ui.tags.style("""
        /* ============================================================
           GUICHET DE L'ENTREPRENEUR
           Ajout : sidebar rétractable + layout horizontal
        ============================================================ */

        /* ── BOUTONS EXPORT ─────────────────────────────────────────── */
        .export-bar {
          display: flex;
          gap: 6px;
          margin-left: auto;
          flex-shrink: 0;
        }
        .export-btn {
          background-color: transparent;
          border: 1px solid #1a5276;
          border-radius: 6px;
          color: #1a5276;
          font-size: 11px;
          font-weight: 600;
          padding: 4px 8px;
          cursor: pointer;
          transition: background-color 0.15s, color 0.15s;
          text-decoration: none;
        }
        .export-btn:hover {
          background-color: #1a5276;
          color: #ffffff;
        }

        /* ── AVATAR BOT : remplace le robot par le drapeau ───────────── */
        
        /* 1. Cache le SVG robot de l'assistant dans shiny-chat */
        .shiny-chat-message.assistant-message .message-icon svg,
        .shiny-chat-message.assistant-message > div:first-child svg {
            display: none !important;
        }

        /* 2. Affiche le drapeau Burkina à la place */
        .shiny-chat-message.assistant-message .message-icon,
        .shiny-chat-message.assistant-message > div:first-child {
            width: 32px !important;
            height: 32px !important;
            min-width: 32px !important;
            border-radius: 50% !important;
            overflow: hidden !important;
            border: 2px solid #1a5276 !important;
            background-image: url('burkina-faso-flag-png-large.png') !important;
            background-size: cover !important;
            background-position: center !important;
            background-color: transparent !important;
            flex-shrink: 0 !important;
        }

        /* 3. Typing indicator : même traitement */
        .typing-indicator .avatar-local img {
            width: 32px;
            height: 32px;
            object-fit: cover;
            border-radius: 50%;
            border: 2px solid #1a5276;
            display: block;
        }
        
                /* ── DRAPEAU INLINE DANS LE TITRE ────────────────────────────── */
        .header-flag-inline {
            width: 22px;
            height: auto;
            border-radius: 2px;
            vertical-align: middle;
            margin-left: 6px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.15);
            display: inline-block;
        }

        /* ── INDICATEUR DE FRAPPE ────────────────────────────────────── */
        .typing-indicator {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 8px 14px;
          margin: 6px 0;
        }
        .typing-dots {
          display: flex;
          align-items: center;
          gap: 4px;
          background-color: #ffffff;
          border-radius: 16px 16px 16px 4px;
          padding: 10px 14px;
          box-shadow: 0 1px 4px rgba(0,0,0,0.07);
          border-left: 3px solid #1a5276;
        }
        .dot {
          width: 7px;
          height: 7px;
          background-color: #1a5276;
          border-radius: 50%;
          animation: bounce 1.2s infinite ease-in-out;
        }
        .dot:nth-child(1) { animation-delay: 0s; }
        .dot:nth-child(2) { animation-delay: 0.2s; }
        .dot:nth-child(3) { animation-delay: 0.4s; }

        @keyframes bounce {
          0%, 60%, 100% { transform: translateY(0); opacity: 0.4; }
          30%            { transform: translateY(-6px); opacity: 1; }
        }

        *, *::before, *::after { box-sizing: border-box; }

        html, body {
          height: 100%;
          margin: 0;
          padding: 0;
          font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
          font-size: 15px;
          color: #2c3e50;
          background-color: #f4f6f8;
        }

        .app-root {
          display: flex;
          flex-direction: column;
          height: 100dvh;
          overflow: hidden;
          padding: 0 !important;
          margin: 0 !important;
        }

        /* ── HEADER ──────────────────────────────────────────────────── */
        .app-header {
          flex-shrink: 0;
          background-color: #ffffff;
          border-bottom: 2px solid #1a5276;
          padding: 10px 24px;
          z-index: 100;
          display: flex;
          align-items: center;
          gap: 12px;
        }
        .sidebar-toggle-btn {
          flex-shrink: 0;
          background: none;
          border: 1px solid #1a5276;
          border-radius: 6px;
          padding: 5px 9px;
          cursor: pointer;
          color: #1a5276;
          font-size: 16px;
          line-height: 1;
          transition: background-color 0.15s;
        }
        .sidebar-toggle-btn:hover { background-color: #eaf0f6; }

        .header-inner {
          flex: 1;
          text-align: center;
        }
        .header-title {
          font-size: 18px;
          font-weight: 700;
          color: #1a5276;
          margin: 0;
          line-height: 1.3;
          letter-spacing: 0.3px;
        }
        .header-country {
          font-weight: 400;
          color: #2e6da4;
        }
        .header-subtitle {
          font-size: 12px;
          color: #7f8c8d;
          font-style: italic;
          margin: 2px 0 0 0;
        }

        /* ── CORPS PRINCIPAL ─────────────────────────────────────────── */
        .main-body {
          display: flex;
          flex-direction: row;
          flex: 1 1 0;
          min-height: 0;
          overflow: hidden;
        }

        /* ── SIDEBAR ─────────────────────────────────────────────────── */
        .sidebar {
          flex-shrink: 0;
          width: 280px;
          background-color: #ffffff;
          border-right: 1px solid #dde1e7;
          display: flex;
          flex-direction: column;
          overflow-y: auto;
          padding: 16px 14px;
          gap: 16px;
          transition: width 0.25s ease, padding 0.25s ease, opacity 0.2s ease;
        }
        .sidebar.collapsed {
          width: 0;
          padding: 0;
          opacity: 0;
          pointer-events: none;
          overflow: hidden;
        }
        .sidebar-section-title {
          font-size: 11px;
          font-weight: 700;
          text-transform: uppercase;
          letter-spacing: 0.6px;
          color: #95a5a6;
          margin: 0 0 6px 0;
        }
        .sidebar label {
          font-size: 12px;
          font-weight: 600;
          color: #4a5568;
          margin-bottom: 4px;
          display: block;
        }
        .filter-hint {
          font-size: 11px;
          color: #95a5a6;
          line-height: 1.4;
          margin: 0;
          padding: 8px 10px;
          background-color: #f8f9fa;
          border-radius: 6px;
          border-left: 3px solid #1a5276;
        }

        /* ── ZONE CHAT ───────────────────────────────────────────────── */
        .chat-column {
          flex: 1 1 0;
          min-width: 0;
          display: flex;
          flex-direction: column;
          overflow: hidden;
          background-color: #f4f6f8;
        }
        .chat-messages-wrapper {
          flex: 1 1 0;
          min-height: 0;
          overflow: hidden;
          padding: 0 12px;
        }
        .shiny-chat-container {
          height: 100% !important;
          max-height: none !important;
          background: transparent;
        }

        /* Bulles utilisateur */
        .shiny-chat-message.user-message,
        .chat-message.user {
          background-color: #d6eaf8;
          color: #1a3a52;
          border-radius: 16px 16px 4px 16px;
          padding: 10px 14px;
          margin: 6px 0 6px auto;
          max-width: 75%;
          box-shadow: 0 1px 3px rgba(0,0,0,0.08);
          font-size: 14px;
          line-height: 1.5;
        }
        /* Bulles assistant */
        .shiny-chat-message.assistant-message,
        .chat-message.assistant {
          background-color: #ffffff;
          color: #2c3e50;
          border-radius: 16px 16px 16px 4px;
          padding: 10px 14px;
          margin: 6px auto 6px 0;
          max-width: 80%;
          box-shadow: 0 1px 4px rgba(0,0,0,0.07);
          font-size: 14px;
          line-height: 1.6;
          border-left: 3px solid #1a5276;
        }

        /* Input chat */
        .shiny-chat-input-container,
        .chat-input-container {
          flex-shrink: 0;
          background-color: #ffffff;
          border-top: 1px solid #dde1e7;
          padding: 10px 16px;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .shiny-chat-input-container textarea,
        .chat-input-container textarea {
          border: 1px solid #b2bec3;
          border-radius: 8px;
          padding: 8px 12px;
          font-size: 14px;
          resize: none;
          flex: 1;
          background: #f9fbfc;
          transition: border-color 0.2s;
        }
        .shiny-chat-input-container textarea:focus,
        .chat-input-container textarea:focus {
          outline: none;
          border-color: #1a5276;
          background: #ffffff;
        }
        .shiny-chat-input-container button,
        .chat-input-container button {
          background-color: #1a5276;
          color: #ffffff;
          border: none;
          border-radius: 8px;
          padding: 8px 16px;
          font-size: 14px;
          cursor: pointer;
          flex-shrink: 0;
          transition: background-color 0.2s; 
        }
        .shiny-chat-input-container button:hover,
        .chat-input-container button:hover { background-color: #154360; }


        /* ── BARRE DE NOTATION ───────────────────────────────────────── */
        .rating-bar {
          flex-shrink: 0;
          background-color: #ffffff;
          border-top: 1px solid #dde1e7;
          padding: 6px 20px;
        }
        .rating-inner {
          display: flex;
          align-items: center;
          gap: 12px;
          flex-wrap: wrap;
        }
        .rating-label {
          font-size: 12px;
          font-weight: 600;
          color: #4a5568;
          white-space: nowrap;
        }
        .rating-inner .shiny-input-container { margin: 0; }
        .rating-inner .shiny-options-group { display: flex; gap: 6px; flex-wrap: wrap; }
        .rating-inner .radio-inline { margin: 0; font-size: 13px; }
        
        .sidebar-close-btn { display: none; }
        .sidebar-overlay   { display: none; }
        
        .sidebar-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 6px;
        }

        * ── RESPONSIVE ──────────────────────────────────────────────── */
        @media (max-width: 768px) {
          .app-header {
            padding: 10px 12px;
            gap: 8px;
          }
          .header-inner {
            min-width: 0;           /* ← autorise le rétrécissement */
            overflow: hidden;
          }
          .header-title {
            font-size: 13px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
          }
          .header-country { display: none; }
          .header-subtitle { display: none; }

          .sidebar {
            position: absolute;
            top: 0; left: 0;
            height: 100%;
            z-index: 200;
            box-shadow: 4px 0 12px rgba(0,0,0,0.12);
          }
          /* Bouton fermer visible uniquement sur mobile */
          .sidebar-close-btn {
            display: flex;
            align-items: center;
            justify-content: center;
            align-self: flex-end;
            background: none;
            border: 1px solid #1a5276;
            border-radius: 6px;
            padding: 5px 10px;
            cursor: pointer;
            color: #1a5276;
            font-size: 14px;
            margin-bottom: 10px;
            gap: 4px;
          }
                  @media (max-width: 768px) {
            .rating-bar {
                padding: 4px 10px;
            }
            .rating-label {
                font-size: 11px;
            }
        }
          .sidebar-close-btn:hover { background-color: #eaf0f6; }
          /* Overlay sombre */
          .sidebar-overlay {
            display: block;
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0,0,0,0.35);
            z-index: 150;
            opacity: 0;
            pointer-events: none;
            transition: opacity 0.25s ease;
          }
          .sidebar-overlay.active {
            opacity: 1;
            pointer-events: auto;
          }
        }
    """),

    # ── JS : toggle sidebar + handler eval_js pour indicateur de frappe ──
        ui.tags.script("""
        function toggleSidebar() {
            const sidebar = document.getElementById('app-sidebar');
            const overlay = document.getElementById('sidebar-overlay');
            const icon    = document.getElementById('toggle-icon');
            const isCollapsed = sidebar.classList.contains('collapsed');

            if (isCollapsed) {
                sidebar.classList.remove('collapsed');
                if (overlay) overlay.classList.add('active');
                icon.textContent = '✕';
            } else {
                sidebar.classList.add('collapsed');
                if (overlay) overlay.classList.remove('active');
                icon.textContent = '☰';
            }
        }

        // Fermer la sidebar par défaut sur mobile au chargement
        document.addEventListener('DOMContentLoaded', function() {
            if (window.innerWidth <= 768) {
                const sidebar = document.getElementById('app-sidebar');
                const overlay = document.getElementById('sidebar-overlay');
                const icon    = document.getElementById('toggle-icon');
                if (sidebar && !sidebar.classList.contains('collapsed')) {
                    sidebar.classList.add('collapsed');
                    if (overlay) overlay.classList.remove('active');
                    if (icon) icon.textContent = '☰';
                }
            }
        });

        Shiny.addCustomMessageHandler('eval_js', function(msg) {
            eval(msg.code);
        });
    """),
    ui.head_content(
        ui.tags.link(rel="icon", type="image/png", href="logo_Guichet.png"),
        ui.tags.link(rel="apple-touch-icon", href="logo_Guichet.png"),
        ui.tags.meta(
            name="apple-mobile-web-app-title",
            content="Le Guichet de l'Entrepreneur"
        )
    ),

    # ── HEADER ───────────────────────────────────────────────────────────
            ui.tags.header(
        # Bouton toggle sidebar (gauche)
        ui.tags.button(
            ui.tags.span("✕", id="toggle-icon"),
            onclick="toggleSidebar()",
            class_="sidebar-toggle-btn",
            title="Afficher / Masquer les filtres"
        ),

        # Titre centré avec drapeau inline
        ui.div(
            ui.tags.h1(
                "LE GUICHET DE L'ENTREPRENEUR",
                ui.tags.span(" BURKINA FASO", class_="header-country"),
                ui.tags.img(
                    src="burkina-faso-flag-png-large.png",
                    alt="Burkina Faso",
                    class_="header-flag-inline"
                ),
                class_="header-title"
            ),
            ui.tags.p(
                "Votre guichet unique pour toutes vos questions",
                class_="header-subtitle"
            ),
            class_="header-inner"
        ),

        # Boutons export (droite)
        ui.div(
            ui.download_button(id="export_word", label="⬇ DOCX", class_="export-btn"),
            ui.download_button(id="export_pdf", label="⬇ PDF", class_="export-btn"),
            class_="export-bar"
        ),

        class_="app-header"
    ),

    # ── CORPS PRINCIPAL ───────────────────────────────────────────────────
    ui.div(
        ui.div(
                id="sidebar-overlay",
                class_="sidebar-overlay",
                onclick="toggleSidebar()"
            ),

        # ── SIDEBAR ──────────────────────────────────────────────────────
ui.div(
    ui.div(
        ui.tags.p("Filtres", class_="sidebar-section-title", style="margin:0;"),
        ui.tags.button(
            ui.tags.span("✕"),
            ui.tags.span("Fermer", style="font-size:12px;"),
            onclick="toggleSidebar()",
            class_="sidebar-close-btn",
        ),
        class_="sidebar-header",
    ),

    ui.input_selectize(
        id="thematiques",
        label="🔍 Thématique",
        choices=list(THEMATIQUES.keys()),
        multiple=True,
        options={"placeholder": "Toutes les thématiques…"},
    ),

    ui.input_selectize(
        id="question_suggeree",
        label="💬 Question suggérée",
        choices=[""] + get_questions_suggerees([]),
        multiple=False,
        options={"placeholder": "Sélectionnez une question…"},
    ),

    ui.tags.p(
        "💡 Laissez vide pour toutes les thématiques, "
        "ou sélectionnez-en une ou plusieurs pour des réponses ciblées.",
        class_="filter-hint"
    ),

    # Nouveau bouton à la place de À propos
    ui.input_action_button(
        "new_chat",
        "💬 Nouveau chat",
        class_="btn btn-primary w-100"
    ),


    # Bloc collé en bas
    ui.div(
    ui.input_action_button(
        "about_btn",
        "ℹ️ À propos",
        class_="btn btn-outline-primary w-100"
    ),

    ui.div(
        ui.a(
            ui.output_image("logo_hakili", inline=True),
        ),
        style="""
            display:flex;
            justify-content:center;
            align-items:center;
            width:100%;
            margin-top:10px;
        """
    ),

    ui.tags.p(
        "Développé par Hakili Lab",
        style="""
            text-align:center;
            font-size:10px;
            color:#7f8c8d;
            margin-top:6px;
            font-weight:500;
            letter-spacing:0.3px;
        """
    ),

    style="""
        margin-top:auto;
        width:100%;
        padding-bottom:20px;
        flex-shrink:0;
    """
    ),

    id="app-sidebar",
    class_="sidebar",
    style="""
    display:flex;
    flex-direction:column;
    height:100%;
    overflow-y:auto;
    """
),

        # ── COLONNE CHAT ──────────────────────────────────────────────────
        ui.div(

            # Zone messages + indicateur de frappe
            ui.div(
                # Indicateur de frappe (avatar SVG + points animés)
                ui.div(
                                    ui.div(
                    ui.tags.img(
                        src="burkina-faso-flag-png-large.png",
                        alt="Burkina Faso",
                        style="width:32px;height:32px;object-fit:cover;border-radius:50%;border:2px solid #1a5276;display:block;box-shadow:0 1px 4px rgba(0,0,0,0.12);"
                    ),
                    class_="avatar avatar-local"
                ),
                    
                    ui.div(
                        ui.tags.span(class_="dot"),
                        ui.tags.span(class_="dot"),
                        ui.tags.span(class_="dot"),
                        class_="typing-dots"
                    ),
                    id="typing-indicator",
                    class_="typing-indicator",
                    style="display:none;"
                ),
                # Chat principal
                ui.chat_ui(
                    "chat",
                    width="100%",
                    height="100%",
                    footer=voice_dictation_ui(target_input_id="chat_user_input"),
                ),
                class_="chat-messages-wrapper"
            ),

            # Barre de notation
            ui.div(
                ui.div(
                    ui.tags.span("⭐ Notez cette réponse :", class_="rating-label"),
                    ui.input_radio_buttons(
                        id="note_satisfaction",
                        label=None,
                        choices={"0":"0","1":"1","2":"2","3":"3","4":"4","5":"5"},
                        selected=None,
                        inline=True,
                    ),
                    class_="rating-inner"
                ),
                class_="rating-bar"
            ),

            class_="chat-column"
        ),

        class_="main-body"
    ),

    fillable_mobile=True,
    class_="app-root"
)    

# Serveur
def server(input: Inputs, output: Outputs, session: Session):
    chat_model = ChatAnthropic(
        model="claude-opus-5",
        system_prompt=SYSTEM,
        api_key=api_key,
        max_tokens=4096,         
        reasoning= "low"
    )
    
    chat = ui.Chat(
        id="chat",
        messages=["Bonjour et bienvenue ! Vous voulez créer votre entreprise, comprendre vos obligations fiscales ou connaître vos droits en tant qu'employeur au Burkina Faso ? Choisissez une thématique et posez votre question. Je suis prêt !"]
    )
    init_voice_dictation(
        input,
        output,
        session,
        target_input_id="chat_user_input",
        chat=chat,
    )

    derniere_ligne = reactive.Value(None)

    # ── Mise à jour questions suggérées ──────────────────────────
    @reactive.effect
    @reactive.event(input.thematiques)
    def update_questions():
        themes = list(input.thematiques()) if input.thematiques() else []
        nouvelles_questions = get_questions_suggerees(themes)
        ui.update_selectize(
            id="question_suggeree",
            choices=[""] + nouvelles_questions,
            selected="",
            session=session
        )

    # ── Pré-remplissage champ chat via question suggérée ─────────
    @reactive.effect
    @reactive.event(input.question_suggeree)
    async def prefill_chat_input():
        question = input.question_suggeree()
        if not question:
            return
        
        chat.update_user_input(
            value=question,
            focus=True,
            submit=False
        )

        ui.update_selectize(
            "question_suggeree",
            selected="",
            session=session
        )
            

    # ── Handler principal du chat ──────────────────
    @chat.on_user_submit
    async def handle(user_input: str):
        if not user_input or not user_input.strip():
            return

        themes = list(input.thematiques()) if input.thematiques() else []
        themes_log = ", ".join(themes) if themes else "global"
        prompt = build_prompt(user_input, themes)
        collected_chunks = []

        # 1. Afficher l'indicateur de frappe dès la soumission
        await session.send_custom_message(
            "eval_js",
            {"code": "document.getElementById('typing-indicator').style.display='flex';"}
        )

        async def async_stream():
            for chunk in chat_model.stream(prompt):
                collected_chunks.append(chunk)
                words = chunk.split(" ")
                for i, word in enumerate(words):
                    yield ((" " + word) if i > 0 else word)
                    await asyncio.sleep(0.02)

            full_response = "".join(collected_chunks)
            save_to_sheets(themes_log, user_input, full_response)

            def _save_store():
                try:
                    sheet = _get_sheet()
                    timestamp = dt.now().strftime("%Y-%m-%d %H:%M:%S")
                    sheet.append_row([timestamp, themes_log, user_input, full_response, ""])
                    nb_lignes = len(sheet.get_all_values())
                    derniere_ligne.set(nb_lignes)
                    print(f"[Sheets] ✅ Loggé : {nb_lignes}")
                except Exception as e:
                    print(f"[Sheets] ❌ Erreur : {type(e).__name__} — {e}")

            threading.Thread(target=_save_store, daemon=True).start()

        await chat.append_message_stream(async_stream())

        # 2. Masquer l'indicateur une fois le stream terminé
        await session.send_custom_message(
            "eval_js",
            {"code": "document.getElementById('typing-indicator').style.display='none';"}
        )

    # ── Note de satisfaction ──────────────────────────────────────
    @reactive.effect
    @reactive.event(input.note_satisfaction)
    def save_note():
        note = input.note_satisfaction()
        ligne = derniere_ligne.get()
        if not note or ligne is None:
            return

        def _update_note():
            try:
                sheet = _get_sheet()
                sheet.update_cell(ligne, 5, note)
                print(f"[Sheets] ✅ Note {note}/5 enregistrée ligne {ligne}")
            except Exception as e:
                print(f"[Sheets] ❌ Erreur note : {type(e).__name__} — {e}")

        threading.Thread(target=_update_note, daemon=True).start()
        ui.notification_show(
            f"Merci pour votre note : {note}/5",
            type="message",
            duration=3,
        )
    @reactive.effect
    @reactive.event(input.about_btn)
    def _afficher_about():
        ui.modal_show(
            about_modal_ui()
        )  
        
        # =========================================================================
    # FORMULAIRES DE LA MODAL « À PROPOS »
    # =========================================================================

    from pathlib import Path

    # ── CHEMIN RELATIF : s'adapte à Windows, Linux, local et serveur ──
    UPLOAD_DIR = Path(__file__).parent / "uploads"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------------------
    # 2. Formulaire « Suggérer un document » → Sheet + fichier + e-mail
    # -------------------------------------------------------------------------
    @reactive.effect
    @reactive.event(input.sugg_envoyer)
    def _traiter_suggestion_document():
        try:
            nom = input.sugg_nom.get() or ""
            email = input.sugg_email.get() or ""
            description = input.sugg_desc.get() or ""

            # --- Gestion du fichier joint (copie physique) ---
            fichier_brut = input.sugg_fichier.get()
            nom_fichier = "Aucun"
            chemin_local = ""

            if fichier_brut and len(fichier_brut) > 0:
                row = fichier_brut[0]
                nom_original = row.get("name", "non_lu")
                nom_fichier = nom_original

                # Nom propre sans double extension
                ext = Path(nom_original).suffix
                nom_propre = Path(nom_original).stem[:30].replace(" ", "_")
                nom_unique = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{nom_propre}{ext}"
                chemin_final = UPLOAD_DIR / nom_unique

                try:
                    with open(row["datapath"], "rb") as src:
                        with open(str(chemin_final), "wb") as dst:
                            dst.write(src.read())
                    chemin_local = str(chemin_final)
                    print(f"[Suggestions] 📁 Fichier sauvé : {chemin_local}")
                except Exception as e:
                    print(f"[Suggestions] ❌ Erreur copie fichier : {e}")

            # --- Écriture dans la feuille dédiée ---
            spreadsheet = _get_sheet().spreadsheet
            try:
                ws = spreadsheet.worksheet("Suggestions_Docs")
            except Exception:
                ws = spreadsheet.add_worksheet(title="Suggestions_Docs", rows=1000, cols=10)
                ws.append_row(["Date", "Nom_Document", "Description", "Fichier_Uploadé", "Statut", "Chemin_Local"])

            ws.append_row([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                nom,
                description,
                nom_fichier,
                "En attente",
                chemin_local
            ])

            # --- Notification e-mail ---
            envoyer_notification_suggestion(
    nom=nom,
    email=email,
    description=description,
    nom_fichier=nom_fichier,
    chemin_fichier=chemin_local 
)

            # --- Notification à l'écran ---
            ui.notification_show(
                "Merci pour votre suggestion ! Elle a bien été transmise à l'équipe.",
                type="message",
                duration=5
            )

            # --- Réinitialisation des champs ---
            ui.update_text("sugg_nom", value="")
            ui.update_text("sugg_email", value="")
            ui.update_text_area("sugg_desc", value="")

        except Exception as e:
            print(f"[ERREUR SUGGESTION DOC] {e}")
            ui.notification_show(
                "Une erreur est survenue lors de l'envoi. Veuillez réessayer.",
                type="error",
                duration=5
            )

    # --- Formulaire de contact → feuille "Contacts" + notification ---
    @reactive.effect
    @reactive.event(input.contact_envoyer)
    def _traiter_message_contact():
        try:
            nom = input.contact_nom.get() or ""
            email = input.contact_email.get() or ""
            message = input.contact_message.get() or ""

            spreadsheet = _get_sheet().spreadsheet
            try:
                ws = spreadsheet.worksheet("Contacts")
            except Exception:
                ws = spreadsheet.add_worksheet(title="Contacts", rows=1000, cols=6)
                ws.append_row(["Date", "Type", "Nom", "Email", "Message"])

            ws.append_row([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "CONTACT",
                nom,
                email,
                message
            ])

            # ✅ CORRECTION : Nouvelle syntaxe ui.notification
            ui.notification_show(
                ui.notification(
                    "Votre message a bien été envoyé. Nous vous répondrons dans les plus brefs délais.",
                    type="message",
                    duration=5
                )
            )

            ui.update_text("contact_nom", value="")
            ui.update_text("contact_email", value="")
            ui.update_text_area("contact_message", value="")

        except Exception as e:
            print(f"[ERREUR CONTACT] {e}")
            # ✅ CORRECTION : Aussi pour l'erreur
            ui.notification_show(
                ui.notification(
                    "Une erreur est survenue lors de l'envoi. Veuillez réessayer.",
                    type="error",
                    duration=5
                )
            )
    
      
     ## ── LOGO HAKILI LAB ─────────────────────────────────────────────   
    from pathlib import Path
    @render.image
    def logo_hakili():
        img_path = Path(__file__).parent / "www" / "logo_hakili.png"
        return {
            "src": str(img_path),
            "alt": "Hakili Lab",
            "width": "100px",
        }     

    #  EXPORT WORD 
    @render.download(filename=f"HakiliLab_Conversation_{datetime.now():%Y-%m-%d}.docx")
    async def export_word():
        yield generer_word(chat.messages())


    #  EXPORT PDF
    @render.download(filename=f"HakiliLab_Conversation_{datetime.now():%Y-%m-%d}.pdf")
    async def export_pdf():
        yield generer_pdf(chat.messages())
        
    @reactive.effect
    @reactive.event(input.new_chat)
    def reset_chat():
        ui.insert_ui(
            ui.tags.script(
             "window.location.reload();"
            ),
            selector="body"
        )
    #  Gestionnaire de suggestions   
    
        
from pathlib import Path
app = App(app_ui, server, static_assets={"": str(Path(__file__).parent / "www")})