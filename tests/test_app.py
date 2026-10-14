"""Tests des utilitaires applicatifs : journalisation, sources, modes, UI.

Google Sheets, Anthropic et Groq sont simulés : aucun appel réseau.
"""

from __future__ import annotations

import pytest

import app
import config
import models
import questions_suggestions as qs
from mode_selector import MODE_INPUT_ID, mode_selector_ui


# ── Journalisation Google Sheets ─────────────────────────────────────
class TestJournalisation:
    def test_numero_de_ligne_lu_dans_la_reponse_de_l_api(self):
        """Remplace len(get_all_values()), qui retéléchargeait la feuille."""
        reponse = {"updates": {"updatedRange": "Feuille 1!A42:F42"}}
        assert app._numero_ligne_ajoutee(reponse) == 42

    @pytest.mark.parametrize(
        "plage, attendu",
        [
            ("Feuille1!A2:F2", 2),
            ("'Ma feuille'!A1000:F1000", 1000),
            ("A7:F7", 7),
        ],
    )
    def test_variantes_de_plage(self, plage, attendu):
        assert app._numero_ligne_ajoutee({"updates": {"updatedRange": plage}}) == attendu

    @pytest.mark.parametrize("reponse", [{}, None, {"updates": {}}, "inattendu"])
    def test_reponse_inattendue_ne_leve_pas(self, reponse):
        assert app._numero_ligne_ajoutee(reponse) is None

    def test_une_seule_ecriture_par_echange(self, monkeypatch):
        """AVANT : save_to_sheets() ET _save_store() écrivaient chacun une ligne."""
        ecritures = []

        class _FeuilleSimulee:
            def append_row(self, valeurs, **kwargs):
                ecritures.append(valeurs)
                return {"updates": {"updatedRange": "Feuille1!A5:F5"}}

        monkeypatch.setattr(config, "SHEETS_ENABLED", True)
        monkeypatch.setattr(app, "_get_sheet", lambda: _FeuilleSimulee())

        lignes = []
        app.save_to_sheets("global", "Question ?", "Réponse.", mode="Assistant",
                           on_row=lignes.append)

        # La journalisation est asynchrone : on attend le thread.
        import threading
        for fil in threading.enumerate():
            if fil is not threading.current_thread() and fil.daemon:
                fil.join(timeout=5)

        assert len(ecritures) == 1, "une seule ligne doit être écrite"
        assert lignes == [5], "le numéro de ligne doit remonter à l'appelant"

    def test_colonnes_dans_l_ordre_attendu(self, monkeypatch):
        """Date | Thématiques | Question | Réponse | Note | Mode."""
        capture = []

        class _FeuilleSimulee:
            def append_row(self, valeurs, **kwargs):
                capture.append(valeurs)
                return {"updates": {"updatedRange": "Feuille1!A2:F2"}}

        monkeypatch.setattr(config, "SHEETS_ENABLED", True)
        monkeypatch.setattr(app, "_get_sheet", lambda: _FeuilleSimulee())
        app.save_to_sheets("Fiscalité", "Q", "R", mode="Coach")

        import threading
        for fil in threading.enumerate():
            if fil is not threading.current_thread() and fil.daemon:
                fil.join(timeout=5)

        ligne = capture[0]
        assert ligne[1] == "Fiscalité"
        assert ligne[2] == "Q"
        assert ligne[3] == "R"
        assert ligne[4] == ""      # note remplie plus tard, colonne 5
        assert ligne[5] == "Coach"

    def test_absence_de_configuration_ne_leve_pas(self, monkeypatch):
        """L'application doit fonctionner sans journalisation configurée."""
        monkeypatch.setattr(config, "SHEETS_ENABLED", False)
        app.save_to_sheets("global", "Q", "R")  # ne doit rien lever


