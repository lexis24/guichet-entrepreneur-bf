"""Sélecteur de mode conversationnel (Assistant / Coach).

Composant léger — HTML + CSS + JS, sans dépendance externe — intégré à la
zone de saisie du chat, sur le modèle du bouton micro de ``voice_dictation``.

Principe UX : UN SEUL bouton « Mode : Assistant ▾ » qui ouvre un petit menu
contenant les deux modes, se referme après sélection et affiche le mode actif.

Intégration DOM
---------------
Le composant est rendu dans le ``footer`` de ``ui.chat_ui`` (comme le bouton
micro) puis déplacé par JavaScript juste AU-DESSUS de la barre de saisie
``.shiny-chat-input``, à l'intérieur de ``shiny-chat-container``.

Ce positionnement a été retenu après inspection du DOM réel de shinychat :
``.shiny-chat-input`` place le bouton d'envoi en ``position:absolute``
(``right:8px``) et le bouton micro est déjà ancré à ``right:56px``. Insérer un
bouton large à l'intérieur de la barre aurait chevauché le texte saisi ou
déplacé les boutons existants. La barre de saisie, le micro et le bouton
d'envoi restent donc strictement inchangés.

Côté serveur, une source de vérité unique : ``input.chat_mode()`` qui vaut
``"assistant"`` (défaut) ou ``"coach"``.
"""

from __future__ import annotations

from shiny import ui

import config

#: Identifiant de l'input Shiny alimenté par le composant.
MODE_INPUT_ID = "chat_mode"

_CSS = """
.gc-mode-bar {
    display: flex;
    align-items: center;
    padding: 0 4px 6px 4px;
}
.gc-mode-wrapper { position: relative; display: inline-block; }

/* Bouton déclencheur — reprend les codes visuels de .export-btn */
.gc-mode-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background-color: #ffffff;
    border: 1px solid #1a5276;
    border-radius: 8px;
    color: #1a5276;
    font-size: 12px;
    font-weight: 600;
    line-height: 1;
    padding: 5px 10px;
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 0.15s, color 0.15s;
}
.gc-mode-btn:hover { background-color: #eaf0f6; }
.gc-mode-btn[aria-expanded="true"] { background-color: #eaf0f6; }
.gc-mode-btn .gc-mode-caret { font-size: 10px; opacity: 0.75; }

/* Menu déroulant */
.gc-mode-menu {
    position: absolute;
    bottom: calc(100% + 6px);
    left: 0;
    min-width: 190px;
    background: #ffffff;
    border: 1px solid #dde1e7;
    border-radius: 10px;
    box-shadow: 0 6px 18px rgba(0,0,0,0.12);
    padding: 4px;
    z-index: 400;
    display: none;
}
.gc-mode-menu.open { display: block; }
.gc-mode-menu-title {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    color: #95a5a6;
    padding: 6px 10px 4px 10px;
    margin: 0;
    border-bottom: 1px solid #eef1f4;
}
.gc-mode-option {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    width: 100%;
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 8px 10px;
    margin-top: 2px;
    cursor: pointer;
    text-align: left;
    color: #2c3e50;
    font-size: 13px;
    transition: background-color 0.15s;
}
.gc-mode-option:hover { background-color: #eaf0f6; }
.gc-mode-option .gc-mode-check {
    width: 12px;
    flex-shrink: 0;
    color: #1a5276;
    font-weight: 700;
    visibility: hidden;
}
.gc-mode-option[aria-checked="true"] { background-color: #f4f8fb; }
.gc-mode-option[aria-checked="true"] .gc-mode-check { visibility: visible; }
.gc-mode-option[aria-checked="true"] .gc-mode-option-label { color: #1a5276; font-weight: 700; }
.gc-mode-option-label { font-weight: 600; display: block; }
.gc-mode-option-desc {
    display: block;
    font-size: 11px;
    color: #7f8c8d;
    line-height: 1.35;
    margin-top: 2px;
}

@media (max-width: 768px) {
    .gc-mode-bar { padding: 0 2px 4px 2px; }
    .gc-mode-btn { font-size: 11px; padding: 4px 8px; }
    .gc-mode-menu { min-width: 0; width: max-content; max-width: min(78vw, 260px); }
}
"""

