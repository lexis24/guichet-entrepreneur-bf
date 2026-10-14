

#################################################################################################

import asyncio
import gzip
import json
import logging
import math
import os
import re
import shutil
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
from shiny import App, Inputs, Outputs, Session, reactive, render, req, ui
from shiny.bookmark import BookmarkState, RestoreState
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from about_ui import about_modal_ui
from exports import generer_pdf, generer_word
from notifications import envoyer_notification_suggestion
from questions_suggestions import get_cas_pratiques, get_questions_suggerees
from voice_dictation import init_voice_dictation, voice_dictation_ui

# ── Modules du projet : configuration, RAG, modèle, prompts, mode ──
import config
from config import DEFAULT_MODE, MODE_LABELS, THEMATIQUES, normaliser_mode
from models import apply_mode, create_chat_model
from mode_selector import MODE_INPUT_ID, mode_selector_ui
from rag_pipeline import preparer_requete, resumer_reponse

# ── Outils de calcul, graphiques et panneau interactif ──
from graphiques_interactifs import (
    DOSSIER_PLOTLY_JS, FICHIER_LOCALE_FR, FICHIER_PLOTLY_JS,
    URL_LOCALE_FR, construire_figure, figure_vers_html,
    tableau_vers_dataframe, tableau_vers_html, url_plotly_js,
)
from outils_graphiques import FiltreMarqueursStream, obtenir_png, obtenir_specification
from outils_registre import JournalOutils, enregistrer_outils
from prompts.outils import INSTRUCTIONS_OUTILS, REPERE_INSTRUCTIONS_OUTILS

logger = logging.getLogger("guichet")





# Les clés d'API, les thématiques et les paramètres RAG/LLM sont
# désormais centralisés dans config.py (voir aussi rag_pipeline.py).
api_key = config.ANTHROPIC_API_KEY

print("✅ Connexion Neon + Voyage AI initialisée")

# Le prompt système du mode Assistant vit désormais dans prompts/assistant.py
# et celui du mode Coach dans prompts/coach.py.
# La recherche pgvector, le reranking et la construction du prompt vivent
# dans rag_pipeline.py (fonction unique build_prompt_for_mode).


#: Message d'accueil, également réutilisé par le bouton « Nouveau chat ».
MESSAGE_ACCUEIL = (
    "Bonjour et bienvenue ! Vous voulez créer votre entreprise, comprendre vos "
    "obligations fiscales ou connaître vos droits en tant qu'employeur au "
    "Burkina Faso ? Choisissez une thématique et posez votre question. "
    "Je suis prêt !"
)

#: Texte du menu « Cas pratique » quand des cas sont disponibles.
PLACEHOLDER_CAS_PRATIQUE = "Choisissez un calcul à essayer…"


def url_statique(nom: str) -> str:
    """URL d'un fichier de www/, suffixée par sa date de modification.

    Les fichiers statiques sont servis SANS en-tête « Cache-Control » : le
    navigateur applique alors sa propre durée de conservation, souvent
    plusieurs heures. Après un déploiement, la page arrivait donc avec le
    nouveau HTML et l'ANCIENNE feuille de style — d'où les deux titres
    superposés et les boutons d'export non mis en forme.

    Le suffixe change dès que le fichier change : le navigateur retélécharge
    la nouvelle version, et seulement dans ce cas.
    """
    chemin = Path(__file__).resolve().parent / "www" / nom
    try:
        version = int(chemin.stat().st_mtime)
    except OSError:  # pragma: no cover - fichier absent : pas de suffixe
        return nom
    return f"{nom}?v={version}"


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


def decrire_coupure(faits) -> str:
    """Résume une coupure de connexion en une ligne de journal.

    Les faits viennent du navigateur, après coup : ils ne sont donc ni
    garantis ni complets, et la cause annoncée reste « probable ».

    Codes de fermeture du WebSocket :
      1006 — fermeture brutale, sans échange : réseau coupé, onglet gelé
             par le système, proxy ;
      1011 — le serveur n'a plus reçu de réponse aux pings (uvicorn) ;
      1001 / 1012 — arrêt ou redémarrage du serveur (le navigateur envoie
             aussi 1001 en quittant la page, mais ces départs-là ne sont
             pas notés : voir « JS : perte de connexion »).
    """
    if not isinstance(faits, dict):
        return "Coupure signalée, détails illisibles"

    def nombre(cle):
        valeur = faits.get(cle)
        if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
            return None
        # json.loads accepte NaN et Infinity : int() lèverait une exception.
        return int(valeur) if math.isfinite(valeur) else None

    code = nombre("code")
    masque = nombre("masque_s")
    # navigator.onLine (« en_ligne », « hors_ligne_s ») n'est pas fiable :
    # sur iPhone, il reste vrai sans réseau (constaté en production le
    # 2026-10-14). La preuve fiable vient des sondes /ping lancées après la
    # coupure : un échec réseau (injoignable_s) prouve une perte de réseau,
    # une erreur HTTP (serveur_hs_s) prouve au contraire que le réseau
    # fonctionnait et que le serveur ou le proxy ne répondait pas. Un
    # serveur arrêté brutalement (sans code 1012) donne aussi injoignable_s :
    # les logs montrent alors son redémarrage.
    hors_ligne = nombre("hors_ligne_s")
    injoignable = nombre("injoignable_s")
    serveur_hs = nombre("serveur_hs_s")
    en_ligne = faits.get("en_ligne") is not False

    if code in (1001, 1012):
        cause = "arrêt ou redémarrage du serveur"
    elif code == 1011:
        cause = "le serveur ne recevait plus de réponse du navigateur (ping)"
    elif serveur_hs is not None:
        cause = "serveur ou proxy en panne (le réseau de l'utilisateur fonctionnait)"
    elif not en_ligne or hors_ligne is not None or injoignable is not None:
        cause = "réseau coupé côté utilisateur"
    elif masque is not None and masque >= 10:
        cause = "onglet en arrière-plan ou appareil en veille"
    elif faits.get("reseau_change") is True:
        cause = "changement de réseau (Wi-Fi, données mobiles)"
    else:
        cause = "coupure réseau passagère ou proxy"

    details = [f"code {code if code is not None else 'inconnu'}"]
    details.append("en ligne à la détection" if en_ligne else "hors ligne à la détection")
    if hors_ligne is not None:
        details.append(f"réseau perdu pendant {hors_ligne} s")
    if injoignable is not None:
        details.append(f"serveur injoignable pendant {injoignable} s")
    if serveur_hs is not None:
        details.append(f"serveur en erreur pendant {serveur_hs} s")
    if masque is not None:
        details.append(f"onglet masqué pendant {masque} s")
    if isinstance(faits.get("type_reseau"), str):
        # Valeur libre venue du client : rien qui puisse forger une ligne de
        # journal (retour à la ligne, caractères de contrôle).
        reseau = re.sub(r"[^0-9a-z-]", "", faits["type_reseau"].lower())[:10]
        if reseau:
            details.append(f"réseau {reseau}")
    details.append("mobile" if faits.get("mobile") is True else "ordinateur")
    duree = nombre("duree_session_s")
    if duree is not None:
        details.append(f"session de {duree // 60} min {duree % 60} s")
    retour = nombre("retour_apres_s")
    if retour is not None:
        details.append(f"retour {retour} s plus tard")

    return f"Coupure — cause probable : {cause} ({', '.join(details)})"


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


def _ajouter_instructions_outils(modele) -> None:
    """Ajoute les consignes d'outils au prompt système du mode actif.

    apply_mode() remet le prompt du mode à chaque question : l'ajout est donc
    refait à chaque tour, le repère évitant tout doublon.
    """
    actuel = modele.system_prompt or ""
    if REPERE_INSTRUCTIONS_OUTILS not in actuel:
        modele.system_prompt = f"{actuel}\n\n{INSTRUCTIONS_OUTILS}"