class TestStreamingDiffere:
    """Non-régression : shinychat consomme le générateur EN TÂCHE DE FOND.

    ``append_message_stream`` enveloppe le générateur dans un
    ``reactive.extended_task`` et rend la main immédiatement. Tout
    post-traitement placé APRÈS l'appel s'exécute donc alors qu'aucun
    fragment n'a encore été produit : la journalisation ne partait jamais
    et l'indicateur de génération était masqué en quelques millisecondes.

    Le post-traitement doit vivre dans le ``finally`` du générateur.
    """

    @staticmethod
    def _fabriquer_generateur(fragments, journal, etats):
        collected = []

        async def async_stream():
            try:
                for fragment in fragments:
                    collected.append(fragment)
                    yield fragment
            finally:
                etats.append(False)
                complet = "".join(collected)
                if complet.strip():
                    journal.append(complet)

        return async_stream

    def test_post_traitement_apres_consommation_complete(self):
        import asyncio

        journal, etats = [], []
        generateur = self._fabriquer_generateur(
            ["Le taux ", "de TVA ", "est de 18 %."], journal, etats
        )

        async def scenario():
            flux = generateur()
            # Reproduit le comportement de shinychat : la création du
            # générateur ne déclenche rien.
            assert journal == [], "rien ne doit être journalisé avant consommation"
            assert etats == [], "l'indicateur ne doit pas être arrêté avant la fin"
            return "".join([fragment async for fragment in flux])

        rendu = asyncio.run(scenario())

        assert rendu == "Le taux de TVA est de 18 %."
        assert journal == ["Le taux de TVA est de 18 %."], "journalisation manquante"
        assert etats == [False], "l'indicateur doit être arrêté une fois, à la fin"

    def test_post_traitement_meme_en_cas_d_erreur(self):
        import asyncio

        journal, etats = [], []
        collected = []

        async def async_stream():
            try:
                collected.append("Début de réponse.")
                yield "Début de réponse."
                raise RuntimeError("panne du modèle en cours de flux")
            except Exception:
                yield "\n\n_Une erreur temporaire est survenue._"
            finally:
                etats.append(False)
                if "".join(collected).strip():
                    journal.append("".join(collected))

        async def scenario():
            return "".join([f async for f in async_stream()])

        rendu = asyncio.run(scenario())

        assert "erreur temporaire" in rendu
        assert etats == [False], "l'indicateur doit être arrêté même en erreur"
        assert journal, "la réponse partielle doit tout de même être journalisée"

    def test_effet_de_frappe_configure(self):
        """L'effet de frappe mot à mot est conservé et réglable."""
        assert config.STREAM_WORD_DELAY == 0.02

    def test_decoupage_mot_a_mot_preserve_le_texte(self):
        """La restitution mot à mot ne doit rien ajouter ni perdre."""
        fragments = ["Le capital ", "social est ", "librement fixé."]
        rendu = []
        for fragment in fragments:
            mots = fragment.split(" ")
            for i, mot in enumerate(mots):
                rendu.append((" " + mot) if i > 0 else mot)
        assert "".join(rendu) == "".join(fragments)


# ── Bloc « Sources » ─────────────────────────────────────────────────
class TestBlocSources:
    def test_liste_les_documents_avec_leur_annee(self):
        bloc = app._formater_sources([
            {"libelle": "code general impots 2025", "annee": "2025", "passages": 3},
            {"libelle": "arrete 110 ifu dgi 2023", "annee": "2023", "passages": 1},
        ])
        assert "code general impots 2025 (2025)" in bloc
        assert "arrete 110 ifu dgi 2023 (2023)" in bloc
        assert bloc.startswith("**Sources consultées**")

    def test_document_sans_annee(self):
        bloc = app._formater_sources([
            {"libelle": "modele statuts societe", "annee": None, "passages": 1}
        ])
        assert "modele statuts societe" in bloc
        assert "(None)" not in bloc

    def test_aucune_source_aucun_bloc(self):
        assert app._formater_sources([]) == ""


# ── Conteneur d'état thread-safe ─────────────────────────────────────
class TestBoite:
    def test_lecture_ecriture(self):
        boite = app._Boite(None)
        assert boite.get() is None
        boite.set(42)
        assert boite.get() == 42

    def test_ecritures_concurrentes(self):
        import threading

        boite = app._Boite([])

        def _ajouter(n):
            for i in range(50):
                courant = list(boite.get())
                courant.append((n, i))
                boite.set(courant)

        fils = [threading.Thread(target=_ajouter, args=(n,)) for n in range(4)]
        for fil in fils:
            fil.start()
        for fil in fils:
            fil.join()
        assert isinstance(boite.get(), list)


