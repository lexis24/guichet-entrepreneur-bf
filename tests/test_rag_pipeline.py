"""Tests du pipeline RAG — qualité du contexte transmis au modèle.

Aucun accès réseau : les appels Voyage AI et Neon sont remplacés par des
doubles via ``monkeypatch``.
"""

from __future__ import annotations

import pytest

import config
import rag_pipeline as rp


# ── Seuil de pertinence ──────────────────────────────────────────────
class TestSeuilPertinence:
    def test_ecarte_les_passages_sous_le_seuil(self, documents):
        retenus = rp.filtrer_par_pertinence(documents)
        assert all(d["rerank_score"] >= config.RERANK_THRESHOLD for d in retenus)
        # Le passage hors-sujet (0.24) doit disparaître.
        assert not any(d["rerank_score"] == 0.24 for d in retenus)

    def test_conserve_tous_les_passages_pertinents(self, documents):
        assert len(rp.filtrer_par_pertinence(documents)) == 6

    def test_seuil_sous_le_plancher_des_questions_legitimes(self):
        """Le seuil ne doit jamais rejeter une question légitime.

        Mesures sur rerank-2 : questions légitimes ≥ 0.67, hors-sujet ≤ 0.48.
        Le seuil retenu (0.30) est délibérément PERMISSIF : il passe sous le
        plancher du hors-sujet pour privilégier le rappel, le tri final
        revenant au modèle via sa règle de repli. La borne haute (0.67) est
        donc la seule contrainte dure — au-delà, des questions légitimes
        seraient silencieusement écartées.
        """
        assert 0 < config.RERANK_THRESHOLD < 0.67

    def test_document_sans_score_est_conserve(self):
        """Reranking indisponible → mieux vaut un contexte non filtré."""
        docs = [{"source": "a.pdf", "thematique": "t", "contenu": "x", "score": 0.5}]
        assert len(rp.filtrer_par_pertinence(docs)) == 1


# ── Limite du nombre de passages par source ──────────────────────────
class TestLimiteParSource:
    def test_jamais_plus_de_trois_passages_par_document(self, documents):
        retenus = rp.limiter_par_source(documents)
        compte = {}
        for doc in retenus:
            compte[doc["source"]] = compte.get(doc["source"], 0) + 1
        assert max(compte.values()) <= config.MAX_CHUNKS_PER_SOURCE
        assert compte["code_general_impots_2025.pdf"] == 3

    def test_conserve_les_meilleurs_passages_pas_un_echantillon(self, documents):
        """Le 4e passage du CGI 2025 (0.80) est écarté, pas le 1er (0.91)."""
        retenus = rp.limiter_par_source(documents)
        gardes = [
            d["rerank_score"]
            for d in retenus
            if d["source"] == "code_general_impots_2025.pdf"
        ]
        assert gardes == [0.91, 0.88, 0.84]

    def test_preserve_l_ordre_de_pertinence_global(self, documents):
        retenus = rp.limiter_par_source(documents)
        scores = [d["rerank_score"] for d in retenus]
        assert scores == sorted(scores, reverse=True)

    def test_ne_supprime_rien_si_les_sources_sont_variees(self):
        docs = [
            {"source": f"doc_{i}.pdf", "thematique": "t", "contenu": "x",
             "rerank_score": 0.9 - i / 100}
            for i in range(6)
        ]
        assert len(rp.limiter_par_source(docs)) == 6

    def test_limite_configurable(self, documents):
        retenus = rp.limiter_par_source(documents, maximum=1)
        assert len(retenus) == len({d["source"] for d in documents})

    def test_un_meme_fichier_sous_deux_thematiques_est_distingue(self):
        docs = [
            {"source": "a.pdf", "thematique": "fiscalite", "contenu": "x", "rerank_score": 0.9},
            {"source": "a.pdf", "thematique": "douane", "contenu": "y", "rerank_score": 0.8},
        ]
        assert len(rp.limiter_par_source(docs, maximum=1)) == 2