_JS_TEMPLATE = """
(() => {
    const INPUT_ID = "__INPUT_ID__";
    const DEFAULT_MODE = "__DEFAULT_MODE__";
    const LABELS = __LABELS__;
    let current = DEFAULT_MODE;

    const bar = () => document.getElementById("gc-mode-bar");
    const btn = () => document.getElementById("gc-mode-btn");
    const menu = () => document.getElementById("gc-mode-menu");

    const closeMenu = () => {
        const m = menu(), b = btn();
        if (m) m.classList.remove("open");
        if (b) b.setAttribute("aria-expanded", "false");
    };
    const toggleMenu = () => {
        const m = menu(), b = btn();
        if (!m || !b) return;
        const open = m.classList.toggle("open");
        b.setAttribute("aria-expanded", open ? "true" : "false");
    };

    // IMPORTANT : n'écrire dans le DOM que si la valeur change réellement.
    // Une écriture inconditionnelle de textContent déclencherait le
    // MutationObserver ci-dessous, qui rappellerait render() → boucle infinie
    // et onglet figé.
    const render = () => {
        const label = document.getElementById("gc-mode-current");
        const texte = LABELS[current] || current;
        if (label && label.textContent !== texte) label.textContent = texte;
        document.querySelectorAll(".gc-mode-option").forEach(opt => {
            const etat = opt.dataset.mode === current ? "true" : "false";
            if (opt.getAttribute("aria-checked") !== etat) {
                opt.setAttribute("aria-checked", etat);
            }
        });
    };

    const setMode = (mode, notify) => {
        if (!LABELS[mode]) return;
        const changed = mode !== current;
        current = mode;
        render();
        if (window.Shiny && Shiny.setInputValue) {
            Shiny.setInputValue(INPUT_ID, current, {priority: "event"});
        }
        if (changed && notify && window.Shiny && Shiny.setInputValue) {
            Shiny.setInputValue(INPUT_ID + "_changed", Date.now(),
                {priority: "event"});
        }
    };

    const bind = () => {
        const b = btn();
        if (b && b.dataset.gcBound !== "true") {
            b.dataset.gcBound = "true";
            b.addEventListener("click", (event) => {
                event.stopPropagation();
                toggleMenu();
            });
        }
        document.querySelectorAll(".gc-mode-option").forEach(opt => {
            if (opt.dataset.gcBound === "true") return;
            opt.dataset.gcBound = "true";
            opt.addEventListener("click", (event) => {
                event.stopPropagation();
                setMode(opt.dataset.mode, true);
                closeMenu();
                b && b.focus();
            });
        });
    };

    // Place la barre de mode.
    //
    // Emplacement PRIVILÉGIÉ : le conteneur "#gc-toolbar" fourni par
    // l'application, situé HORS de la zone de messages.
    //
    // Pourquoi : dans shinychat, ".shiny-chat-input" est en
    // `position: sticky` à l'intérieur de ".shiny-chat-messages-wrapper",
    // qui est en `overflow: clip`. Une barre insérée juste avant l'input
    // appartient donc au flux scrollable : elle n'est visible qu'en bas du
    // défilement et se fait rogner pendant la génération d'une réponse.
    //
    // REPLI : si "#gc-toolbar" n'existe pas (composant réutilisé dans une
    // autre application), on revient au placement d'origine, au-dessus de
    // la zone de saisie.
    //
    // Soupape de sécurité : la zone de saisie est rendue par React ; si un
    // re-rendu devait systématiquement déplacer notre barre, on cesse
    // d'insister au bout de quelques tentatives plutôt que de rentrer dans
    // un ping-pong avec le framework.
    let deplacements = 0;
    const MAX_DEPLACEMENTS = 25;
    const placeBar = () => {
        const element = bar();
        if (!element) return false;

        const toolbar = document.getElementById("gc-toolbar");
        if (toolbar) {
            if (element.parentElement !== toolbar) {
                if (deplacements >= MAX_DEPLACEMENTS) return true;
                deplacements++;
                toolbar.appendChild(element);
            }
            return true;
        }

        const inputBar = document.querySelector("#chat .shiny-chat-input");
        if (!inputBar || !inputBar.parentElement) return false;
        if (element.nextElementSibling !== inputBar) {
            if (deplacements >= MAX_DEPLACEMENTS) return true;
            deplacements++;
            inputBar.parentElement.insertBefore(element, inputBar);
        }
        return true;
    };

    document.addEventListener("click", (event) => {
        const wrapper = document.querySelector(".gc-mode-wrapper");
        if (wrapper && !wrapper.contains(event.target)) closeMenu();
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closeMenu();
    });

    // ── Observateur DOM ──────────────────────────────────────────────
    // Trois protections indispensables :
    //  1. l'observateur est DÉCONNECTÉ pendant nos propres écritures DOM,
    //     sinon celles-ci le redéclenchent → boucle infinie, onglet figé ;
    //  2. le travail est regroupé dans un requestAnimationFrame, pour ne pas
    //     s'exécuter des milliers de fois pendant le streaming d'une réponse ;
    //  3. render() n'écrit que si la valeur a réellement changé.
    let observer = null;
    let planifie = false;

    const observe = () => {
        if (observer) {
            observer.observe(document.body, {childList: true, subtree: true});
        }
    };

    const rafraichir = () => {
        if (observer) observer.disconnect();
        try { placeBar(); bind(); render(); }
        finally { observe(); }
    };

    const planifier = () => {
        if (planifie) return;
        planifie = true;
        requestAnimationFrame(() => { planifie = false; rafraichir(); });
    };

    observer = new MutationObserver(planifier);
    rafraichir();
    // Valeur initiale : le serveur dispose du mode dès le démarrage.
    setMode(DEFAULT_MODE, false);
})();
"""