# ── Sécurité : garde-fous d'entrée ───────────────────────────────────
class TestSecurite:
    def test_longueur_maximale_definie_et_raisonnable(self):
        assert config.MAX_QUESTION_LENGTH == 2000

    def test_une_question_metier_longue_reste_acceptee(self, questions_reference):
        """Le plafond ne doit jamais bloquer une question légitime."""
        for question in questions_reference:
            assert len(question) < config.MAX_QUESTION_LENGTH

        question_detaillee = (
            "Je souhaite créer une SARL pluripersonnelle avec trois associés "
            "au Burkina Faso. " * 8
        )
        assert len(question_detaillee) < config.MAX_QUESTION_LENGTH

    def test_limite_de_debit_configuree(self):
        assert config.RATE_LIMIT_MAX_QUESTIONS == 30
        assert config.RATE_LIMIT_WINDOW_SECONDS == 3600

    def test_fenetre_glissante(self):
        """Reproduit la logique de _limite_debit_atteinte()."""
        import time

        horodatages = []

        def atteinte():
            maintenant = time.monotonic()
            horodatages[:] = [
                t for t in horodatages
                if maintenant - t < config.RATE_LIMIT_WINDOW_SECONDS
            ]
            if len(horodatages) >= config.RATE_LIMIT_MAX_QUESTIONS:
                return True
            horodatages.append(maintenant)
            return False

        for _ in range(config.RATE_LIMIT_MAX_QUESTIONS):
            assert atteinte() is False
        assert atteinte() is True

        # Une fois la fenêtre expirée, l'accès est rétabli.
        horodatages[:] = [t - config.RATE_LIMIT_WINDOW_SECONDS - 1 for t in horodatages]
        assert atteinte() is False


# ── Modes Assistant / Coach (comportement existant préservé) ─────────
class TestModes:
    def test_les_deux_modes_existent(self):
        assert config.MODES == ("assistant", "coach")

    def test_modele_principal_inchange(self):
        """Contrainte explicite du projet : claude-opus-5."""
        assert config.CHAT_MODEL == "claude-opus-5"

    @pytest.mark.parametrize(
        "entree, attendu",
        [("assistant", "assistant"), ("coach", "coach"), ("COACH", "coach"),
         ("  Coach  ", "coach"), (None, "assistant"), ("", "assistant"),
         (42, "assistant"), ("inconnu", "assistant")],
    )
    def test_normalisation(self, entree, attendu):
        assert config.normaliser_mode(entree) == attendu

    def test_prompts_distincts_par_mode(self):
        from prompts import ASSISTANT_SYSTEM_PROMPT, COACH_SYSTEM_PROMPT

        assert models.system_prompt_for_mode("assistant") is ASSISTANT_SYSTEM_PROMPT
        assert models.system_prompt_for_mode("coach") is COACH_SYSTEM_PROMPT
        assert ASSISTANT_SYSTEM_PROMPT != COACH_SYSTEM_PROMPT

    def test_bascule_de_mode_conserve_l_historique(self):
        """apply_mode permute le prompt système sans toucher aux tours."""

        class _ClientSimule:
            def __init__(self):
                self.system_prompt = "initial"
                self.turns = ["tour 1", "tour 2"]

        client = _ClientSimule()
        assert models.apply_mode(client, "coach") == "coach"
        assert client.turns == ["tour 1", "tour 2"], "les tours doivent survivre"
        from prompts import COACH_SYSTEM_PROMPT
        assert client.system_prompt == COACH_SYSTEM_PROMPT

    def test_parametres_de_recherche_par_mode(self):
        assert config.RETRIEVAL_PARAMS["coach"]["top_k"] > \
               config.RETRIEVAL_PARAMS["assistant"]["top_k"]
        assert config.RETRIEVAL_PARAMS["coach"]["top_n"] > \
               config.RETRIEVAL_PARAMS["assistant"]["top_n"]

    def test_barre_outils_hors_zone_scrollable(self):
        """Non-régression : le sélecteur de mode et le bouton « Arrêter »
        doivent vivre dans une rangée stable de `.chat-column`.

        Placés avant `.shiny-chat-input`, ils appartenaient au flux
        scrollable (`.shiny-chat-messages-wrapper` est en `overflow: clip`,
        l'input est `position: sticky`) : ils n'apparaissaient qu'en bas du
        défilement et se faisaient rogner pendant la génération.
        """
        html = str(app.app_ui)
        assert 'id="gc-toolbar"' in html

        # La rangée doit se situer APRÈS la zone de messages et AVANT la
        # barre de notation.
        i_messages = html.index('class="chat-messages-wrapper"')
        i_toolbar = html.index('id="gc-toolbar"')
        i_notation = html.index('class="rating-bar"')
        assert i_messages < i_toolbar < i_notation

    def test_placement_du_selecteur_cible_la_barre_outils(self):
        html = str(mode_selector_ui())
        assert 'getElementById("gc-toolbar")' in html
        # Le repli d'origine reste présent : le composant demeure autonome.
        assert '.shiny-chat-input' in html

    def test_selecteur_de_mode_rendu(self):
        """Le composant existant doit continuer à produire ses ancres DOM."""
        html = str(mode_selector_ui())
        assert MODE_INPUT_ID == "chat_mode"
        assert 'id="gc-mode-bar"' in html
        assert 'id="gc-mode-btn"' in html
        assert 'data-mode="assistant"' in html
        assert 'data-mode="coach"' in html


