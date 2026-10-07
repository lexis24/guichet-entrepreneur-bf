"""Reprise après une connexion Neon fermée pendant l'inactivité.

En production, la première question posée après une pause échouait avec
« SSL connection has been closed unexpectedly » : le pool rendait une
connexion que Neon avait fermée. La requête doit être relancée sur une
connexion neuve, sans erreur visible pour l'utilisateur.
"""

from __future__ import annotations

from types import SimpleNamespace

import psycopg2
import pytest

import config
import rag_pipeline as rp


class _Curseur:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, requete, parametres):
        if self._conn.morte:
            raise psycopg2.OperationalError("SSL connection has been closed unexpectedly")

    def fetchall(self):
        return [("contenu", "source.pdf", "fiscalite_finances_publiques", 0.9)]

    def close(self):
        pass


class _Connexion:
    def __init__(self, morte: bool):
        self.morte = morte

    def cursor(self):
        return _Curseur(self)

    def rollback(self):
        pass


class _PoolSimule:
    """Pool qui rend d'abord `nb_mortes` connexions fermées par le serveur."""

    def __init__(self, nb_mortes: int):
        self.restantes = [_Connexion(morte=True) for _ in range(nb_mortes)]
        self.fermees = 0

    def getconn(self):
        return self.restantes.pop(0) if self.restantes else _Connexion(morte=False)

    def putconn(self, conn, close=False):
        if close:
            self.fermees += 1
        else:
            self.restantes.append(conn)


@pytest.fixture
def embedding_simule(monkeypatch):
    monkeypatch.setattr(rp, "vo", SimpleNamespace(
        embed=lambda *a, **k: SimpleNamespace(embeddings=[[0.1, 0.2]])))


def _avec_pool(monkeypatch, pool):
    monkeypatch.setattr(rp, "_get_pool", lambda: pool)
    return pool


def test_une_connexion_morte_est_remplacee(monkeypatch, embedding_simule):
    pool = _avec_pool(monkeypatch, _PoolSimule(nb_mortes=1))
    docs = rp.retrieve_documents("Taux de TVA ?")
    assert docs[0]["source"] == "source.pdf"
    assert pool.fermees == 1


def test_tout_le_pool_mort_apres_une_longue_pause(monkeypatch, embedding_simule):
    pool = _avec_pool(monkeypatch, _PoolSimule(nb_mortes=config.DB_POOL_MAX))
    assert len(rp.retrieve_documents("Taux de TVA ?", ["Fiscalité et finances publiques"])) == 1
    assert pool.fermees == config.DB_POOL_MAX


def test_panne_reelle_remonte_l_erreur(monkeypatch, embedding_simule):
    class _PoolEnPanne:
        def getconn(self):
            raise psycopg2.OperationalError("connection refused")

    _avec_pool(monkeypatch, _PoolEnPanne())
    with pytest.raises(psycopg2.OperationalError):
        rp.retrieve_documents("Taux de TVA ?")
