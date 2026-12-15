"""Cahier de test : lecture des fichiers, écriture par lots, résultat cas par cas."""
import io

import docx
import openpyxl
import pytest

from qa_service.models import profils
from qa_service.services import cahier, rapport_direction as rd
from qa_service.services.ia import generation, mission

TABLE = [["ID", "Scénario", "Résultat attendu", "Résultat après test"],
         ["UAT-F01-0\n01", "Rechercher une facture", "Facture\ntrouvée", "Pass"],
         ["TC-2", "Solde insuffisant", "ERR-PAI-008", "Fail"]]
CAS = [{"numero": "UAT-F01-001", "scenario": "Rechercher une facture", "attendu": "Facture trouvée"},
       {"numero": "TC-2", "scenario": "Solde insuffisant", "attendu": "ERR-PAI-008"}]


def test_excel():
    classeur = openpyxl.Workbook()
    classeur.active.append(["Cahier de recette", None, None, None])  # titre au-dessus du tableau
    for ligne in TABLE:
        classeur.active.append(ligne)
    f = io.BytesIO()
    classeur.save(f)
    assert cahier.lire("Cahier.XLSX", f.getvalue()) == CAS


def test_word_ignore_les_autres_tableaux():
    d = docx.Document()
    for lignes in ([["Préfixe", "Origine"], ["TC", "QA"]], TABLE):
        t = d.add_table(len(lignes), len(lignes[0]))
        for i, ligne in enumerate(lignes):
            for j, texte in enumerate(ligne):
                t.cell(i, j).text = texte
    f = io.BytesIO()
    d.save(f)
    assert cahier.lire("c.docx", f.getvalue()) == CAS


def test_tableau_coupe_par_un_saut_de_page():
    assert cahier._depuis_tableaux([TABLE[:2], TABLE[2:], [["a", "b"]]]) == CAS


def test_csv_de_windows():
    texte = "N°;Étapes;Résultat attendu\r\n1;Ouvrir l'écran;Affiché\r\n"
    assert cahier.lire("c.csv", texte.encode("cp1252")) == [{"numero": "1", "scenario": "Ouvrir l'écran", "attendu": "Affiché"}]


def test_texte_colle():
    cas = cahier.numeroter(cahier.lire("t.txt", "CT-01 | Mauvais mot de passe | Refus\n- Le total est juste\n".encode()))
    assert [c["numero"] for c in cas] == ["CT-01", "EX-01"]
    assert cas[1]["scenario"] == "Le total est juste"


def test_numeros_uniques():
    assert [c["numero"] for c in cahier.numeroter([{**CAS[0], "numero": n} for n in ("A-1", "a 1", "", "")])] == \
        ["A-1", "a 1-2", "EX-01", "EX-02"]


@pytest.mark.parametrize("nom, contenu", [("c.doc", b"x"), ("c.pdf", b"pas un pdf"), ("c.csv", b"a;b\n1;2")])
def test_fichier_illisible_explique(nom, contenu):
    with pytest.raises(cahier.CahierIllisible):
        cahier.lire(nom, contenu)


def test_mission_par_cas():
    texte = mission.construire({"url": "https://x.test"}, None, False, CAS, "Client désactivé : C9")
    assert "test_cas_uat_f01_001.py" in texte and "ERR-PAI-008" in texte and "Client désactivé : C9" in texte
    assert "N'exécute JAMAIS la validation finale" in texte and "HYPOTHÈSES" not in texte


def test_les_lots_s_arretent_si_l_agent_ne_peut_rien_ecrire(tmp_path):
    cas, appels = [{**CAS[0], "numero": f"C{i}"} for i in range(20)], []

    def agent(lot, donnees):
        appels.append(len(lot))
        if len(appels) == 2:
            return 1
        (tmp_path / "test_cas_c0.py").write_text("def test_c0(): pass")
        (tmp_path / "non_testables.json").write_text('{"C1": "paiement final"}', encoding="utf-8")
        return 0

    assert generation._ecrire_cas(cas, "", tmp_path, lambda t: None, agent) == 1
    assert appels == [8, 8]
    suivis = cahier.lire_json(tmp_path)
    assert len(suivis) == 20 and "raison" not in suivis[0] and suivis[1]["raison"] == "paiement final"


def _execution(tmp_path, type_="tests"):
    cahier.ecrire_json(tmp_path, [*CAS, {**CAS[0], "numero": "T3"}, {**CAS[0], "numero": "T4", "raison": "Paiement <final>"}])
    (tmp_path / "resultats.xml").write_text(
        "<testsuites><testsuite>"
        '<testcase classname="tests.packs.profil_1.test_cas_uat_f01_001" name="test_a[chromium]"/>'
        '<testcase classname="tests.packs.profil_1.test_cas_tc_2" name="test_b"><failure message="AssertionError: ATTENDU : ERR-PAI-008. LU : rien"/></testcase>'
        '<testcase classname="tests.packs.profil_1.test_cas_t3" name="test_c"><failure message="TimeoutError: clic">ATTENDU : code du test</failure></testcase>'
        "</testsuite></testsuites>", encoding="utf-8")
    return rd.analyser({"id": 1, "type": type_, "statut": "termine", "debut": None, "fin": None}, None, tmp_path)


def test_rapport_cas_par_cas(tmp_path):
    a = _execution(tmp_path)
    assert [c["etat"] for c in a["cahier"]] == ["ok", "ko", "nv", "nv"]
    assert a["cahier"][1]["detail"] == "ATTENDU : ERR-PAI-008. LU : rien"
    assert a["verdict"]["couleur"] == "rouge" and "1 cas non conforme sur les 4" in a["verdict"]["titre"]
    html = rd.en_html(a)
    assert "UAT-F01-001" in html and "Paiement &lt;final&gt;" in html


def test_un_test_non_accepte_ne_prouve_pas_un_probleme_important(tmp_path):
    assert _execution(tmp_path, "essai")["verdict"]["couleur"] == "orange"


def test_un_cas_reecrit_remplace_l_ancien():
    assert cahier.fusionner(CAS, [{**CAS[0], "attendu": "Nouveau"}])[0]["attendu"] == "Nouveau"
    assert len(cahier.fusionner(CAS, [CAS[0]])) == 2


def test_cahier_enregistre_puis_efface_avec_l_application(tmp_path, monkeypatch):
    monkeypatch.setattr(profils, "BASE", tmp_path / "qa.db")
    monkeypatch.setattr(profils, "DOSSIER_RUNS", tmp_path / "runs")
    profils.initialiser()
    pid = profils.creer({c: "" for c in profils.CHAMPS_PROFIL} | {"nom": "A", "url": "http://a"}, "")
    profils.enregistrer_cahier(pid, "données", CAS)
    assert profils.lire_cahier(pid) == {"donnees": "données", "cas": CAS}
    profils.supprimer(pid)
    assert profils.lire_cahier(pid)["cas"] == []