# ── Mise en veille du mode Coach (COACH_ENABLED) ─────────────────────
class TestCoachDesactivable:
    """Le Coach doit disparaître de l'interface sans casser le serveur.

    ``config.MODES`` est neutralisé plutôt que la variable d'environnement :
    ``COACH_ENABLED`` n'est lu qu'à l'import de ``config``, et recharger le
    module remplacerait l'objet partagé par ``models`` et ``rag_pipeline``.
    """

    @pytest.fixture(autouse=True)
    def _coach_desactive(self, monkeypatch):
        monkeypatch.setattr(config, "COACH_ENABLED", False)
        monkeypatch.setattr(config, "MODES", (config.MODE_ASSISTANT,))

    def test_un_mode_coach_recu_du_navigateur_retombe_sur_assistant(self):
        """Onglet resté ouvert ou requête forgée : aucune fuite du mode."""
        assert config.normaliser_mode("coach") == config.MODE_ASSISTANT
        assert config.normaliser_mode("Coach") == config.MODE_ASSISTANT

    def test_aucun_selecteur_rendu_avec_un_seul_mode(self):
        html = str(mode_selector_ui())
        assert html.strip() == ""
        assert "coach" not in html.lower()


# ── Questions suggérées ──────────────────────────────────────────────
class TestSuggestions:
    def test_sans_theme_la_liste_reste_parcourable(self):
        """AVANT : 160 questions dans un menu déroulant."""
        suggestions = qs.get_questions_suggerees([])
        assert len(suggestions) == qs.NB_SUGGESTIONS_SANS_THEME
        assert len(qs.toutes_les_questions()) > 100

    def test_echantillon_varie_entre_thematiques(self):
        """Pas neuf questions de fiscalité."""
        suggestions = set(qs.get_questions_suggerees([]))
        themes_couverts = {
            cle
            for cle, questions in qs.QUESTIONS_PAR_THEME.items()
            if suggestions & set(questions)
        }
        assert len(themes_couverts) >= 5

    def test_suggestions_sans_doublon(self):
        suggestions = qs.get_questions_suggerees([])
        assert len(suggestions) == len(set(suggestions))

    def test_une_thematique_donne_sa_liste_complete(self):
        """Comportement inchangé dès qu'un filtre est posé."""
        attendues = qs.QUESTIONS_PAR_THEME["marche_publics"]
        assert qs.get_questions_suggerees(["Marchés publics"]) == attendues

    def test_plusieurs_thematiques_sont_cumulees(self):
        resultat = qs.get_questions_suggerees(
            ["Marchés publics", "Droit social"]
        )
        assert len(resultat) == (
            len(qs.QUESTIONS_PAR_THEME["marche_publics"])
            + len(qs.QUESTIONS_PAR_THEME["droit_social_travail"])
        )

    def test_mode_coach_a_sa_propre_banque(self):
        assistant = set(qs.get_questions_suggerees(["Marchés publics"]))
        coach = set(qs.get_questions_suggerees(["Marchés publics"], mode="coach"))
        assert coach and not (coach & assistant)

    def test_thematique_inconnue_ignoree(self):
        assert qs.get_questions_suggerees(["Thématique inexistante"]) == []

    def test_toutes_les_thematiques_de_config_sont_couvertes(self):
        """Aucun filtre de la sidebar ne doit renvoyer une liste vide."""
        for libelle in config.THEMATIQUES:
            assert qs.get_questions_suggerees([libelle]), libelle


