"""Enregistrement d'un cas sans IA : test produit, vérification obligatoire, mot de passe jamais écrit."""
import pytest

from qa_service.services import enregistrement as en

CAS = {"numero": "TC-1", "scenario": 'Rechercher "F1"', "attendu": "Trouvée"}
CLIC = {"nom": "click", "code": '    page.get_by_role("button", name="Rechercher").click()'}
VOIR = {"nom": "assertText", "code": '    expect(page.get_by_role("status")).to_contain_text("Trouvée")'}


def test_le_test_produit_est_valide_et_porte_le_message_attendu():
    t = en.en_test(CAS, [CLIC, VOIR])
    compile(t, "t", "exec")
    assert "def test_tc_1(page_connectee)" in t and ".click()" in t
    assert "'ATTENDU : Trouvée').to_contain_text('Trouvée', timeout=15000)" in t


def test_sans_resultat_montre_le_test_est_refuse():
    with pytest.raises(en.EnregistrementVide, match="Aucun résultat montré"):
        en.en_test(CAS, [CLIC])


def test_le_mot_de_passe_n_est_jamais_ecrit():
    saisie = {"nom": "fill", "code": '    page.get_by_label("Mot de passe").fill("Secret-123")'}
    assert "Secret-123" not in en.en_test(CAS, [saisie, VOIR], "Secret-123")


def test_nouvel_onglet_et_boite_de_dialogue():
    popup = {"nom": "click", "code": '    page.once("dialog", lambda dialog: dialog.dismiss())\n'
                                     "    with page.expect_popup() as page1_info:\n"
                                     '        page.get_by_text("Reçu").click()\n    page1 = page1_info.value'}
    t = en.en_test(CAS, [{"nom": "openPage", "code": ""}, popup, VOIR])
    compile(t, "t", "exec")
    assert "dialog" not in t and "    with page.expect_popup() as page1_info:\n        page.get_by_text" in t


def test_resultat_absent_signale_comme_anomalie():
    absent = {"nom": "assertAbsent", "code": "expect(page.locator(\"body\")).to_contain_text('ERR-5', use_inner_text=True)"}
    assert "ATTENDU : ERR-5. LU : ce texte n'est pas affiché" in en.en_test(CAS, [absent])