# ── Déduplication et construction des sources ────────────────────────
class TestSources:
    def test_une_entree_par_document(self, documents):
        sources = rp.construire_sources(rp.limiter_par_source(documents))
        fichiers = [s["fichier"] for s in sources]
        assert len(fichiers) == len(set(fichiers))

    def test_compte_les_passages_par_document(self, documents):
        sources = rp.construire_sources(rp.limiter_par_source(documents))
        cgi = next(s for s in sources if s["fichier"] == "code_general_impots_2025.pdf")
        assert cgi["passages"] == 3

    def test_ordonnees_par_pertinence(self, documents):
        sources = rp.construire_sources(rp.limiter_par_source(documents))
        assert sources[0]["fichier"] == "code_general_impots_2025.pdf"

    def test_liste_vide_si_aucun_document(self):
        assert rp.construire_sources([]) == []


# ── Métadonnées déduites du nom de fichier ───────────────────────────
class TestMetadonnees:
    @pytest.mark.parametrize(
        "fichier, attendu",
        [
            ("code_general_impots_2025.pdf", "2025"),
            ("code_general_impots_2021.pdf", "2021"),
            ("arrete_110_ifu_dgi_2023.pdf", "2023"),
            ("loi_finances_2024_2026.pdf", "2026"),  # la plus récente
            ("modele_statuts_societe.pdf", None),
            ("", None),
        ],
    )
    def test_extraction_annee(self, fichier, attendu):
        assert rp.extraire_annee(fichier) == attendu

    def test_nom_lisible(self):
        assert rp.nettoyer_nom_source("code_general_impots_2025.pdf") == (
            "code general impots 2025"
        )

    def test_nom_vide_a_un_repli(self):
        assert rp.nettoyer_nom_source("") == "Document"

    def test_annee_injectee_dans_le_contexte(self, documents):
        """Permet au modèle d'arbitrer entre CGI 2021 et CGI 2025."""
        contexte = rp.build_context(documents[:1])
        assert "année : 2025" in contexte

    def test_contexte_sans_annee_reste_valide(self):
        docs = [{"source": "modele_statuts_societe.pdf", "thematique": "t",
                 "contenu": "Article 1er"}]
        contexte = rp.build_context(docs)
        assert "[Source : modele_statuts_societe.pdf]" in contexte
        assert "année" not in contexte


# ── Historique et résolution d'anaphores ─────────────────────────────
class TestHistorique:
    HIST = [{"question": "Comment créer une SARL au Burkina Faso ?",
             "resume": "Immatriculation au CEFORE, statuts notariés."}]

    def test_question_courte_est_enrichie(self):
        enrichie = rp._question_de_recherche("Et combien faut-il de capital ?", self.HIST)
        assert "SARL" in enrichie
        assert "capital" in enrichie

    def test_question_longue_reste_intacte(self):
        question = (
            "Quelles sont les obligations comptables annuelles d'une SARL "
            "soumise au régime du réel normal au Burkina Faso en 2025 ?"
        )
        assert rp._question_de_recherche(question, self.HIST) == question

    def test_sans_historique_la_question_est_inchangee(self):
        assert rp._question_de_recherche("Et le capital ?", []) == "Et le capital ?"

    def test_historique_pre_resume_ne_declenche_aucun_appel_modele(self, monkeypatch):
        """Le résumé est calculé une fois par réponse, pas à chaque question."""

        def _interdit(*args, **kwargs):
            raise AssertionError("resumer_reponse ne doit pas être appelé ici")

        monkeypatch.setattr(rp, "resumer_reponse", _interdit)
        bloc = rp.build_history_block(self.HIST)
        assert "HISTORIQUE RÉCENT" in bloc
        assert "CEFORE" in bloc

    def test_format_brut_reste_supporte(self, monkeypatch):
        monkeypatch.setattr(rp, "resumer_reponse", lambda r, q: "résumé court")
        bloc = rp.build_history_block(
            [{"role": "user", "content": "Question ?"},
             {"role": "assistant", "content": "R" * 500}]
        )
        assert "Utilisateur : Question ?" in bloc
        assert "résumé court" in bloc

    def test_historique_vide(self):
        assert rp.build_history_block([]) == ""

    def test_historique_borne(self):
        hist = [{"question": f"Q{i}", "resume": f"R{i}"} for i in range(10)]
        bloc = rp.build_history_block(hist)
        assert "Q9" in bloc
        assert "Q0" not in bloc

    def test_reponse_courte_non_resumee(self, monkeypatch):
        """Sous le seuil, aucun appel au modèle de résumé."""
        monkeypatch.setattr(
            rp, "resumer_reponse", rp.resumer_reponse
        )  # fonction réelle, mais sans réseau attendu
        courte = "Le taux est de 18 %."
        assert rp.resumer_reponse(courte, "TVA ?") == courte


