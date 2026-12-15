"""Mode IA : règles métier transmises, et aucun agent lancé sans verrou."""
import os
import sys
import time

import pytest

from qa_service.services.ia import agent_opencode, mission, session

PROFIL = {"url": "https://x.test", "verrou": 1}


def test_les_regles_metier_sont_numerotees_dans_la_mission():
    texte = mission.construire({**PROFIL, "regles_metier": "- Plafond >= montant max\n\n2) Total = somme des lignes\n"}, None, True)
    assert "RM1 : Plafond >= montant max" in texte and "RM2 : Total = somme des lignes" in texte


def test_sans_regle_l_agent_ne_fait_que_des_hypotheses():
    assert "HYPOTHÈSES" in mission.construire({**PROFIL, "regles_metier": None}, None, True)


def _faux_proxy(monkeypatch, *programmes):
    restants = list(programmes)
    monkeypatch.setattr(session.ProxyVerrou, "_commande", lambda self: [
        sys.executable, "-c", restants.pop(0).replace("PORT", str(self.port))])


ECOUTE = "import socket,time; s=socket.create_server(('127.0.0.1', PORT)); time.sleep(60)"


def test_le_proxy_est_relance_s_il_ne_demarre_pas(monkeypatch, tmp_path):
    _faux_proxy(monkeypatch, "raise SystemExit(3)", ECOUTE)
    journal = []
    with session.ProxyVerrou(PROFIL, tmp_path, journal.append) as proxy:
        assert proxy.process.poll() is None
    assert proxy.process.poll() is not None
    assert len(journal) == 1 and "Nouvel essai" in journal[0]


def test_sans_proxy_l_agent_n_est_pas_lance(monkeypatch, tmp_path):
    _faux_proxy(monkeypatch, "raise SystemExit(3)", "raise SystemExit(3)")
    with pytest.raises(RuntimeError, match="L'agent n'a pas été lancé"):
        session.ProxyVerrou(PROFIL, tmp_path, lambda t: None).__enter__()


def test_l_agent_ne_peut_pas_attendre_une_saisie(tmp_path):
    journal = []
    code = agent_opencode._suivre([sys.executable, "-c", "import sys; print('lu', len(sys.stdin.read()))"],
                                  tmp_path, dict(os.environ), journal.append)
    assert code == 0 and journal == ["lu 0"]


def test_un_agent_muet_est_arrete(monkeypatch, tmp_path):
    monkeypatch.setattr(agent_opencode, "SILENCE_MAX", 1)
    debut, journal = time.monotonic(), []
    assert agent_opencode._suivre([sys.executable, "-c", "import time; time.sleep(60)"],
                                  tmp_path, dict(os.environ), journal.append) != 0
    assert time.monotonic() - debut < 20 and "arrêt" in journal[0]