# ── Exports PDF / Word (mode Coach compris) ──────────────────────────
class TestExports:
    REPONSE_COACH = """## Créer votre SARL — feuille de route

**Étape 1 — Réunir les documents**

1. Pièce d'identité des associés
2. Statuts signés
   - Version notariée
   - Version simple
3. Justificatif de domiciliation

| Formalité | Coût | Délai |
|---|---|---|
| RCCM | 25 000 FCFA | 3 jours |
| IFU | Gratuit | 1 jour |

> 📖 *"Le capital social est librement fixé par les statuts"*
> — *Acte uniforme OHADA*, article 311

**Prochaine action :** prendre rendez-vous au CEFORE.
"""

    @pytest.fixture
    def conversation(self):
        return [
            {"role": "assistant", "content": app.MESSAGE_ACCUEIL},
            {"role": "user", "content": "Je veux créer ma SARL."},
            {"role": "assistant", "content": self.REPONSE_COACH},
            {"role": "assistant", "content": app._formater_sources([
                {"libelle": "au societes commerciales groupements 2014",
                 "annee": "2014", "passages": 2}
            ])},
        ]

    def test_export_word_produit_un_docx(self, conversation):
        from exports import generer_word

        donnees = generer_word(conversation)
        assert isinstance(donnees, bytes)
        assert donnees[:2] == b"PK", "un .docx est une archive ZIP"
        assert len(donnees) > 5000

    def test_export_pdf_produit_un_pdf(self, conversation):
        from exports import generer_pdf

        donnees = generer_pdf(conversation)
        assert isinstance(donnees, bytes)
        assert donnees[:5] == b"%PDF-"
        assert len(donnees) > 3000

    def test_structure_markdown_du_mode_coach_analysee(self):
        """Titres, listes imbriquées, tableau et citation sont reconnus."""
        from exports import MarkdownParser

        blocs = MarkdownParser().parse(self.REPONSE_COACH)
        types = {bloc["type"] for bloc in blocs}
        assert "heading" in types
        assert "ordered_list" in types
        assert "table" in types
        assert "blockquote" in types

    def test_export_d_une_conversation_vide(self):
        from exports import generer_pdf, generer_word

        assert generer_word([])[:2] == b"PK"
        assert generer_pdf([])[:5] == b"%PDF-"


# ── Dictée vocale (préservée) ────────────────────────────────────────
class TestDicteeVocale:
    def test_module_importable_et_ui_rendue(self):
        from voice_dictation import voice_dictation_ui

        html = str(voice_dictation_ui(target_input_id="chat_user_input"))
        assert "voice-dictation-chat-user-input" in html

    def test_enregistrement_trop_volumineux_refuse(self):
        from voice_dictation import transcribe_audio

        with pytest.raises(ValueError, match="volumineux"):
            transcribe_audio(b"x" * (26 * 1024 * 1024), file_extension=".webm")

    def test_transcription_utilise_groq_whisper(self, monkeypatch):
        import voice_dictation as vd

        class _Transcriptions:
            @staticmethod
            def create(**kwargs):
                assert kwargs.get("language") == "fr"

                class _R:
                    text = "  Comment créer une SARL ?  "

                return _R()

        class _ClientSimule:
            audio = type("audio", (), {"transcriptions": _Transcriptions})()

        monkeypatch.setattr(vd, "_get_groq_client", lambda: _ClientSimule())
        transcrit = vd.transcribe_audio(b"audio", file_extension=".webm")
        assert transcrit == "Comment créer une SARL ?"


# ── Configuration ────────────────────────────────────────────────────
class TestConfiguration:
    def test_fonctionnalites_optionnelles_degradent_sans_planter(self):
        """SHEETS_ENABLED / VOICE_ENABLED sont de simples drapeaux.

        Ils permettent à l'application de démarrer même si la journalisation
        ou la dictée ne sont pas configurées, au lieu d'échouer à l'import.
        (Leur valeur dépend du .env éventuellement présent sur la machine :
        le test porte sur le mécanisme, pas sur une valeur particulière.)
        """
        assert isinstance(config.SHEETS_ENABLED, bool)
        assert isinstance(config.VOICE_ENABLED, bool)
        assert config.SHEETS_ENABLED == bool(
            config.GOOGLE_SHEET_ID and config.GOOGLE_CREDENTIALS_JSON
        )

    def test_message_de_repli_coherent_avec_les_prompts(self):
        from prompts import ASSISTANT_SYSTEM_PROMPT

        assert config.MESSAGE_AUCUN_RESULTAT in ASSISTANT_SYSTEM_PROMPT

    def test_toutes_les_thematiques_ont_une_cle_technique(self):
        for libelle, cle in config.THEMATIQUES.items():
            assert cle and " " not in cle, libelle