# ── Pipeline complet, modes Assistant et Coach ───────────────────────
@pytest.fixture
def pipeline_simule(monkeypatch, documents):
    """Remplace Voyage AI et Neon ; enregistre les paramètres reçus."""
    appels = {}

    def _retrieve(question, themes=[], top_k=None):
        appels["question"] = question
        appels["themes"] = themes
        appels["top_k"] = top_k
        return list(documents)

    def _rerank(question, docs, top_n=None):
        appels["top_n"] = top_n
        return list(docs)[:top_n] if top_n else list(docs)

    monkeypatch.setattr(rp, "retrieve_documents", _retrieve)
    monkeypatch.setattr(rp, "rerank_documents", _rerank)
    return appels


class TestPipelineComplet:
    def test_mode_assistant_utilise_ses_parametres(self, pipeline_simule):
        rp.preparer_requete("Quel est le taux de TVA ?", mode=config.MODE_ASSISTANT)
        assert pipeline_simule["top_k"] == config.ASSISTANT_TOP_K == 30
        assert pipeline_simule["top_n"] == config.ASSISTANT_TOP_N == 5

    def test_mode_coach_utilise_ses_parametres(self, pipeline_simule):
        rp.preparer_requete("Je veux créer mon entreprise", mode=config.MODE_COACH)
        assert pipeline_simule["top_k"] == config.COACH_TOP_K == 40
        assert pipeline_simule["top_n"] == config.COACH_TOP_N == 8

    def test_mode_inconnu_bascule_sur_le_defaut(self, pipeline_simule):
        resultat = rp.preparer_requete("Question ?", mode="n'importe quoi")
        assert resultat.mode == config.DEFAULT_MODE

    def test_les_deux_regles_sont_appliquees_au_contexte_final(self, pipeline_simule):
        resultat = rp.preparer_requete("Quel est le taux de TVA ?")
        compte = {}
        for doc in resultat.documents:
            compte[doc["source"]] = compte.get(doc["source"], 0) + 1
        assert max(compte.values()) <= config.MAX_CHUNKS_PER_SOURCE
        assert all(
            d["rerank_score"] >= config.RERANK_THRESHOLD for d in resultat.documents
        )

    def test_sources_correspondent_aux_documents_transmis(self, pipeline_simule):
        """Les sources sont établies côté Python, jamais inventées."""
        resultat = rp.preparer_requete("Quel est le taux de TVA ?")
        attendues = {d["source"] for d in resultat.documents}
        assert {s["fichier"] for s in resultat.sources} == attendues
        for source in resultat.sources:
            assert source["fichier"] in resultat.prompt

    def test_transition_ajoutee_au_changement_de_mode(self, pipeline_simule):
        resultat = rp.preparer_requete(
            "Aide-moi", mode=config.MODE_COACH,
            mode_precedent=config.MODE_ASSISTANT, conversation_commencee=True,
        )
        from prompts import COACH_TRANSITION_INSTRUCTION
        assert resultat.prompt.startswith(COACH_TRANSITION_INSTRUCTION)

    def test_pas_de_transition_sans_changement_de_mode(self, pipeline_simule):
        resultat = rp.preparer_requete(
            "Question ?", mode=config.MODE_ASSISTANT,
            mode_precedent=config.MODE_ASSISTANT, conversation_commencee=True,
        )
        assert resultat.prompt.startswith("Contexte documentaire :")

    def test_historique_transmis_au_prompt(self, pipeline_simule):
        resultat = rp.preparer_requete(
            "Et combien faut-il de capital ?",
            historique=[{"question": "Comment créer une SARL ?",
                         "resume": "Via le CEFORE."}],
        )
        assert "HISTORIQUE RÉCENT" in resultat.prompt
        # La recherche a bien été enrichie de la question précédente.
        assert "SARL" in pipeline_simule["question"]

    def test_compatibilite_build_prompt_for_mode(self, pipeline_simule):
        prompt = rp.build_prompt_for_mode("Quel est le taux de TVA ?")
        assert isinstance(prompt, str)
        assert "Question actuelle :" in prompt


