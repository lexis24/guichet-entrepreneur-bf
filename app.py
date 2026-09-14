

#################################################################################################

import asyncio
import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from datetime import datetime as dt
from functools import lru_cache
from pathlib import Path

import gspread
from chatlas import StreamController
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials
from shiny import App, Inputs, Outputs, Session, reactive, render, ui

from about_ui import about_modal_ui
from exports import generer_pdf, generer_word
from notifications import envoyer_notification_suggestion
from questions_suggestions import get_questions_suggerees
from voice_dictation import init_voice_dictation, voice_dictation_ui

# ── Modules du projet : configuration, RAG, modèle, prompts, mode ──
import config
from config import DEFAULT_MODE, MODE_LABELS, THEMATIQUES, normaliser_mode
from models import apply_mode, create_chat_model
from mode_selector import MODE_INPUT_ID, mode_selector_ui
from rag_pipeline import preparer_requete, resumer_reponse

logger = logging.getLogger("guichet")





# Les clés d'API, les thématiques et les paramètres RAG/LLM sont
# désormais centralisés dans config.py (voir aussi rag_pipeline.py).
api_key = config.ANTHROPIC_API_KEY

print("✅ Connexion Neon + Voyage AI initialisée")

# Le prompt système du mode Assistant vit désormais dans prompts/assistant.py
# et celui du mode Coach dans prompts/coach.py.
# La recherche pgvector, le reranking et la construction du prompt vivent
# dans rag_pipeline.py (fonction unique build_prompt_for_mode).


#: Message d'accueil en texte brut. Conservé pour les exports et comme
#: repli : la version affichée à l'écran est construite par accueil_ui().
MESSAGE_ACCUEIL = (
    "Bonjour et bienvenue ! Vous voulez créer votre entreprise, comprendre vos "
    "obligations fiscales ou connaître vos droits en tant qu'employeur au "
    "Burkina Faso ? Choisissez une thématique et posez votre question. "
    "Je suis prêt !"
)

#: Trois entrées en matière proposées sur l'écran d'accueil.
#:
#: Le libellé reste court pour ne pas alourdir l'écran ; c'est l'attribut
#: `data-suggestion` qui porte la question réellement insérée dans la zone de
#: saisie. Elles sont volontairement prises dans trois thématiques
#: différentes, pour donner à voir l'étendue de la base plutôt que trois
#: variantes d'un même sujet.
PISTES_ACCUEIL = (
    ("Créer une SARL", "Quel est le coût de création d'une SARL au Burkina Faso ?"),
    ("Taux de TVA", "Quel est le taux de TVA applicable au Burkina Faso ?"),
    ("Obtenir un IFU", "Comment obtenir un numéro IFU ?"),
)


def accueil_ui():
    """Écran d'accueil du chat, affiché tant qu'aucune question n'est posée.

    Rendu par shinychat via `Chat(greeting=...)`, à l'intérieur de
    `.shiny-chat-greeting`. Il disparaît de lui-même au premier message.

    Les pistes portent la classe `suggestion`, reconnue nativement par
    shinychat : un clic recopie `data-suggestion` dans la zone de saisie,
    sans JavaScript de notre part. Le texte visible peut donc rester bref.
    """
    return ui.div(
        ui.tags.img(
            src="burkina-faso-flag-png-large.png",
            alt="",
            aria_hidden="true",
            class_="gc-accueil-embleme",
        ),
        ui.tags.h2("Bonjour et bienvenue", class_="gc-accueil-titre"),
        ui.tags.p(
            "Création d'entreprise, fiscalité, marchés publics, droit du "
            "travail : posez votre question, j'y réponds à partir des textes "
            "officiels du Burkina Faso.",
            class_="gc-accueil-texte",
        ),
        ui.div(
            *[
                ui.tags.button(
                    libelle,
                    type="button",
                    class_="suggestion gc-piste",
                    **{"data-suggestion": question},
                )
                for libelle, question in PISTES_ACCUEIL
            ],
            class_="gc-accueil-pistes",
        ),
        ui.tags.p(
            "Ou filtrez par thématique dans le panneau de gauche.",
            class_="gc-accueil-note",
        ),
        class_="gc-accueil",
    )