def _est_bloc_genere(texte: str) -> bool:
    """Vrai si le texte contient un graphique ou un tableau issu d'un marqueur.

    Un tel bloc est envoyé d'un seul tenant : découpé mot à mot, le Markdown
    de l'image s'afficherait cassé pendant la frappe.
    """
    return ("](data:image/png;base64," in texte or "](graphique/" in texte
            or "](#interactif-" in texte)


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
                   mode: str = "", outils: str = "", on_row: callable = None):
    """Logge un échange dans Google Sheets, en tâche de fond.

    Colonnes : 1 Date | 2 Thématiques | 3 Question | 4 Réponse | 5 Note |
    6 Mode | 7 Outils (outils appelés, dans l'ordre). La réponse est
    journalisée AVEC les marqueurs [[GRAPHIQUE:…]] et non avec les images
    base64 (limite de 50 000 caractères par cellule).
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
                [timestamp, themes_log, question, reponse, note, mode, outils],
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
        ui.tags.link(rel="stylesheet", href=url_statique("app.css")),
        # plotly.js n'est PLUS chargé avec la page : voir gcChargerPlotly()
        # dans le script du panneau interactif.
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

        // Menu « Exporter » (mobile) : ouvre / ferme le choix Word / PDF.
        // Un toucher ailleurs ou le choix d'un format le referme.
        function gcBasculerExport(event) {
            event.stopPropagation();
            const barre = document.getElementById('gc-export-bar');
            const ouvert = barre.classList.toggle('ouvert');
            barre.querySelector('.export-toggle').setAttribute('aria-expanded', String(ouvert));
        }
        function gcFermerExport() {
            const barre = document.getElementById('gc-export-bar');
            if (!barre || !barre.classList.contains('ouvert')) return;
            barre.classList.remove('ouvert');
            barre.querySelector('.export-toggle').setAttribute('aria-expanded', 'false');
        }
        document.addEventListener('click', function(event) {
            if (event.target.closest('.export-toggle')) return;
            gcFermerExport();
        });
        document.addEventListener('keydown', function(event) {
            if (event.key === 'Escape') gcFermerExport();
        });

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

    # ── JS : reprise de la conversation après une coupure ────────────────
    # Après chaque réponse, le serveur enregistre la conversation (voir
    # « Reprise de la conversation » dans server()) et transmet son
    # identifiant, que le navigateur garde dans le sessionStorage de
    # l'onglet. Il survit à un rechargement (coupure réseau) mais disparaît
    # à la fermeture de l'onglet : sur un ordinateur partagé (cybercafé), la
    # personne suivante ne retrouve pas la conversation. Un cookie « de
    # session » ne convient pas : il vit jusqu'à la fermeture du NAVIGATEUR,
    # et Chrome le conserve même au-delà avec « Reprendre là où vous en
    # étiez ».
    #
    # Shiny ne sait restaurer une session qu'à partir de l'adresse
    # (« ?_state_id_=… »), qu'il lit au démarrage. Ce script, exécuté AVANT
    # lui, y glisse l'identifiant mémorisé, puis l'efface dès la session
    # ouverte. L'adresse visible reste donc guichet.hakililab.com : la
    # copier pour partager le site ne partage jamais une conversation.
    ui.tags.script("""
    (() => {
        const CLE = 'gcReprise';

        // sessionStorage peut être indisponible (navigation privée de
        // certains navigateurs) : la reprise est alors simplement inactive.
        const lire = () => {
            try {
                const id = sessionStorage.getItem(CLE);
                return /^[0-9a-f]{16}$/.test(id || '') ? id : null;
            } catch (e) { return null; }
        };

        window.gcReprise = {
            memoriser: (id) => { try { sessionStorage.setItem(CLE, id); } catch (e) {} },
            oublier: () => { try { sessionStorage.removeItem(CLE); } catch (e) {} },
            existe: () => lire() !== null,
        };

        const id = lire();
        const params = new URLSearchParams(location.search);
        if (id && !params.has('_state_id_')) {
            params.set('_state_id_', id);
            history.replaceState(history.state, '',
                location.pathname + '?' + params + location.hash);
        }

        $(document).one('shiny:sessioninitialized', () => {
            const p = new URLSearchParams(location.search);
            if (!p.has('_state_id_')) return;
            p.delete('_state_id_');
            const reste = p.toString();
            history.replaceState(history.state, '',
                location.pathname + (reste ? '?' + reste : '') + location.hash);
        });
    })();
    """),

    # ── JS : perte de connexion ──────────────────────────────────────────
    # Un téléphone qui se met en veille, passe de la 4G au Wi-Fi ou change
    # d'application ferme la liaison avec le serveur. Shiny pose alors un
    # voile gris SANS rien expliquer et ne se reconnecte pas (Shiny for
    # Python ne sait pas rattacher une nouvelle liaison à une session
    # existante) : l'application semblait plantée. La conversation est
    # restaurée au rechargement, jusqu'à la dernière réponse terminée.
    #
    # Le panneau se limite à « Connexion interrompue » ; la cause est écrite
    # dans les journaux du serveur. Une liaison coupée ne peut plus rien
    # transmettre : le navigateur note donc les faits au moment de la
    # coupure (localStorage) et les envoie à la session suivante, dans
    # l'input « gc_coupure » (voir _journaliser_coupure dans server()).
    ui.tags.script("""
    (() => {
        const CLE_DERNIERE_RECHARGE = 'gcDerniereRecharge';
        const DELAI_ENTRE_RECHARGES = 60000;   // garde-fou anti-boucle
        const CLE_COUPURE = 'gcDerniereCoupure';

        // ── Faits observés, pour le diagnostic de la coupure ──
        const ouverture = Date.now();
        let fermeture = null;                  // code du WebSocket fermé
        let reseauChange = false;
        // Quitter ou recharger la page ferme aussi la liaison (code 1001) :
        // ce n'est pas une coupure, rien n'est noté.
        let depart = false;
        window.addEventListener('pagehide', () => { depart = true; });
        if (navigator.connection && navigator.connection.addEventListener) {
            navigator.connection.addEventListener('change', () => { reseauChange = true; });
        }

        // Durée de la dernière perte de réseau signalée par le navigateur,
        // gardée même si la coupure est détectée après le retour du réseau.
        // L'indicateur est relu toutes les 2 s, les événements
        // online/offline n'étant pas émis par tous les navigateurs. Il reste
        // peu fiable (sur iPhone, onLine reste vrai sans réseau) : la preuve
        // fiable vient des sondes /ping (voir sonderServeur).
        let debutHorsLigne = navigator.onLine === false ? Date.now() : null;
        let dernierHorsLigne = null;           // { duree, fin } en ms
        const passerHorsLigne = () => {
            if (debutHorsLigne === null) debutHorsLigne = Date.now();
        };
        const repasserEnLigne = () => {
            if (debutHorsLigne === null) return;
            const maintenant = Date.now();
            dernierHorsLigne = { duree: maintenant - debutHorsLigne, fin: maintenant };
            debutHorsLigne = null;
        };
        window.addEventListener('offline', passerHorsLigne);
        window.addEventListener('online', repasserEnLigne);
        setInterval(() => (navigator.onLine ? repasserEnLigne() : passerHorsLigne()), 2000);
        const dureeHorsLigne = (maintenant) => {
            if (debutHorsLigne !== null) return maintenant - debutHorsLigne;
            if (dernierHorsLigne && maintenant - dernierHorsLigne.fin < 60000) return dernierHorsLigne.duree;
            return null;
        };

        // Au réveil d'un téléphone, l'onglet redevient visible AVANT que la
        // coupure soit détectée : on garde donc la durée de la dernière mise
        // en arrière-plan, pas seulement celle en cours.
        let debutMasque = document.hidden ? Date.now() : null;
        let dernierMasque = null;              // { duree, fin } en ms
        document.addEventListener('visibilitychange', () => {
            const maintenant = Date.now();
            if (document.hidden) {
                debutMasque = maintenant;
            } else if (debutMasque !== null) {
                dernierMasque = { duree: maintenant - debutMasque, fin: maintenant };
                debutMasque = null;
            }
        });
        const dureeMasque = (maintenant) => {
            if (debutMasque !== null) return maintenant - debutMasque;
            if (dernierMasque && maintenant - dernierMasque.fin < 15000) return dernierMasque.duree;
            return null;
        };

        // Identifiant de l'onglet : localStorage est commun à tous les
        // onglets, chacun ne transmet que ses propres coupures.
        const ONGLET = (() => {
            try {
                let id = sessionStorage.getItem('gcOnglet');
                if (!id) {
                    id = Math.random().toString(36).slice(2, 10);
                    sessionStorage.setItem('gcOnglet', id);
                }
                return id;
            } catch (e) { return null; }
        })();

        const noterCoupure = () => {
            if (depart) return;
            const maintenant = Date.now();
            const masque = dureeMasque(maintenant);
            const horsLigne = dureeHorsLigne(maintenant);
            const faits = {
                onglet: ONGLET,
                code: fermeture ? fermeture.code : null,
                en_ligne: navigator.onLine,
                hors_ligne_s: horsLigne === null ? null : Math.round(horsLigne / 1000),
                masque_s: masque === null ? null : Math.round(masque / 1000),
                reseau_change: reseauChange,
                ...champsEchecs(),
                type_reseau: (navigator.connection && navigator.connection.effectiveType) || null,
                mobile: /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent),
                duree_session_s: Math.round((maintenant - ouverture) / 1000),
                horodatage: maintenant,
            };
            try { localStorage.setItem(CLE_COUPURE, JSON.stringify(faits)); } catch (e) {}
        };

        // Échecs des sondes /ping après la coupure, par nature : « reseau »
        // (fetch impossible, donc pas de réseau) ou « serveur » (réponse
        // HTTP en erreur, donc réseau présent mais serveur ou proxy en
        // panne). Durée du premier au dernier échec, par pas de 5 s.
        const echecs = { reseau: null, serveur: null };
        const champsEchecs = () => ({
            injoignable_s: echecs.reseau ? echecs.reseau.duree_s : null,
            serveur_hs_s: echecs.serveur ? echecs.serveur.duree_s : null,
        });
        const noterEchec = (nature) => {
            const maintenant = Date.now();
            const e = echecs[nature] || (echecs[nature] = { debut: maintenant, duree_s: 0 });
            e.duree_s = Math.round((maintenant - e.debut) / 1000);
            // Les faits déjà notés sont complétés, pour qu'un rechargement à
            // la main en cours de coupure conserve ce qui a été observé.
            try {
                const faits = JSON.parse(localStorage.getItem(CLE_COUPURE) || 'null');
                if (faits && faits.onglet === ONGLET) {
                    Object.assign(faits, champsEchecs());
                    localStorage.setItem(CLE_COUPURE, JSON.stringify(faits));
                }
            } catch (err) {}
        };

        // Transmis par l'onglet coupé, ou par n'importe quel onglet au bout
        // de 10 minutes (l'onglet coupé a sans doute été fermé).
        $(document).on('shiny:sessioninitialized', () => {
            let faits = null;
            try { faits = JSON.parse(localStorage.getItem(CLE_COUPURE) || 'null'); } catch (e) {}
            if (!faits) return;
            const age = Date.now() - (Number(faits.horodatage) || 0);
            if (faits.onglet !== ONGLET && age < 600000) return;
            try { localStorage.removeItem(CLE_COUPURE); } catch (e) {}
            faits.retour_apres_s = Math.round(age / 1000);
            Shiny.setInputValue('gc_coupure', faits, { priority: 'event' });
        });

        const conversationEntamee = () =>
            !!document.querySelector('#chat .shiny-chat-user-message');

        const rechargeRecente = () => {
            try {
                return Date.now() - Number(sessionStorage.getItem(CLE_DERNIERE_RECHARGE) || 0)
                       < DELAI_ENTRE_RECHARGES;
            } catch (e) { return false; }      // navigation privée
        };

        const recharger = () => {
            depart = true;
            try { sessionStorage.setItem(CLE_DERNIERE_RECHARGE, String(Date.now())); } catch (e) {}
            location.reload();
        };

        const afficherPanneau = () => {
            if (document.getElementById('gc-deconnexion')) return;
            const sauvegardee = window.gcReprise && gcReprise.existe();
            const boite = document.createElement('div');
            boite.id = 'gc-deconnexion';
            boite.className = 'gc-deconnexion';
            boite.setAttribute('role', 'alertdialog');
            boite.innerHTML =
                '<div class="gc-deconnexion-boite">'
              + '<p class="gc-deconnexion-titre">Connexion interrompue</p>'
              + '<button type="button" class="gc-deconnexion-btn">Recharger la page</button>'
              + '</div>';
            document.body.appendChild(boite);
            boite.querySelector('button').addEventListener('click', recharger);
            // Rechargement automatique seulement si une sauvegarde existe :
            // sinon il effacerait le texte encore lisible. Les sondes
            // tournent dans tous les cas, pour le diagnostic.
            sonderServeur(sauvegardee);
        };

        // Sans réseau, recharger afficherait la page d'erreur du navigateur.
        // On sonde donc /ping (réponse vide) toutes les 5 s, et l'on recharge
        // dès qu'il répond. L'événement « online » ne suffit pas : sur
        // iPhone, il n'est pas émis de façon fiable. Il déclenche seulement
        // une sonde immédiate quand il arrive.
        const sonderServeur = (rechargerEnsuite) => {
            let essai = null;
            const sonder = () => {
                clearTimeout(essai);
                fetch('ping', { cache: 'no-store' })
                    .then((r) => {
                        if (!r.ok) {
                            noterEchec('serveur');
                            essai = setTimeout(sonder, 5000);
                            return;
                        }
                        window.removeEventListener('online', sonder);
                        if (rechargerEnsuite) recharger();
                    })
                    .catch(() => {
                        noterEchec('reseau');
                        essai = setTimeout(sonder, 5000);
                    });
            };
            window.addEventListener('online', sonder);
            sonder();
        };

        $(document).on('shiny:disconnected', () => {
            // Shiny traite la fermeture AVANT notre écouteur « close » : le
            // code n'est connu qu'au tour suivant de la boucle d'événements.
            setTimeout(noterCoupure, 0);
            // L'indicateur de frappe resterait allumé pour toujours.
            if (window.gcSetGenerating) { try { window.gcSetGenerating(false); } catch (e) {} }
            // Rien à perdre tant qu'aucune question n'a été posée : on
            // recharge tout seul, au plus une fois par minute.
            if (!conversationEntamee() && !rechargeRecente()) {
                recharger();
                return;
            }
            afficherPanneau();
        });

        $(document).on('shiny:connected', (e) => {
            const boite = document.getElementById('gc-deconnexion');
            if (boite) boite.remove();
            if (e.socket) {
                e.socket.addEventListener('close', (f) => {
                    fermeture = { code: f.code };
                });
            }
        });
    })();
    """),

    # ── JS : panneau interactif (graphiques Plotly, tableaux filtrables) ──
    # Le clic sur un lien « #interactif-<id> » d'une réponse est intercepté
    # en phase de CAPTURE, avant tout traitement de shinychat, puis envoyé au
    # serveur. Aucune écriture dans l'arbre React des messages.
    ui.tags.script(
        f"window.GC_URL_PLOTLY = {json.dumps(url_plotly_js())};"
        f"window.GC_URL_LOCALE_FR = {json.dumps(URL_LOCALE_FR)};"
    ),
    ui.tags.script("""
    (() => {
        const panneau = () => document.getElementById('gc-panneau-interactif');

        window.gcOuvrirPanneau = (type) => {
            const p = panneau();
            if (!p) return;
            p.classList.toggle('gc-panneau-tableau', type === 'tableau');
            p.classList.add('ouvert');
            p.setAttribute('aria-hidden', 'false');
            // Plotly recalcule sa largeur une fois le panneau visible.
            setTimeout(() => window.dispatchEvent(new Event('resize')), 80);
        };

        window.gcFermerPanneau = () => {
            const p = panneau();
            if (!p) return;
            p.classList.remove('ouvert');
            p.setAttribute('aria-hidden', 'true');
        };

        // Élément qui ouvre le panneau : le lien « Ouvrir en interactif » /
        // « Ouvrir le tableau filtrable », ou l'image du graphique elle-même
        // (on touche le graphique pour l'agrandir). Renvoie son identifiant.
        const cibleInteractive = (event) => {
            const cible = event.target;
            if (!(cible instanceof Element)) return null;
            const lien = cible.closest('a[href^="#interactif-"]');
            if (lien) return lien.getAttribute('href').slice('#interactif-'.length);
            const image = cible.closest('.shiny-chat-message-content img[src^="graphique/"]');
            if (image) {
                const m = /graphique\\/([0-9a-f]{12})\\.png/.exec(image.getAttribute('src'));
                if (m) return m[1];
            }
            return null;
        };

        const ouvrirElement = (id) => {
            if (window.Shiny && Shiny.setInputValue) {
                Shiny.setInputValue('gc_ouvrir_interactif', {id: id, ts: Date.now()},
                                    {priority: 'event'});
            }
        };

        // Pendant que la réponse s'écrit encore sous le graphique, le chat
        // défile vers le bas : la cible glisse entre l'appui et le
        // relâchement, et le navigateur n'émet alors aucun « click » (appui
        // et relâchement sur deux éléments différents). On décide donc sur
        // l'appui lui-même :
        //   - souris : ouverture dès l'appui ;
        //   - doigt ou stylet : ouverture au relâchement, si le DOIGT n'a
        //     pas bougé (un glissement est un défilement, pas un toucher).
        //     Le défilement automatique du contenu, lui, ne compte pas.
        let toucher = null;

        document.addEventListener('pointerdown', (event) => {
            if (event.button !== 0) return;
            const id = cibleInteractive(event);
            if (!id) { toucher = null; return; }
            if (event.pointerType === 'mouse') {
                event.preventDefault();
                ouvrirElement(id);
                return;
            }
            toucher = {id: id, pointeur: event.pointerId, x: event.clientX,
                       y: event.clientY, debut: Date.now()};
        }, true);

        document.addEventListener('pointerup', (event) => {
            if (!toucher || event.pointerId !== toucher.pointeur) return;
            const t = toucher;
            toucher = null;
            const deplacement = Math.hypot(event.clientX - t.x, event.clientY - t.y);
            if (deplacement < 12 && Date.now() - t.debut < 800) ouvrirElement(t.id);
        }, true);

        document.addEventListener('pointercancel', () => { toucher = null; }, true);

        // Le « click » ne sert plus qu'à bloquer la navigation vers
        // « #interactif-… », et à l'activation au clavier (Entrée sur le
        // lien : event.detail vaut 0, aucun pointerdown n'a eu lieu).
        document.addEventListener('click', (event) => {
            const id = cibleInteractive(event);
            if (!id) return;
            event.preventDefault();
            event.stopPropagation();
            if (event.detail === 0) ouvrirElement(id);
        }, true);

        // ── Chargement de plotly.js à la demande ─────────────────────
        // Servi par l'application (version « basic », 0,37 Mo compressé),
        // téléchargé une seule fois : au premier graphique interactif ouvert,
        // ou en avance dès qu'une réponse contient un graphique.
        let chargementPlotly = null;

        const chargerScript = (url, delai) => new Promise((resoudre, rejeter) => {
            const s = document.createElement('script');
            const minuterie = setTimeout(() => { s.remove(); rejeter(new Error('délai')); }, delai);
            s.src = url;
            s.async = true;
            s.onload = () => { clearTimeout(minuterie); resoudre(); };
            s.onerror = () => { clearTimeout(minuterie); s.remove(); rejeter(new Error('échec')); };
            document.head.appendChild(s);
        });

        window.gcChargerPlotly = () => {
            if (window.Plotly) return Promise.resolve();
            if (!chargementPlotly) {
                chargementPlotly = chargerScript(GC_URL_PLOTLY, 60000)
                    .then(() => chargerScript(GC_URL_LOCALE_FR, 20000).catch(() => {}))
                    .catch((e) => { chargementPlotly = null; throw e; });
            }
            return chargementPlotly;
        };

        // Préchargement discret dès qu'un graphique apparaît dans le chat :
        // le panneau s'ouvre alors sans attente.
        const prechargerSiGraphique = () => {
            if (window.Plotly || chargementPlotly) return;
            if (document.querySelector('#chat a[href^="#interactif-"], #chat img[src^="graphique/"]')) {
                window.gcChargerPlotly().catch(() => {});
            }
        };
        setInterval(prechargerSiGraphique, 3000);

        const ecranTactileEtroit = () => window.matchMedia('(max-width: 768px)').matches;

        // Adapte la figure à un petit écran tactile : pas de zoom par
        // glissement (il bloquait le défilement), montants abrégés sur l'axe
        // (« 15 M » au lieu de « 16 000 000 FCFA », qui prenait la moitié de
        // la largeur), légende sous le graphique, marges réduites.
        const adapterAuMobile = (figure) => {
            const layout = figure.layout || (figure.layout = {});
            const config = figure.config || (figure.config = {});
            layout.dragmode = false;
            layout.height = 400;
            layout.margin = {l: 52, r: 12, t: 48, b: 96};
            if (layout.title && layout.title.font) layout.title.font.size = 14;
            ['xaxis', 'yaxis'].forEach((nom) => {
                const axe = layout[nom];
                if (axe && typeof axe.ticksuffix === 'string' && axe.ticksuffix.indexOf('FCFA') !== -1) {
                    axe.tickformat = '~s';
                    axe.ticksuffix = '';
                    axe.title = {text: 'FCFA', standoff: 4};
                }
                if (axe) axe.automargin = true;
            });
            const camembert = (figure.data || []).some((t) => t.type === 'pie');
            if (camembert) {
                layout.legend = {orientation: 'h', x: 0, y: -0.08, yanchor: 'top'};
                layout.height = 460;
            }
            config.scrollZoom = false;
            config.modeBarButtons = [['toImage']];
            return figure;
        };

        const figures = {};

        window.gcAfficherFigure = (id, figure) => {
            figures[id] = figure;
            const div = document.getElementById(id);
            if (!div) return;
            div.innerHTML = '<p class="gc-chargement">Chargement du graphique…</p>';
            window.gcChargerPlotly().then(() => {
                const cible = document.getElementById(id);
                if (!cible) return;
                cible.innerHTML = '';
                const f = JSON.parse(JSON.stringify(figures[id]));
                if (ecranTactileEtroit()) adapterAuMobile(f);
                Plotly.newPlot(cible, f.data, f.layout, f.config);
            }).catch(() => {
                const cible = document.getElementById(id);
                if (!cible) return;
                cible.innerHTML =
                    '<div class="gc-chargement-echec"><p>Le graphique interactif n\\'a pas pu '
                    + 'être chargé (connexion lente ou interrompue). L\\'image reste '
                    + 'disponible dans la réponse.</p>'
                    + '<button type="button" class="gc-reessayer">Réessayer</button></div>';
                cible.querySelector('.gc-reessayer').addEventListener(
                    'click', () => window.gcAfficherFigure(id, figures[id]));
            });
        };

        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') window.gcFermerPanneau();
        });
    })();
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
            // Repli sur la rangée d'outils : sans le mode Coach
            // (COACH_ENABLED=0), `mode_selector_ui()` ne rend RIEN, donc
            // `#gc-mode-bar` n'existe pas et le bouton n'était jamais
            // construit — le bouton « Arrêter » restait introuvable en
            // production. `#gc-toolbar`, lui, est rendu en toutes
            // circonstances.
            const barre = barreMode() || document.getElementById('gc-toolbar');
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

        // ── Note de la dernière réponse (5 étoiles) ──────────────────
        // Masquée pendant la génération (la note porterait sinon sur la
        // réponse précédente), affichée et remise à zéro à la fin de chaque
        // réponse. La valeur part au serveur dans `input.note_satisfaction`.
        const barreNote = () => document.getElementById('gc-rating-bar');

        const peindreEtoiles = (note) => {
            const barre = barreNote();
            if (!barre) return;
            barre.querySelectorAll('.gc-etoile').forEach((etoile) => {
                const n = Number(etoile.dataset.note);
                etoile.classList.toggle('active', n <= note);
                etoile.setAttribute('aria-pressed', String(n === note));
            });
            barre.querySelector('.gc-note-merci').textContent =
                note ? `Merci ! Votre note : ${note}/5` : '';
        };

        window.gcNote = {
            afficher: () => {
                const barre = barreNote();
                if (!barre) return;
                peindreEtoiles(0);
                barre.hidden = false;
            },
            masquer: () => {
                clearTimeout(window.gcMinuterieNote);
                const barre = barreNote();
                if (barre) barre.hidden = true;
                peindreEtoiles(0);
            },
        };

        document.addEventListener('click', (event) => {
            const etoile = event.target instanceof Element && event.target.closest('.gc-etoile');
            if (!etoile) return;
            const note = Number(etoile.dataset.note);
            peindreEtoiles(note);
            if (window.Shiny && Shiny.setInputValue) {
                Shiny.setInputValue('note_satisfaction', String(note), {priority: 'event'});
            }
        });

        window.gcSetGenerating = (actif) => {
            window.gcGenere = !!actif;
            const bouton = construireStop();
            if (bouton) {
                bouton.hidden = !actif;
                if (actif) bouton.disabled = false;
            }
            // Une réponse vient de se terminer : on propose de la noter, s'il
            // y a bien eu une question. React peut afficher la question un
            // peu après ce signal : on la cherche pendant 2 secondes.
            clearTimeout(window.gcMinuterieNote);
            if (actif) { window.gcNote.masquer(); return; }
            let essais = 0;
            const proposer = () => {
                if (window.gcGenere) return;
                if (document.querySelector('#chat .shiny-chat-user-message')) {
                    window.gcNote.afficher();
                } else if (++essais < 10) {
                    window.gcMinuterieNote = setTimeout(proposer, 200);
                }
            };
            proposer();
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

        // ── Actions sur une question de l'utilisateur ────────────────
        // Copier / Modifier / Réessayer, à la manière du fil de Claude.
        //
        // ATTENTION — la barre est UNIQUE et vit HORS de la liste de
        // messages. Une première version en greffait une par bulle : or
        // shinychat rend ses messages avec React et re-rend la liste à
        // CHAQUE fragment du flux. Nos barres étaient donc emportées puis
        // reposées image par image pendant toute la génération — une
        // boucle mutation ↔ re-rendu qui saturait le fil principal et
        // rendait l'interface (bouton « Arrêter » compris) insensible.
        // Ici, rien n'est écrit dans l'arbre de React : la barre est
        // positionnée par-dessus, sous la bulle survolée.
        const envoyer = (nom, texte) => {
            if (!texte || !window.Shiny || !Shiny.setInputValue) return;
            Shiny.setInputValue(nom, {text: texte, ts: Date.now()},
                                {priority: 'event'});
        };

        const texteDe = (message) => {
            const corps = message.querySelector('.shiny-chat-message-content') || message;
            return (corps.innerText || '').trim();
        };

        // Bulle actuellement visée par la barre.
        let questionVisee = null;
        let minuterieMasquage = null;

        const construireBarreQuestion = () => {
            let barre = document.getElementById('gc-user-actions');
            if (barre) return barre;
            const hote = document.querySelector('.chat-messages-wrapper');
            if (!hote) return null;

            barre = document.createElement('div');
            barre.id = 'gc-user-actions';
            barre.className = 'gc-user-actions';
            barre.hidden = true;

            const ajouter = (libelle, titre, action) => {
                const bouton = document.createElement('button');
                bouton.type = 'button';
                bouton.className = 'gc-copy-btn';
                bouton.textContent = libelle;
                bouton.title = titre;
                bouton.addEventListener('click', (event) => {
                    event.stopPropagation();
                    if (questionVisee) action(bouton, questionVisee);
                });
                barre.appendChild(bouton);
            };

            ajouter('Copier', 'Copier cette question',
                    (bouton, message) => copier(bouton, message));
            ajouter('Modifier',
                    'Reprendre cette question dans la zone de saisie',
                    (bouton, message) => envoyer('gc_edit_message', texteDe(message)));
            ajouter('Réessayer', 'Reposer cette question',
                    (bouton, message) => {
                        // Une génération est déjà en cours : reposer la
                        // question maintenant mélangerait deux réponses.
                        if (window.gcGenere) return;
                        bouton.disabled = true;
                        setTimeout(() => { bouton.disabled = false; }, 1500);
                        envoyer('gc_retry_message', texteDe(message));
                    });

            barre.addEventListener('mouseenter', () => clearTimeout(minuterieMasquage));
            barre.addEventListener('mouseleave', () => masquerBarreQuestion(200));
            hote.appendChild(barre);
            return barre;
        };

        const masquerBarreQuestion = (delai) => {
            clearTimeout(minuterieMasquage);
            minuterieMasquage = setTimeout(() => {
                const barre = document.getElementById('gc-user-actions');
                if (barre) barre.hidden = true;
                questionVisee = null;
            }, delai || 0);
        };

        const montrerBarreQuestion = (message) => {
            const barre = construireBarreQuestion();
            const hote = document.querySelector('.chat-messages-wrapper');
            if (!barre || !hote) return;
            clearTimeout(minuterieMasquage);
            questionVisee = message;

            const bulle = message.getBoundingClientRect();
            const cadre = hote.getBoundingClientRect();
            barre.hidden = false;
            barre.style.top   = (bulle.bottom - cadre.top + 2) + 'px';
            barre.style.right = Math.max(cadre.right - bulle.right, 4) + 'px';

            // Bulle sortie de la zone visible (défilement) : rien à montrer.
            if (bulle.bottom < cadre.top || bulle.top > cadre.bottom) {
                barre.hidden = true;
            }
        };

        // Délégation : un seul écouteur, valable pour les messages à venir.
        // `pointerover` couvre la souris ; le `click` sert aux écrans
        // tactiles, où il n'y a pas de survol.
        document.addEventListener('pointerover', (event) => {
            const cible = event.target;
            if (!(cible instanceof Element)) return;
            if (cible.closest('#gc-user-actions')) return;
            const message = cible.closest('#chat .shiny-chat-user-message');
            if (message) montrerBarreQuestion(message);
            else if (cible.closest('#chat')) masquerBarreQuestion(200);
        });

        document.addEventListener('click', (event) => {
            const cible = event.target;
            if (!(cible instanceof Element)) return;
            if (cible.closest('#gc-user-actions')) return;
            const message = cible.closest('#chat .shiny-chat-user-message');
            if (message) montrerBarreQuestion(message);
            else masquerBarreQuestion(0);
        });

        // Le défilement déplacerait la barre loin de sa bulle.
        document.addEventListener('scroll', () => masquerBarreQuestion(0), true);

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

        // Cellules chiffrées des tableaux de réponse (« 3 000 000 »,
        // « 20,00 % ») : jamais coupées sur deux lignes. Le tableau défile
        // horizontalement à la place (voir app.css). Les cellules de texte
        // gardent leur retour à la ligne.
        const CHIFFRE = /^[\\s\\u00a0\\u202f\\d.,+\\-−%()]*(FCFA|F|%)?[\\s\\u00a0\\u202f%]*$/;
        const marquerCellulesChiffrees = () => {
            document.querySelectorAll(
                '#chat .shiny-chat-message-content td:not(.gc-num), '
                + '#chat .shiny-chat-message-content th:not(.gc-num)'
            ).forEach((cellule) => {
                const texte = (cellule.textContent || '').trim();
                if (texte && /\\d/.test(texte) && texte.length <= 24 && CHIFFRE.test(texte)) {
                    cellule.classList.add('gc-num');
                }
            });
        };

        let observateur = null;
        let planifie = false;

        const rafraichir = () => {
            if (observateur) observateur.disconnect();
            // `construireStop()` en premier et chaque étape isolée : une
            // erreur d'équipement des messages ne doit jamais empêcher le
            // bouton « Arrêter » d'exister.
            try { construireStop(); } catch (e) { console.error(e); }
            try { construireBarreQuestion(); } catch (e) { console.error(e); }
            try { equiperMessages(); } catch (e) { console.error(e); }
            try { marquerCellulesChiffrees(); } catch (e) { console.error(e); }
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
                # Titre long sur ordinateur, court sur mobile : le titre long
                # était tronqué en « LE GUICHET DE L'ENTREPREN… ».
                ui.tags.span("LE GUICHET DE L'ENTREPRENEUR", class_="header-title-long"),
                ui.tags.span("Guichet de l'Entrepreneur", class_="header-title-court"),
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

        # Export (droite) : un seul bouton « Exporter », sur mobile comme sur
        # ordinateur, qui déroule le choix Word / PDF (voir gcBasculerExport
        # et app.css). Deux boutons permanents encombraient l'en-tête et
        # privaient le bouton « Exporter » de toute utilité.
        ui.div(
            ui.tags.button(
                "⬇ Exporter",
                type="button",
                class_="export-toggle",
                onclick="gcBasculerExport(event)",
                **{"aria-haspopup": "true", "aria-expanded": "false"},
            ),
            ui.div(
                ui.download_button(id="export_word", label="Word (.docx)", class_="export-btn"),
                ui.download_button(id="export_pdf", label="PDF (.pdf)", class_="export-btn"),
                class_="export-menu",
                role="menu",
            ),
            id="gc-export-bar",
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

    ui.input_selectize(
        id="cas_pratique",
        label="🧮 Cas pratique",
        choices=[""] + get_cas_pratiques([]),
        multiple=False,
        options={"placeholder": PLACEHOLDER_CAS_PRATIQUE},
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
                    placeholder="Posez votre question…",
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

            # Barre de notation : 5 étoiles, masquée tant qu'aucune réponse
            # n'est terminée (voir gcNote). Les anciens boutons radio 0 à 5
            # cochaient « 0 » par défaut : la note semblait déjà donnée, et
            # la barre occupait le bas de l'écran en permanence.
            ui.div(
                ui.div(
                    ui.tags.span("⭐ Notez cette réponse :", class_="rating-label"),
                    ui.div(
                        *[
                            # Boutons chiffrés, au même style que les autres
                            # boutons de l'application : des étoiles seules
                            # ne disaient pas quelle note on donnait.
                            ui.tags.button(
                                str(n),
                                type="button",
                                class_="gc-etoile",
                                title=f"{n} sur 5",
                                **{"data-note": str(n), "aria-label": f"{n} sur 5"},
                            )
                            for n in range(1, 6)
                        ],
                        class_="gc-etoiles",
                        role="group",
                        **{"aria-label": "Note de 1 à 5"},
                    ),
                    ui.tags.span("", class_="gc-note-merci", **{"aria-live": "polite"}),
                    class_="rating-inner"
                ),
                id="gc-rating-bar",
                class_="rating-bar",
                hidden="",
            ),

            class_="chat-column"
        ),

        # ── PANNEAU INTERACTIF (graphiques Plotly, tableaux filtrables) ──
        ui.tags.aside(
            ui.div(
                ui.tags.span(ui.output_text("panneau_titre", inline=True),
                             class_="gc-panneau-titre"),
                ui.tags.button("✕", type="button", class_="gc-panneau-fermer",
                               onclick="gcFermerPanneau()",
                               title="Fermer le panneau (Echap)"),
                class_="gc-panneau-entete",
            ),
            ui.div(
                ui.output_ui("panneau_graphique"),
                ui.output_data_frame("tableau_interactif"),
                # Astuce affichée selon l'écran (voir app.css) : le zoom par
                # glissement est désactivé au doigt.
                ui.tags.p(
                    "Astuce : faites glisser pour zoomer, double-cliquez pour "
                    "revenir à la vue d'ensemble, cliquez sur la légende pour "
                    "masquer une série, et utilisez l'icône appareil photo pour "
                    "enregistrer l'image.",
                    class_="gc-panneau-aide gc-aide-ordinateur",
                ),
                ui.tags.p(
                    "Astuce : touchez un point ou une barre pour lire sa valeur, "
                    "touchez la légende pour masquer une série, et utilisez "
                    "l'icône appareil photo pour enregistrer l'image.",
                    class_="gc-panneau-aide gc-aide-mobile",
                ),
                class_="gc-panneau-corps",
            ),
            id="gc-panneau-interactif",
            class_="gc-panneau",
            **{"aria-hidden": "true"},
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

    # Outils de calcul et de graphiques (function calling). Le journal est
    # propre à la session : il liste les outils appelés à chaque tour.
    journal_outils = JournalOutils()
    enregistrer_outils(chat_model, journal_outils)

    # Mode utilisé lors du dernier échange (détection des basculements).
    dernier_mode = reactive.Value(DEFAULT_MODE)
    
    # Le message d'accueil est envoyé APRÈS la création du chat, et non par
    # `messages=` : shinychat ≥ 0.7 refuse `messages=` tant que la
    # fonctionnalité d'historique est active, ce qui faisait planter
    # l'application au démarrage en conteneur.
    #
    # `append_message()` est la voie recommandée par la bibliothèque elle-même
    # et fonctionne sur les deux versions. Le rendu est celui d'un message
    # ordinaire de l'assistant — avatar compris — comme avant.
    chat = ui.Chat(id="chat")

    # Vrai quand la session reprend une conversation sauvegardée (voir
    # « Reprise de la conversation »). Positionné avant le premier passage
    # des effets : Shiny exécute la restauration en priorité.
    conversation_restauree = _Boite(False)

    @reactive.effect
    async def _message_accueil():
        """Affiche l'accueil une seule fois, à l'ouverture de la session.

        L'effet ne dépend d'aucune valeur réactive : il s'exécute au premier
        passage puis n'est plus jamais invalidé. Une conversation restaurée
        contient déjà son message d'accueil.
        """
        if conversation_restauree.get():
            return
        await chat.append_message(MESSAGE_ACCUEIL)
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

    # Note donnée avant que la ligne de la réponse soit écrite dans Google
    # Sheets (écriture en tâche de fond) : elle est gardée ici et appliquée
    # dès que la ligne est connue. Sans cela, une note rapide partait sur la
    # ligne de la réponse PRÉCÉDENTE. Le verrou rend l'échange atomique
    # entre le fil de l'écriture et celui de la session.
    note_en_attente = _Boite(None)
    verrou_note = threading.Lock()

    def _ecrire_note(ligne: int, note: str):
        def _update_note():
            try:
                sheet = _get_sheet()
                sheet.update_cell(ligne, 5, note)
                print(f"[Sheets] ✅ Note {note}/5 enregistrée ligne {ligne}")
            except Exception as e:
                print(f"[Sheets] ❌ Erreur note : {type(e).__name__} — {e}")

        threading.Thread(target=_update_note, daemon=True).start()

    def _ligne_ecrite(ligne: int):
        """Rappel de save_to_sheets : mémorise la ligne, applique une note en attente."""
        with verrou_note:
            derniere_ligne.set(ligne)
            note = note_en_attente.get()
            note_en_attente.set(None)
        if note:
            _ecrire_note(ligne, note)

    def _oublier_derniere_ligne():
        with verrou_note:
            derniere_ligne.set(None)
            note_en_attente.set(None)

    # Historique conversationnel destiné au PIPELINE RAG.
    # Chaque entrée : {"question": ..., "resume": ...}. Le résumé est produit
    # UNE SEULE FOIS, juste après la réponse concernée, puis réutilisé tel
    # quel aux tours suivants — au lieu de re-résumer les 3 derniers échanges
    # à chaque question.
    historique_rag = _Boite([])

    # Échanges dont le résumé est encore en cours de calcul. La sauvegarde
    # de la conversation intervient dès la fin de la réponse, avant ce
    # résumé : ces échanges sont alors sauvegardés bruts et résumés de
    # nouveau à la restauration. Le verrou garantit qu'un échange figure
    # soit ici, soit dans historique_rag, jamais dans les deux.
    echanges_en_cours = _Boite([])
    # Incrémenté par « Nouveau chat » : un résumé qui arrive ensuite
    # appartient à la conversation effacée et doit être ignoré.
    generation_conversation = _Boite(0)
    verrou_historique = threading.Lock()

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
        nouveaux_cas = get_cas_pratiques(themes, mode=_mode_actif())
        ui.update_selectize(
            id="cas_pratique",
            choices=[""] + nouveaux_cas,
            selected="",
            options={"placeholder": PLACEHOLDER_CAS_PRATIQUE if nouveaux_cas
                     else "Aucun cas pratique pour cette thématique"},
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

    # ── Pré-remplissage champ chat via cas pratique ──────────────
    # Même principe que la question suggérée : l'énoncé est modifiable
    # (montants, catégorie…) avant envoi.
    @reactive.effect
    @reactive.event(input.cas_pratique)
    async def prefill_cas_pratique():
        cas = input.cas_pratique()
        if not cas:
            return

        chat.update_user_input(value=cas, focus=True, submit=False)
        ui.update_selectize("cas_pratique", selected="", session=session)
            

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

    # ── Actions sur une question déjà posée ───────────────────────
    # « Modifier » repose la question dans la zone de saisie ; l'envoi
    # reste à la main de l'utilisateur. « Réessayer » la soumet
    # directement, pour le cas où la requête précédente a échoué.
    def _texte_action(charge) -> str:
        if not isinstance(charge, dict):
            return ""
        return (charge.get("text") or "").strip()

    @reactive.effect
    @reactive.event(input.gc_edit_message)
    def _modifier_question():
        texte = _texte_action(input.gc_edit_message())
        if texte:
            chat.update_user_input(value=texte, focus=True, submit=False)

    @reactive.effect
    @reactive.event(input.gc_retry_message)
    def _reessayer_question():
        texte = _texte_action(input.gc_retry_message())
        if texte:
            chat.update_user_input(value=texte, submit=True)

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
        _ajouter_instructions_outils(chat_model)
        dernier_mode.set(mode)
        mode_log = MODE_LABELS[mode]

        stream_controller.reset()
        # Nouvelle réponse : une note ne doit plus viser la ligne précédente.
        _oublier_derniere_ligne()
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
                    outils="",
                    on_row=_ligne_ecrite,
                )
                return

            collected_chunks = []
            journal_outils.reinitialiser()

            # ATTENTION — ``append_message_stream`` exécute le générateur
            # ci-dessous en TÂCHE DE FOND (reactive.extended_task) et rend la
            # main immédiatement. Tout ce qui doit se produire APRÈS la
            # réponse complète (journalisation, historique, arrêt de
            # l'indicateur) doit donc vivre DANS le générateur.
            #
            # Outils : chatlas exécute les appels d'outils à l'intérieur de
            # stream_async() et ne restitue que le TEXTE. Les marqueurs
            # [[GRAPHIQUE:…]] / [[TABLEAU:…]] écrits par Claude sont
            # remplacés à la volée par le filtre (même coupés entre deux
            # fragments). collected_chunks garde le texte BRUT, marqueurs
            # compris, pour le journal et l'historique RAG.
            async def async_stream():
                # Images par URL : shinychat retire les images « data: ».
                filtre = FiltreMarqueursStream(images_en_url=True)
                # chatlas émet « \n\n » après chaque résultat d'outil : les
                # sauts de ligne précédant le premier texte sont écartés.
                texte_commence = False
                try:
                    async for chunk in await chat_model.stream_async(
                        resultat.prompt, controller=stream_controller
                    ):
                        collected_chunks.append(chunk)
                        texte = filtre.traiter(chunk)
                        if not texte_commence:
                            texte = texte.lstrip()
                        if not texte:
                            continue
                        texte_commence = True
                        if _est_bloc_genere(texte):
                            yield texte  # graphique ou tableau : d'un bloc
                            continue
                        # Effet de frappe : restitution mot à mot.
                        mots = texte.split(" ")
                        for i, mot in enumerate(mots):
                            yield ((" " + mot) if i > 0 else mot)
                            await asyncio.sleep(config.STREAM_WORD_DELAY)

                    reste = filtre.vider()
                    if reste:
                        yield reste

                    # ── Bloc « Sources » construit côté Python ───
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

                    full_response = "".join(collected_chunks).strip()
                    if full_response:
                        save_to_sheets(
                            themes_log,
                            user_input,
                            full_response,
                            mode=mode_log,
                            outils=journal_outils.resume(),
                            on_row=_ligne_ecrite,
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

        echange = {"question": question, "reponse": reponse}
        with verrou_historique:
            echanges_en_cours.set(echanges_en_cours.get() + [echange])
            generation = generation_conversation.get()

        def _travail():
            try:
                resume = resumer_reponse(reponse, question)
            except Exception:
                logger.exception("Échec du résumé d'historique")
                resume = reponse[:400]

            with verrou_historique:
                if generation_conversation.get() != generation:
                    return  # « Nouveau chat » entre-temps
                courant = list(historique_rag.get())
                courant.append({"question": question, "resume": resume})
                historique_rag.set(courant[-config.HISTORY_MAX_EXCHANGES :])
                echanges_en_cours.set(
                    [e for e in echanges_en_cours.get() if e is not echange]
                )

        threading.Thread(target=_travail, daemon=True).start()

    # ── Reprise de la conversation après une coupure ─────────────────
    # Une coupure réseau ferme la liaison avec le serveur, et Shiny for
    # Python ne sait pas reprendre la session : sans sauvegarde, la
    # conversation était perdue. Après chaque réponse terminée, on enregistre
    # sur le disque les messages affichés ET les tours du modèle (fournis par
    # shinychat), ainsi que l'état propre à l'application ci-dessous. Le
    # navigateur garde l'identifiant le temps de vie de l'onglet et le
    # présente au rechargement suivant. Les sauvegardes de plus de 7 jours
    # sont supprimées par une tâche cron sur le serveur.
    #
    # Sauvegarde déclenchée ici plutôt que par shinychat
    # (bookmark_on="response") : shinychat écrirait l'identifiant dans
    # l'adresse, et sauvegarderait aussi les sessions sans aucune question.
    #
    # Une session ne garde que sa sauvegarde la plus récente : chacune
    # contient toute la conversation, les précédentes ne servent plus.
    derniere_sauvegarde = _Boite(None)

    # SÉCURITÉ — Shiny accepte aussi un état écrit DANS l'adresse
    # (« ?_values_&chat--msgs=[…] »), quel que soit le mode de sauvegarde.
    # Un lien piégé afficherait alors, sur notre domaine, une fausse
    # conversation et de faux tours du modèle. Seul un état lu sur le disque
    # (dossier connu) est accepté : les autres sont vidés ici, AVANT les
    # hooks de shinychat, enregistrés juste après et qui reçoivent le même
    # objet.
    @session.bookmark.on_restore
    def _refuser_etat_hors_serveur(etat: RestoreState):
        if etat.dir is None:
            etat.values.clear()

    chat.enable_bookmarking(chat_model, bookmark_on=None)

    @reactive.effect
    @reactive.event(chat.messages, ignore_init=True)
    async def _sauvegarder_conversation():
        messages = chat.messages()
        if not messages or messages[-1].get("role") != "assistant":
            return
        if not any(m.get("role") == "user" for m in messages):
            return  # accueil seul : rien à reprendre
        # Aucun champ de saisie dans la sauvegarde : le formulaire de contact
        # contient des adresses e-mail et celui des suggestions des pièces
        # jointes. Seul le chat est utile à la reprise.
        session.bookmark.exclude = dir(input)
        await session.bookmark()

    @session.bookmark.on_bookmark
    def _sauver_etat_application(etat: BookmarkState):
        with verrou_historique:
            etat.values["gc_historique_rag"] = list(historique_rag.get())
            etat.values["gc_echanges_en_cours"] = list(echanges_en_cours.get())
        with reactive.isolate():
            etat.values["gc_dernier_mode"] = dernier_mode.get()
            etat.values["gc_thematiques"] = list(input.thematiques() or [])

    @session.bookmark.on_bookmarked
    async def _transmettre_identifiant(url: str):
        trouve = re.search(r"_state_id_=([0-9a-f]{16})", url)
        if not trouve:
            return
        identifiant = trouve.group(1)
        precedente = derniere_sauvegarde.get()
        derniere_sauvegarde.set(identifiant)
        if precedente != identifiant:
            _supprimer_sauvegarde(precedente)
        await session.send_custom_message(
            "eval_js",
            {"code": f"window.gcReprise && gcReprise.memoriser({json.dumps(identifiant)});"},
        )

    # ── Cause des coupures de connexion ──────────────────────────────
    # Transmise par le navigateur à la session qui suit la coupure (voir
    # « JS : perte de connexion »). Une coupure dont l'utilisateur ne
    # revient jamais n'est donc pas journalisée.
    @reactive.effect
    @reactive.event(input.gc_coupure)
    def _journaliser_coupure():
        print(f"[Connexion] {decrire_coupure(input.gc_coupure())}")

    @session.bookmark.on_restore
    async def _restaurer_etat_application(etat: RestoreState):
        if f"{chat.id}--msgs" not in etat.values:
            # Sauvegarde expirée ou introuvable (voir _dossier_lecture) : la
            # session démarre à neuf et le navigateur oublie l'identifiant.
            await session.send_custom_message(
                "eval_js", {"code": "window.gcReprise && gcReprise.oublier();"}
            )
            return

        conversation_restauree.set(True)
        # Remplacée (donc supprimée) à la prochaine sauvegarde.
        derniere_sauvegarde.set(etat.dir.name)
        with verrou_historique:
            historique_rag.set(etat.values.get("gc_historique_rag") or [])
        dernier_mode.set(normaliser_mode(etat.values.get("gc_dernier_mode")))
        themes = etat.values.get("gc_thematiques") or []
        if themes:
            ui.update_selectize("thematiques", selected=themes, session=session)
        for echange in etat.values.get("gc_echanges_en_cours") or []:
            _memoriser_echange(echange["question"], echange["reponse"])

    # ── Panneau interactif ────────────────────────────────────────
    # Élément affiché : {"id": ..., "spec": ...}. La spécification est lue
    # dans le registre de outils_graphiques (conservée 1 heure).
    element_interactif = reactive.Value(None)

    @reactive.effect
    @reactive.event(input.gc_ouvrir_interactif)
    async def _ouvrir_element_interactif():
        charge = input.gc_ouvrir_interactif()
        identifiant = charge.get("id", "") if isinstance(charge, dict) else ""
        if not re.fullmatch(r"[0-9a-f]{12}", identifiant):
            return
        spec = obtenir_specification(identifiant)
        if spec is None:
            ui.notification_show(
                "Ce graphique a expiré (conservé 1 heure). Reposez la question "
                "pour le régénérer.",
                type="warning",
                duration=6,
            )
            return
        element_interactif.set({"id": identifiant, "spec": spec})
        # Le type sert au panneau à n'afficher l'astuce que pour un graphique.
        type_element = json.dumps("tableau" if spec.get("type") == "tableau" else "graphique")
        await session.send_custom_message(
            "eval_js",
            {"code": f"window.gcOuvrirPanneau && gcOuvrirPanneau({type_element});"},
        )

    @render.text
    def panneau_titre():
        element = element_interactif.get()
        return element["spec"].get("titre", "") if element else ""

    @render.ui
    def panneau_graphique():
        element = element_interactif.get()
        if element is None:
            return None
        if element["spec"]["type"] == "tableau":
            # Version mobile du tableau (montants formatés, 1re colonne
            # figée). Masquée sur ordinateur, où le DataGrid filtrable
            # ci-dessous est affiché à la place (voir app.css).
            return ui.HTML(tableau_vers_html(element["spec"]))
        try:
            figure = construire_figure(element["spec"])
        except Exception:
            logger.exception("Échec du rendu Plotly")
            return ui.tags.p("Impossible d'afficher ce graphique.",
                             class_="gc-panneau-aide")
        return ui.HTML(figure_vers_html(figure, f"gc-plotly-{element['id']}"))

    @render.data_frame
    def tableau_interactif():
        element = element_interactif.get()
        req(element is not None and element["spec"]["type"] == "tableau")
        return render.DataGrid(
            tableau_vers_dataframe(element["spec"]),
            filters=True,
            width="100%",
            height="440px",
        )

    # ── Note de satisfaction ──────────────────────────────────────
    @reactive.effect
    @reactive.event(input.note_satisfaction)
    def save_note():
        note = str(input.note_satisfaction() or "")
        if note not in {"1", "2", "3", "4", "5"}:
            return
        # Le remerciement s'affiche à côté des étoiles (« Merci ! »), côté
        # navigateur : plus de notification en surimpression.
        with verrou_note:
            ligne = derniere_ligne.get()
            if ligne is None:
                note_en_attente.set(note)
        if ligne is not None:
            _ecrire_note(ligne, note)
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
    # suspend_when_hidden=False : sur mobile, les deux liens vivent dans le
    # menu « Exporter », masqué par défaut. Shiny ne prépare pas un lien
    # caché : il restait vide et désactivé jusqu'à l'ouverture du menu, puis
    # un aller-retour serveur. Touché trop vite en 4G, il ne faisait rien.
    @output(suspend_when_hidden=False)
    @render.download(filename=f"HakiliLab_Conversation_{datetime.now():%Y-%m-%d}.docx")
    async def export_word():
        ui.notification_show(
            "Génération du document Word en cours…", type="message", duration=3
        )
        yield await asyncio.to_thread(generer_word, chat.messages())

    #  EXPORT PDF
    @output(suspend_when_hidden=False)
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

        await chat.clear_messages()
        chat_model.set_turns([])

        with verrou_historique:
            historique_rag.set([])
            echanges_en_cours.set([])
            generation_conversation.set(generation_conversation.get() + 1)
        _supprimer_sauvegarde(derniere_sauvegarde.get())
        derniere_sauvegarde.set(None)
        _oublier_derniere_ligne()
        dernier_mode.set(_mode_actif())

        ui.update_selectize("thematiques", selected=[], session=session)
        ui.update_selectize("question_suggeree", selected="", session=session)
        ui.update_selectize("cas_pratique", selected="", session=session)

        journal_outils.reinitialiser()
        element_interactif.set(None)
        await session.send_custom_message(
            "eval_js", {"code": "window.gcFermerPanneau && gcFermerPanneau();"}
        )
        await chat.append_message(MESSAGE_ACCUEIL)
        await _basculer_generation(False)
        # Conversation vide : rien à noter, et un rechargement ne doit pas
        # faire revenir celle qu'on vient d'effacer.
        await session.send_custom_message(
            "eval_js",
            {"code": "window.gcNote && gcNote.masquer();"
                     "window.gcReprise && gcReprise.oublier();"},
        )

    #  Gestionnaire de suggestions


# ── Sauvegardes des conversations (voir « Reprise de la conversation ») ──
# Dossier fixé ici plutôt que relatif au répertoire courant (défaut de
# Shiny) : docker-compose le monte en volume pour qu'il survive aux
# redéploiements, et la tâche cron de nettoyage le vise.
DOSSIER_SAUVEGARDES = Path(__file__).parent / "shiny_bookmarks"
_SAUVEGARDE_VIDE = DOSSIER_SAUVEGARDES / "_vide"
# Format des identifiants produits par Shiny (8 octets aléatoires).
_ID_SAUVEGARDE = re.compile(r"[0-9a-f]{16}")


def _supprimer_sauvegarde(identifiant) -> None:
    if isinstance(identifiant, str) and _ID_SAUVEGARDE.fullmatch(identifiant):
        shutil.rmtree(DOSSIER_SAUVEGARDES / identifiant, ignore_errors=True)


async def _dossier_ecriture(identifiant: str) -> Path:
    dossier = DOSSIER_SAUVEGARDES / identifiant
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


async def _dossier_lecture(identifiant: str) -> Path:
    """Dossier d'une sauvegarde, ou une sauvegarde VIDE à défaut.

    L'identifiant vient de l'adresse, donc du client : seul le format produit
    par Shiny (16 caractères hexadécimaux) est accepté, ce qui interdit tout
    « ../ ». Une sauvegarde supprimée par le nettoyage n'est pas une erreur :
    Shiny afficherait sinon un message technique en anglais à l'utilisateur.
    La sauvegarde vide fait démarrer une session normale.
    """
    dossier = DOSSIER_SAUVEGARDES / identifiant
    if _ID_SAUVEGARDE.fullmatch(identifiant) and (dossier / "input.json").exists():
        return dossier
    _SAUVEGARDE_VIDE.mkdir(parents=True, exist_ok=True)
    vide = _SAUVEGARDE_VIDE / "input.json"
    if not vide.exists():
        vide.write_text("{}", encoding="utf-8")
    return _SAUVEGARDE_VIDE


def _page(requete: Request):
    """Shiny exige une fonction dès que les sauvegardes sont activées."""
    return app_ui


app = App(
    _page,
    server,
    static_assets={"": str(Path(__file__).parent / "www")},
    bookmark_store="server",
)
app.set_bookmark_save_dir_fn(_dossier_ecriture)
app.set_bookmark_restore_dir_fn(_dossier_lecture)


# ── Images des graphiques affichés dans le chat ──────────────────────
# shinychat retire l'attribut src des images « data: » : les graphiques sont
# donc servis par URL, à partir du registre de outils_graphiques (conservés
# 1 heure). L'identifiant, aléatoire, n'est connu que de la session qui l'a
# produit.
async def _servir_graphique(requete: Request) -> Response:
    identifiant = requete.path_params.get("identifiant", "")
    png = obtenir_png(identifiant) if re.fullmatch(r"[0-9a-f]{12}", identifiant) else None
    if png is None:
        return Response(status_code=404)
    return Response(png, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"})


app.starlette_app.router.routes.insert(
    0, Route("/graphique/{identifiant}.png", _servir_graphique, methods=["GET"])
)


# ── Sonde de joignabilité ────────────────────────────────────────────
# Interrogée par la page après une coupure, toutes les 5 s, pour se
# recharger dès que le serveur répond (voir sonderServeur).
# Réponse vide : sur données mobiles, chaque essai doit coûter le moins
# possible.
async def _repondre_ping(requete: Request) -> Response:
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


app.starlette_app.router.routes.insert(
    0, Route("/ping", _repondre_ping, methods=["GET"])
)

# ── plotly.js servi compressé, avec mise en cache longue ─────────────
# Le serveur de fichiers statiques n'envoie pas de version compressée :
# 1,1 Mo à télécharger sur mobile au lieu de 0,37 Mo. Les fichiers sont
# compressés une fois au démarrage. Leur nom porte la version de plotly.js :
# le navigateur peut donc les garder un an (« immutable »).
def _charger_fichiers_plotly() -> dict:
    fichiers = {}
    for nom in (FICHIER_PLOTLY_JS, FICHIER_LOCALE_FR):
        chemin = DOSSIER_PLOTLY_JS / nom
        if chemin.exists():
            brut = chemin.read_bytes()
            fichiers[nom] = (brut, gzip.compress(brut, compresslevel=9))
        else:
            logger.warning("plotly.js introuvable : %s", chemin)
    return fichiers


_FICHIERS_PLOTLY = _charger_fichiers_plotly()


async def _servir_plotly(requete: Request) -> Response:
    contenu = _FICHIERS_PLOTLY.get(requete.path_params.get("fichier", ""))
    if contenu is None:
        return Response(status_code=404)
    brut, compresse = contenu
    entetes = {"Cache-Control": "public, max-age=31536000, immutable",
               "Vary": "Accept-Encoding"}
    if "gzip" in requete.headers.get("accept-encoding", ""):
        entetes["Content-Encoding"] = "gzip"
        return Response(compresse, media_type="text/javascript", headers=entetes)
    return Response(brut, media_type="text/javascript", headers=entetes)


app.starlette_app.router.routes.insert(
    0, Route("/plotly/{fichier}", _servir_plotly, methods=["GET"])
)