class TestReplietErreurs:
    def test_aucun_passage_pertinent_declenche_le_repli(self, monkeypatch):
        """Aucune preuve documentaire → pas de réponse juridique fabriquée."""
        faibles = [
            # Score choisi nettement sous RERANK_THRESHOLD (0.30) : le test
            # porte sur le repli, pas sur le réglage exact du seuil.
            {"source": "hors_sujet.pdf", "thematique": "t", "contenu": "x",
             "rerank_score": 0.15},
        ]
        monkeypatch.setattr(rp, "retrieve_documents", lambda *a, **k: faibles)
        monkeypatch.setattr(rp, "rerank_documents", lambda *a, **k: faibles)

        resultat = rp.preparer_requete("Quelle est la recette du tiramisu ?")
        assert resultat.aucun_resultat is True
        assert resultat.prompt == ""
        assert resultat.documents == []
        assert resultat.sources == []

    def test_aucun_document_trouve(self, monkeypatch):
        monkeypatch.setattr(rp, "retrieve_documents", lambda *a, **k: [])
        monkeypatch.setattr(rp, "rerank_documents", lambda *a, **k: [])
        assert rp.preparer_requete("Question ?").aucun_resultat is True

    def test_panne_de_la_base_remonte_l_erreur(self, monkeypatch):
        """L'appelant doit pouvoir présenter un message clair (cf. app.py)."""
        import psycopg2

        def _panne(*args, **kwargs):
            raise psycopg2.OperationalError("connexion refusée")

        monkeypatch.setattr(rp, "retrieve_documents", _panne)
        with pytest.raises(psycopg2.OperationalError):
            rp.preparer_requete("Question ?")

    def test_panne_du_reranker_remonte_l_erreur(self, monkeypatch, documents):
        monkeypatch.setattr(rp, "retrieve_documents", lambda *a, **k: documents)

        def _panne(*args, **kwargs):
            raise RuntimeError("Voyage AI indisponible")

        monkeypatch.setattr(rp, "rerank_documents", _panne)
        with pytest.raises(RuntimeError):
            rp.preparer_requete("Question ?")

    def test_echec_du_resume_ne_casse_pas_l_historique(self, monkeypatch):
        """Repli par troncature propre, sans exception."""
        import anthropic  # noqa: F401

        def _panne(*args, **kwargs):
            raise RuntimeError("API indisponible")

        monkeypatch.setattr("anthropic.Anthropic", _panne)
        resume = rp.resumer_reponse("phrase. " * 100, "Question ?")
        assert resume
        assert len(resume) < 500


class TestQuestionsReference:
    def test_toutes_traversent_le_pipeline(self, pipeline_simule, questions_reference):
        """Aucune question métier représentative ne doit lever d'exception."""
        for question in questions_reference:
            resultat = rp.preparer_requete(question)
            assert resultat.prompt
            assert question in resultat.prompt

    def test_en_mode_coach_aussi(self, pipeline_simule, questions_reference):
        for question in questions_reference:
            resultat = rp.preparer_requete(question, mode=config.MODE_COACH)
            assert resultat.mode == config.MODE_COACH
            assert resultat.prompt