class _Boite:
    """Conteneur d'état de session, écrivable depuis un thread de fond.

    Utilisé là où un ``reactive.Value`` serait inapproprié : la
    journalisation Google Sheets et le résumé d'historique s'exécutent dans
    des threads, hors du contexte de session Shiny.
    """

    __slots__ = ("_valeur", "_verrou")

    def __init__(self, valeur=None):
        self._valeur = valeur
        self._verrou = threading.Lock()

    def get(self):
        with self._verrou:
            return self._valeur

    def set(self, valeur):
        with self._verrou:
            self._valeur = valeur


def _formater_sources(sources: list) -> str:
    """Rend le bloc « Sources » à partir des documents réellement utilisés.

    Volontairement sobre : un titre discret et une liste. Le modèle continue
    par ailleurs de citer ponctuellement des passages dans le corps de sa
    réponse (règles des prompts système) ; ce bloc garantit en plus que la
    liste des documents consultés est exacte et exhaustive.
    """
    if not sources:
        return ""

    lignes = ["**Sources consultées**", ""]
    for source in sources:
        annee = f" ({source['annee']})" if source.get("annee") else ""
        lignes.append(f"- {source['libelle']}{annee}")
    return "\n".join(lignes)


# GOOGLE SHEETS LOGGING
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

@lru_cache(maxsize=1)
def _get_sheet():
    """Retourne la feuille de log, en réutilisant le client gspread.

    L'authentification (parsing du JSON de service + échange OAuth) était
    auparavant refaite à CHAQUE écriture. Le client est désormais construit
    une seule fois et mémorisé.

    Note : le cache ne conserve que le client déjà authentifié, jamais les
    identifiants bruts. En cas d'échec, rien n'est mis en cache et la
    tentative suivante réessaiera — un échec réseau transitoire ne gèle donc
    pas la journalisation pour toute la durée de vie du processus.
    """
    if not config.SHEETS_ENABLED:
        raise RuntimeError(
            "Journalisation désactivée : GOOGLE_SHEET_ID ou "
            "GOOGLE_CREDENTIALS_JSON absent de l'environnement."
        )
    creds_info = json.loads(config.GOOGLE_CREDENTIALS_JSON)
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    client = gspread.authorize(creds)
    return client.open_by_key(config.GOOGLE_SHEET_ID).sheet1


def _numero_ligne_ajoutee(reponse_append) -> int | None:
    """Déduit le numéro de la ligne créée par ``append_row``.

    Auparavant, l'application appelait ``len(sheet.get_all_values())`` après
    chaque écriture : cela retéléchargeait l'INTÉGRALITÉ de la feuille pour
    ne récupérer qu'un compteur, et deux écritures simultanées pouvaient
    renvoyer le même numéro — d'où le risque d'attribuer une note à la
    mauvaise réponse.

    L'API Sheets renvoie directement la plage écrite (« Feuille1!A42:F42 ») :
    on y lit le numéro de ligne, exact par construction.
    """
    try:
        plage = reponse_append["updates"]["updatedRange"]
        return int(re.search(r"[A-Z]+(\d+)", plage.split("!")[-1]).group(1))
    except Exception:
        return None


def save_to_sheets(themes_log: str, question: str, reponse: str, note: str = "",
                   mode: str = "", on_row: callable = None):
    """Logge un échange dans Google Sheets, en tâche de fond.

    Colonnes : 1 Date | 2 Thématiques | 3 Question | 4 Réponse | 5 Note | 6 Mode.
    La colonne « Mode » est ajoutée EN FIN de ligne pour ne pas décaler la
    colonne 5 utilisée par la note de satisfaction.

    Args:
        on_row: callback optionnel recevant le numéro de la ligne écrite,
            afin que la note de satisfaction cible la bonne réponse.
    """
    if not config.SHEETS_ENABLED:
        print("[Sheets] ⏭️ Journalisation désactivée (configuration absente).")
        return

    def _save():
        try:
            sheet = _get_sheet()
            timestamp = dt.now().strftime("%Y-%m-%d %H:%M:%S")
            resultat = sheet.append_row(
                [timestamp, themes_log, question, reponse, note, mode],
                include_values_in_response=False,
            )
            ligne = _numero_ligne_ajoutee(resultat)
            if on_row is not None and ligne is not None:
                on_row(ligne)
            print(f"[Sheets] ✅ Loggé ligne {ligne} — {timestamp}")
        except Exception as e:
            print(f"[Sheets] ❌ Erreur : {type(e).__name__} — {e}")

    threading.Thread(target=_save, daemon=True).start()