#: Description affichée sous chaque libellé du menu.
_DESCRIPTIONS = {
    config.MODE_ASSISTANT: "Répond à vos questions à partir de la base documentaire.",
    config.MODE_COACH: "Vous accompagne pas à pas : étapes, documents, prochaine action.",
}


def _option(mode: str, description: str) -> ui.Tag:
    return ui.tags.button(
        ui.tags.span("✓", class_="gc-mode-check", aria_hidden="true"),
        ui.tags.span(
            ui.tags.span(
                f"{config.MODE_ICONS[mode]} {config.MODE_LABELS[mode]}",
                class_="gc-mode-option-label",
            ),
            ui.tags.span(description, class_="gc-mode-option-desc"),
        ),
        type="button",
        class_="gc-mode-option",
        role="menuitemradio",
        aria_checked="true" if mode == config.DEFAULT_MODE else "false",
        **{"data-mode": mode},
    )


def mode_selector_ui():
    """Retourne le sélecteur de mode (bouton + menu + style + contrôleur JS).

    Un sélecteur n'a de sens qu'à partir de deux modes : lorsque ``config.MODES``
    n'en contient qu'un — cas du mode Coach désactivé (``COACH_ENABLED``) — rien
    n'est rendu. Le serveur reste correct sans le composant : ``_mode_actif()``
    retombe alors sur ``config.DEFAULT_MODE`` via ``normaliser_mode``.
    """
    import json

    if len(config.MODES) < 2:
        return ui.TagList()

    # Le contrôleur JS ne connaît que les modes activés : un identifiant absent
    # de LABELS est refusé par setMode().
    libelles_actifs = {mode: config.MODE_LABELS[mode] for mode in config.MODES}

    javascript = (
        _JS_TEMPLATE.replace("__INPUT_ID__", MODE_INPUT_ID)
        .replace("__DEFAULT_MODE__", config.DEFAULT_MODE)
        .replace("__LABELS__", json.dumps(libelles_actifs, ensure_ascii=False))
    )

    return ui.div(
        ui.tags.style(_CSS),
        ui.div(
            ui.tags.button(
                ui.tags.span("Mode : ", class_="gc-mode-prefix"),
                ui.tags.span(
                    config.MODE_LABELS[config.DEFAULT_MODE], id="gc-mode-current"
                ),
                ui.tags.span("▾", class_="gc-mode-caret", aria_hidden="true"),
                id="gc-mode-btn",
                type="button",
                class_="gc-mode-btn",
                title="Choisir le mode de conversation",
                aria_haspopup="true",
                aria_expanded="false",
            ),
            ui.div(
                ui.tags.p("Mode", class_="gc-mode-menu-title"),
                *[_option(mode, _DESCRIPTIONS[mode]) for mode in config.MODES],
                id="gc-mode-menu",
                class_="gc-mode-menu",
                role="menu",
                aria_label="Choisir le mode",
            ),
            class_="gc-mode-wrapper",
        ),
        ui.tags.script(javascript),
        id="gc-mode-bar",
        class_="gc-mode-bar",
    )