# ── Cause des coupures de connexion ──────────────────────────────────
class TestCauseCoupure:
    @pytest.mark.parametrize(
        "faits, cause",
        [
            ({"code": 1012, "en_ligne": True}, "redémarrage du serveur"),
            ({"code": 1001, "en_ligne": True}, "redémarrage du serveur"),
            ({"code": 1011, "en_ligne": True}, "(ping)"),
            ({"code": 1006, "en_ligne": False}, "réseau coupé"),
            ({"code": 1006, "en_ligne": True, "masque_s": 240}, "veille"),
            ({"code": 1006, "en_ligne": True, "reseau_change": True}, "changement de réseau"),
            ({"code": 1006, "en_ligne": True}, "coupure réseau passagère"),
            # Coupure détectée au RETOUR du réseau.
            ({"code": 1006, "en_ligne": True, "hors_ligne_s": 60}, "réseau coupé"),
            # iPhone : onLine reste vrai sans réseau, seules les sondes /ping
            # échouent (constaté en production).
            ({"code": 1006, "en_ligne": True, "injoignable_s": 540}, "réseau coupé"),
            ({"code": 1006, "en_ligne": True, "injoignable_s": 0}, "réseau coupé"),
            # Réponse HTTP en erreur : le réseau fonctionnait.
            ({"code": 1006, "en_ligne": True, "serveur_hs_s": 30}, "serveur ou proxy en panne"),
        ],
    )
    def test_cause_probable(self, faits, cause):
        assert cause in app.decrire_coupure(faits)

    def test_perte_de_reseau_prime_sur_la_veille(self):
        """Réseau coupé ET onglet masqué : la perte de réseau est la cause directe."""
        ligne = app.decrire_coupure({"code": 1006, "en_ligne": True,
                                     "hors_ligne_s": 45, "masque_s": 120})
        assert "réseau coupé" in ligne
        assert "en ligne à la détection" in ligne
        assert "réseau perdu pendant 45 s" in ligne

    def test_erreur_serveur_prime_sur_l_etat_du_reseau(self):
        """Une réponse HTTP prouve que le réseau de l'utilisateur fonctionnait."""
        ligne = app.decrire_coupure({"code": 1006, "en_ligne": False,
                                     "injoignable_s": 10, "serveur_hs_s": 25})
        assert "serveur ou proxy en panne" in ligne
        assert "serveur injoignable pendant 10 s" in ligne
        assert "serveur en erreur pendant 25 s" in ligne

    def test_route_ping_vide_et_non_mise_en_cache(self):
        """Sondée après une coupure, sur données mobiles : réponse vide."""
        from starlette.testclient import TestClient

        r = TestClient(app.app).get("/ping")
        assert r.status_code == 204
        assert r.content == b""
        assert r.headers["cache-control"] == "no-store"

    def test_le_serveur_prime_sur_l_etat_du_navigateur(self):
        """Un redémarrage reste un redémarrage, même onglet masqué."""
        ligne = app.decrire_coupure({"code": 1012, "en_ligne": False, "masque_s": 600})
        assert "redémarrage du serveur" in ligne

    def test_details_lisibles(self):
        ligne = app.decrire_coupure({
            "code": 1006, "en_ligne": True, "masque_s": 300,
            "type_reseau": "4g", "mobile": True,
            "duree_session_s": 754, "retour_apres_s": 42,
        })
        for morceau in ("code 1006", "onglet masqué pendant 300 s", "réseau 4g",
                        "mobile", "session de 12 min 34 s", "retour 42 s plus tard"):
            assert morceau in ligne

    @pytest.mark.parametrize(
        "faits",
        [
            None, "texte", [], {},
            {"code": "abc", "masque_s": True, "type_reseau": 5},
            # json.loads (messages Shiny) accepte NaN et Infinity.
            {"code": float("inf"), "masque_s": float("nan"), "duree_session_s": float("-inf")},
        ],
    )
    def test_donnees_du_navigateur_douteuses(self, faits):
        """Les faits viennent du client : rien ne doit lever d'exception."""
        assert app.decrire_coupure(faits).startswith("Coupure")

    def test_pas_de_fausse_ligne_de_journal(self):
        """Un retour à la ligne venu du client ne doit pas forger une ligne."""
        ligne = app.decrire_coupure({"code": 1006, "type_reseau": "4g\n[Connexion] FAUX"})
        assert "\n" not in ligne and "FAUX" not in ligne
