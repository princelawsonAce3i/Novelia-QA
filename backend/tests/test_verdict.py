"""Le verdict affiché dans les listes est celui du rapport."""
from qa_service.models import profils
from qa_service.services import rapport_direction

BASE = {"id": 1, "profil_id": None, "profil_nom": "Demo", "debut": "2026-01-01T10:00:00", "fin": "2026-01-01T10:01:00"}


def test_verdict_seulement_pour_un_test_termine(monkeypatch, tmp_path):
    monkeypatch.setattr(profils, "DOSSIER_RUNS", tmp_path)
    assert rapport_direction.verdict({**BASE, "type": "tests", "statut": "en_cours"}) is None
    assert rapport_direction.verdict({**BASE, "type": "generation_ia", "statut": "termine"}) is None
    assert "interrompu" in rapport_direction.verdict({**BASE, "type": "tests", "statut": "interrompu"})["titre"]