# ============================================================
app_ui = ui.page_fillable(

    ui.head_content(
        ui.tags.link(rel="stylesheet", href="app.css"),
    ),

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

    # ── JS : génération (indicateur + Arrêter), copie, badge de mode ──
    # Trois comportements regroupés dans un seul contrôleur, sur le modèle
    # déjà éprouvé de mode_selector.py : observateur DÉCONNECTÉ pendant nos
    # propres écritures DOM, travail groupé dans un requestAnimationFrame,
    # et écriture uniquement si la valeur change réellement.
        ui.tags.script("""
    (() => {
        window.gcCurrentMode = "Assistant";

        // Vrai tant qu'une réponse est en cours de génération. Sert de
        // repère commun au bouton « Arrêter » et à la barre d'actions, qui
        // lisaient auparavant l'état de l'indicateur de frappe supprimé.
        window.gcGenere = false;

        const barreMode  = () => document.getElementById('gc-mode-bar');

        // ── Bouton « Arrêter » ───────────────────────────────────────
        // Créé une seule fois, logé dans la barre de mode déjà présente
        // au-dessus de la zone de saisie : aucun élément permanent
        // supplémentaire, il n'apparaît que pendant la génération.
        const construireStop = () => {
            let bouton = document.getElementById('gc-stop-btn');
            if (bouton) return bouton;
            const barre = barreMode();
            if (!barre) return null;
            bouton = document.createElement('button');
            bouton.id = 'gc-stop-btn';
            bouton.type = 'button';
            bouton.className = 'gc-stop-btn';
            bouton.hidden = true;
            bouton.title = "Arrêter la génération en cours";
            bouton.innerHTML = '<span aria-hidden="true">◼</span> Arrêter';
            bouton.addEventListener('click', (event) => {
                event.stopPropagation();
                bouton.disabled = true;
                if (window.Shiny && Shiny.setInputValue) {
                    Shiny.setInputValue('gc_stop_generation', Date.now(),
                                        {priority: 'event'});
                }
            });
            barre.appendChild(bouton);
            return bouton;
        };

        window.gcSetGenerating = (actif) => {
            window.gcGenere = !!actif;
            const bouton = construireStop();
            if (bouton) {
                bouton.hidden = !actif;
                if (actif) bouton.disabled = false;
            }
        };

        // ── Copie d'une réponse ──────────────────────────────────────
        const copier = async (bouton, message) => {
            // Le texte de la réponse vit dans `.shiny-chat-message-content`,
            // à côté de l'avatar. Copier le message entier embarquerait la
            // barre d'actions elle-même.
            const corps = message.querySelector('.shiny-chat-message-content') || message;
            const texte = (corps.innerText || '').trim();
            try {
                if (navigator.clipboard && window.isSecureContext) {
                    await navigator.clipboard.writeText(texte);
                } else {
                    // Repli pour les contextes non sécurisés (http://).
                    const zone = document.createElement('textarea');
                    zone.value = texte;
                    zone.style.position = 'fixed';
                    zone.style.opacity = '0';
                    document.body.appendChild(zone);
                    zone.select();
                    document.execCommand('copy');
                    document.body.removeChild(zone);
                }
                bouton.classList.add('copie');
                bouton.textContent = '✓ Copié';
                setTimeout(() => {
                    bouton.classList.remove('copie');
                    bouton.textContent = 'Copier';
                }, 1600);
            } catch (e) {
                bouton.textContent = 'Échec';
                setTimeout(() => { bouton.textContent = 'Copier'; }, 1600);
            }
        };

        const equiperMessages = () => {
            // Seules les réponses portent la classe `.shiny-chat-message` ;
            // les tours utilisateur sont des `.shiny-chat-user-message` et
            // n'ont donc pas de barre d'actions.
            document.querySelectorAll('#chat .shiny-chat-message').forEach(message => {
                // On teste la présence réelle de la barre plutôt qu'un
                // marqueur sur le message : shinychat re-rend ses messages
                // (React) et peut emporter notre ajout au passage. Un simple
                // drapeau `dataset` nous empêcherait alors de le reposer.
                if (message.querySelector(':scope > .gc-msg-actions')) return;
                // Pas de barre sur le message d'accueil (premier de la liste),
                // ni sur la réponse en cours de génération : c'est le dernier
                // message tant que `gcGenere` vaut vrai.
                if (!message.previousElementSibling) return;
                if (window.gcGenere && !message.nextElementSibling) return;

                const barre = document.createElement('div');
                barre.className = 'gc-msg-actions';

                const badge = document.createElement('span');
                badge.className = 'gc-msg-mode';
                badge.textContent = window.gcCurrentMode;
                barre.appendChild(badge);

                const bouton = document.createElement('button');
                bouton.type = 'button';
                bouton.className = 'gc-copy-btn';
                bouton.textContent = 'Copier';
                bouton.addEventListener('click', (event) => {
                    event.stopPropagation();
                    copier(bouton, message);
                });
                barre.appendChild(bouton);

                message.appendChild(barre);
            });
        };

        let observateur = null;
        let planifie = false;

        const rafraichir = () => {
            if (observateur) observateur.disconnect();
            try { construireStop(); equiperMessages(); }
            finally {
                if (observateur) {
                    observateur.observe(document.body, {childList: true, subtree: true});
                }
            }
        };

        const planifier = () => {
            if (planifie) return;
            planifie = true;
            requestAnimationFrame(() => { planifie = false; rafraichir(); });
        };

        observateur = new MutationObserver(planifier);
        rafraichir();
    })();
    """),
    ui.head_content(
        # favicon.png (41 Ko, 180×180) est dérivé de logo_Guichet.png, qui
        # pesait 1,74 Mo et était téléchargé à chaque chargement de page —
        # deux fois, comme icône et comme apple-touch-icon.
        ui.tags.link(rel="icon", type="image/png", href="favicon.png"),
        ui.tags.link(rel="apple-touch-icon", href="favicon.png"),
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

            # Zone messages.
            # Un indicateur de frappe maison vivait ici, hors de la liste de
            # messages de shinychat : il s'affichait donc EN HAUT du panneau,
            # détaché de la conversation, et doublait les points animés que
            # shinychat montre déjà à la place de l'avatar tant que la
            # réponse est vide. Supprimé.
            ui.div(
                # Chat principal
                ui.chat_ui(
                    "chat",
                    width="100%",
                    height="100%",
                    # Avatar de l'assistant : le drapeau, identique à celui de
                    # l'indicateur de frappe ci-dessus. On remplace l'icône à
                    # la source plutôt que de la masquer en CSS : shinychat
                    # rend un SVG de robot par défaut, et l'ancienne surcharge
                    # visait `.shiny-chat-message.assistant-message`, une
                    # classe qui n'existe pas dans shinychat (l'élément est
                    # `<shiny-chat-message>`). L'attribut est aussi porté par
                    # le conteneur, donc les messages ajoutés en cours de
                    # session en héritent.
                    icon_assistant=ui.tags.img(
                        src="burkina-faso-flag-png-large.png",
                        alt="Guichet unique",
                        class_="gc-bot-avatar",
                    ),
                    footer=ui.TagList(
                        mode_selector_ui(),
                        voice_dictation_ui(target_input_id="chat_user_input"),
                    ),
                ),
                class_="chat-messages-wrapper"
            ),

            # ── Barre d'outils du chat ───────────────────────────────
            # Emplacement STABLE du sélecteur de mode et du bouton
            # « Arrêter », rempli par JavaScript.
            #
            # Pourquoi ici et non au-dessus de la zone de saisie : dans
            # shinychat, `.shiny-chat-input` est `position: sticky` À
            # L'INTÉRIEUR de la zone de messages, elle-même en
            # `overflow: clip`. Un élément inséré juste avant cet input
            # appartient donc au flux scrollable : il n'apparaît qu'en bas
            # du défilement et se fait rogner pendant la génération.
            # Cette rangée est en dehors de la zone scrollable et reste
            # visible en permanence.
            ui.div(id="gc-toolbar", class_="gc-toolbar"),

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
    # Un seul client de chat : le prompt système est permuté selon le mode
    # actif, ce qui préserve l'intégralité des tours de conversation.
    chat_model = create_chat_model()

    # Mode utilisé lors du dernier échange (détection des basculements).
    dernier_mode = reactive.Value(DEFAULT_MODE)
    
    # Le message d'accueil passe par `greeting=` et non par `messages=` :
    # shinychat ≥ 0.7 refuse `messages=` tant que la fonctionnalité
    # d'historique est active (un message de démarrage n'a pas de tour à
    # enregistrer), et l'application plantait au démarrage en conteneur.
    # `greeting=` est le paramètre prévu pour ce cas, présent depuis 0.6 :
    # le texte s'affiche sans entrer dans l'historique du modèle ni dans les
    # exports Word/PDF, ce qui est de toute façon le comportement voulu.
    chat = ui.Chat(id="chat", greeting=accueil_ui())
    init_voice_dictation(
        input,
        output,
        session,
        target_input_id="chat_user_input",
        chat=chat,
    )

    # Ces deux états sont écrits depuis des threads de fond (journalisation
    # Google Sheets, résumé d'historique) et ne pilotent aucun rendu : un
    # conteneur verrouillé est plus sûr qu'un reactive.Value, dont l'écriture
    # hors du contexte de session n'est pas garantie par Shiny.
    derniere_ligne = _Boite(None)

    # Historique conversationnel destiné au PIPELINE RAG.
    # Chaque entrée : {"question": ..., "resume": ...}. Le résumé est produit
    # UNE SEULE FOIS, juste après la réponse concernée, puis réutilisé tel
    # quel aux tours suivants — au lieu de re-résumer les 3 derniers échanges
    # à chaque question.
    historique_rag = _Boite([])

    # Contrôleur d'interruption du flux (bouton « Arrêter »).
    # Réutilisable d'un flux à l'autre via .reset().
    stream_controller = StreamController()

    # Horodatage des questions posées, pour la limite de débit par session.
    horodatages_questions: list = []

    def _limite_debit_atteinte() -> bool:
        """Fenêtre glissante d'une heure, propre à cette session Shiny."""
        maintenant = time.monotonic()
        fenetre = config.RATE_LIMIT_WINDOW_SECONDS
        horodatages_questions[:] = [
            t for t in horodatages_questions if maintenant - t < fenetre
        ]
        if len(horodatages_questions) >= config.RATE_LIMIT_MAX_QUESTIONS:
            return True
        horodatages_questions.append(maintenant)
        return False

    async def _basculer_generation(actif: bool, mode_label: str = None):
        """Affiche/masque l'indicateur de frappe et le bouton « Arrêter ».

        Transmet aussi le mode courant au client, qui l'appose comme repère
        discret sur la réponse à venir.
        """
        etat = "true" if actif else "false"
        code = ""
        if mode_label:
            code += f"window.gcCurrentMode = {json.dumps(mode_label)};"
        code += f"window.gcSetGenerating && gcSetGenerating({etat});"
        await session.send_custom_message("eval_js", {"code": code})

    def _mode_actif() -> str:
        """Source de vérité unique du mode conversationnel."""
        return normaliser_mode(input[MODE_INPUT_ID]() if MODE_INPUT_ID in input else None)

    # ── Mise à jour questions suggérées (thématiques + mode) ─────
    #
    # Le mode n'est écouté QUE s'il est réellement sélectionnable. Sinon
    # (mode Coach désactivé : le sélecteur n'est pas rendu) `input.chat_mode`
    # n'est jamais défini, et le lire lève une SilentException qui annule
    # l'effet ENTIER — thématiques comprises. Les questions suggérées
    # cessaient alors de suivre la thématique choisie, en déploiement
    # uniquement, ce qui rendait le symptôme invisible en local.
    _declencheurs = [input.thematiques]
    if len(config.MODES) > 1:
        _declencheurs.append(input[MODE_INPUT_ID])

    @reactive.effect
    @reactive.event(*_declencheurs)
    def update_questions():
        themes = list(input.thematiques()) if input.thematiques() else []
        nouvelles_questions = get_questions_suggerees(themes, mode=_mode_actif())
        ui.update_selectize(
            id="question_suggeree",
            choices=[""] + nouvelles_questions,
            selected="",
            session=session
        )

    # ── Notification discrète lors d'un changement de mode ───────
    # L'effet n'est CRÉÉ que s'il a un objet : sans sélecteur de mode,
    # l'input n'existe pas et aucune bascule n'est possible.
    if len(config.MODES) > 1:

        @reactive.effect
        @reactive.event(input[f"{MODE_INPUT_ID}_changed"])
        def _notifier_changement_mode():
            mode = _mode_actif()
            ui.notification_show(
                f"Mode {MODE_LABELS[mode]} activé",
                type="message",
                duration=3,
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
            

    # ── Interruption de la génération ─────────────────────────────
    @reactive.effect
    @reactive.event(input.gc_stop_generation)
    def _arreter_generation():
        """Interruption COOPÉRATIVE et réelle du flux en cours.

        ``StreamController.cancel()`` arrête chatlas après le fragment
        courant ; la réponse partielle est conservée dans l'historique du
        modèle. Il ne s'agit donc pas d'un faux bouton qui se contenterait
        de masquer un flux qui continue en arrière-plan.
        """
        stream_controller.cancel()

    # ── Handler principal du chat ──────────────────
    @chat.on_user_submit
    async def handle(user_input: str):
        if not user_input or not user_input.strip():
            return

        # ── Garde-fous d'entrée ──────────────────────────────────
        user_input = user_input.strip()
        if len(user_input) > config.MAX_QUESTION_LENGTH:
            ui.notification_show(
                f"Votre question dépasse {config.MAX_QUESTION_LENGTH} caractères. "
                "Merci de la reformuler plus brièvement.",
                type="warning",
                duration=6,
            )
            return

        if _limite_debit_atteinte():
            ui.notification_show(
                f"Vous avez atteint la limite de {config.RATE_LIMIT_MAX_QUESTIONS} "
                "questions par heure. Merci de réessayer un peu plus tard.",
                type="warning",
                duration=8,
            )
            return

        themes = list(input.thematiques()) if input.thematiques() else []
        themes_log = ", ".join(themes) if themes else "global"

        # ── Routage du mode ──────────────────────────────────────
        mode = _mode_actif()
        mode_precedent = dernier_mode.get()
        # L'historique est porté par chatlas (tours de conversation) ; le
        # prompt système est simplement permuté, sans réinitialisation.
        conversation_commencee = len(chat_model.get_turns()) > 0
        apply_mode(chat_model, mode)
        dernier_mode.set(mode)
        mode_log = MODE_LABELS[mode]

        stream_controller.reset()
        await _basculer_generation(True, mode_label=mode_log)

        flux_lance = False
        try:
            # ── Pipeline RAG ─────────────────────────────────────
            # Exécuté dans un thread : embedding Voyage, requête Neon et
            # reranking sont des appels réseau SYNCHRONES. Les laisser dans
            # la coroutine figeait la boucle d'événements — donc TOUS les
            # utilisateurs connectés — pendant 1 à 3 secondes par question.
            try:
                resultat = await asyncio.to_thread(
                    preparer_requete,
                    user_input,
                    themes,
                    historique_rag.get(),
                    mode=mode,
                    mode_precedent=mode_precedent,
                    conversation_commencee=conversation_commencee,
                )
            except Exception:
                logger.exception("Échec du pipeline RAG")
                await chat.append_message(
                    "Une erreur temporaire est survenue lors de la recherche "
                    "documentaire. Veuillez réessayer dans quelques instants."
                )
                return

            # ── Aucun passage suffisamment pertinent ─────────────
            # On ne sollicite pas le modèle : cela supprime tout risque de
            # réponse juridique fabriquée et économise un appel.
            if resultat.aucun_resultat:
                await chat.append_message(config.MESSAGE_AUCUN_RESULTAT)
                save_to_sheets(
                    themes_log,
                    user_input,
                    config.MESSAGE_AUCUN_RESULTAT,
                    mode=mode_log,
                    on_row=derniere_ligne.set,
                )
                return

            collected_chunks = []

            # ATTENTION — ``append_message_stream`` exécute le générateur
            # ci-dessous en TÂCHE DE FOND (reactive.extended_task) et rend la
            # main immédiatement. Tout ce qui doit se produire APRÈS la
            # réponse complète (journalisation, historique, arrêt de
            # l'indicateur) doit donc vivre DANS le générateur : du code placé
            # après l'appel s'exécuterait alors que rien n'a encore été
            # généré.
            async def async_stream():
                try:
                    async for chunk in await chat_model.stream_async(
                        resultat.prompt, controller=stream_controller
                    ):
                        collected_chunks.append(chunk)
                        # Effet de frappe : restitution mot à mot.
                        mots = chunk.split(" ")
                        for i, mot in enumerate(mots):
                            yield ((" " + mot) if i > 0 else mot)
                            await asyncio.sleep(config.STREAM_WORD_DELAY)

                    # ── Bloc « Sources » construit côté Python ───
                    # Établi à partir des passages RÉELLEMENT transmis au
                    # modèle : il ne peut être ni oublié ni inventé par la
                    # génération. Émis dans le même message pour que la
                    # copie et les exports l'embarquent.
                    bloc_sources = _formater_sources(resultat.sources)
                    if bloc_sources and collected_chunks:
                        yield "\n\n---\n\n" + bloc_sources

                except Exception:
                    logger.exception("Échec de la génération")
                    yield (
                        "\n\n_Une erreur temporaire est survenue lors du "
                        "traitement de votre demande. Veuillez réessayer._"
                    )

                finally:
                    # Arrêt de l'indicateur et du bouton « Arrêter », quoi
                    # qu'il arrive : fin normale, erreur ou interruption.
                    await _basculer_generation(False)

                    full_response = "".join(collected_chunks)
                    if full_response.strip():
                        # Journalisation : UNE SEULE écriture.
                        # (auparavant save_to_sheets() ET _save_store()
                        # écrivaient chacun une ligne.)
                        save_to_sheets(
                            themes_log,
                            user_input,
                            full_response,
                            mode=mode_log,
                            on_row=derniere_ligne.set,
                        )
                        _memoriser_echange(user_input, full_response)

            flux_lance = True
            await chat.append_message_stream(async_stream())

        finally:
            # Si aucun flux n'a démarré (erreur RAG, repli sans résultat),
            # personne ne masquera l'indicateur : on s'en charge ici.
            if not flux_lance:
                await _basculer_generation(False)

    def _memoriser_echange(question: str, reponse: str):
        """Ajoute l'échange à l'historique RAG, résumé une seule fois.

        Le résumé (modèle rapide) est calculé en tâche de fond juste après
        la réponse, puis réutilisé tel quel aux tours suivants : un appel
        par réponse au lieu d'un appel par échange à chaque question.
        """

        def _travail():
            try:
                resume = resumer_reponse(reponse, question)
            except Exception:
                logger.exception("Échec du résumé d'historique")
                resume = reponse[:400]

            courant = list(historique_rag.get())
            courant.append({"question": question, "resume": resume})
            historique_rag.set(courant[-config.HISTORY_MAX_EXCHANGES :])

        threading.Thread(target=_travail, daemon=True).start()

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
    @render.image
    def logo_hakili():
        img_path = Path(__file__).parent / "www" / "logo_hakili.png"
        return {
            "src": str(img_path),
            "alt": "Hakili Lab",
            "width": "100px",
        }     

    #  EXPORT WORD
    # La génération (parsing Markdown, tableaux, mise en page) prend
    # plusieurs secondes sur une longue conversation : elle est déportée
    # dans un thread pour ne pas figer la boucle d'événements, et une
    # notification discrète évite les clics répétés.
    @render.download(filename=f"HakiliLab_Conversation_{datetime.now():%Y-%m-%d}.docx")
    async def export_word():
        ui.notification_show(
            "Génération du document Word en cours…", type="message", duration=3
        )
        yield await asyncio.to_thread(generer_word, chat.messages())

    #  EXPORT PDF
    @render.download(filename=f"HakiliLab_Conversation_{datetime.now():%Y-%m-%d}.pdf")
    async def export_pdf():
        ui.notification_show(
            "Génération du PDF en cours…", type="message", duration=3
        )
        yield await asyncio.to_thread(generer_pdf, chat.messages())

    # ── Nouveau chat ─────────────────────────────────────────────────
    @reactive.effect
    @reactive.event(input.new_chat)
    async def reset_chat():
        """Réinitialise la conversation SANS recharger la page.

        AVANT : ``window.location.reload()`` retéléchargeait toute
        l'application (CSS, JS, images, vidéo du « À propos »).

        MAINTENANT : on vide l'affichage, les tours du modèle, l'historique
        RAG et les filtres. L'état Shiny (dictée, sélecteur de mode,
        abonnements) est préservé — rien n'est détruit ni recréé.
        """
        stream_controller.cancel()

        # Le greeting SURVIT à clear_messages() : il est conservé tant que
        # `greeting=True` n'est pas demandé. Inutile — et nuisible — de le
        # ré-ajouter ensuite, il s'afficherait en double.
        await chat.clear_messages()
        chat_model.set_turns([])

        historique_rag.set([])
        derniere_ligne.set(None)
        dernier_mode.set(_mode_actif())

        ui.update_selectize("thematiques", selected=[], session=session)
        ui.update_selectize("question_suggeree", selected="", session=session)
        ui.update_radio_buttons("note_satisfaction", selected=None, session=session)

        await _basculer_generation(False)

    #  Gestionnaire de suggestions


app = App(app_ui, server, static_assets={"": str(Path(__file__).parent / "www")})