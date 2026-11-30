"""Tests du contrôle de clarté, sans Ollama (le LLM est simulé).

Lancement : python -m pytest tests/ -q
"""
import clarte

C08 = "Je ne me souviens plus très bien. C'était quelque part, il faisait doux."
C01 = "J'étais en Thaïlande après la pluie, j'étais triste."


def test_recit_flou_demande_affinage():
    llm = {e: {"present": False, "mots_du_recit": ""} for e in clarte.ELEMENTS}
    r = clarte.interpreter(llm, C08, seuil=2)
    assert not r["suffisant"]
    assert r["score"] == "0/4"
    assert [q["element"] for q in r["questions"]] == ["lieu", "sensation", "moment", "emotion"]
    assert r["message"]


def test_recit_clair_passe():
    llm = {"lieu": {"present": True, "mots_du_recit": "en Thaïlande"},
           "sensation": {"present": True, "mots_du_recit": "après la pluie"},
           "moment": {"present": False, "mots_du_recit": ""},
           "emotion": {"present": True, "mots_du_recit": "j'étais triste"}}
    r = clarte.interpreter(llm, C01, seuil=2)
    assert r["suffisant"] and r["score"] == "3/4" and r["questions"] == []


def test_element_invente_par_le_llm_est_refuse():
    # Le LLM « devine » une plage et de la joie : ces mots ne sont pas dans le récit
    llm = {"lieu": {"present": True, "mots_du_recit": "à la plage"},
           "sensation": {"present": True, "mots_du_recit": "il faisait doux"},
           "moment": {"present": True, "mots_du_recit": "un matin d'été"},
           "emotion": {"present": True, "mots_du_recit": "heureux"}}
    r = clarte.interpreter(llm, C08, seuil=2)
    assert r["elements_detectes"] == {"sensation": "il faisait doux"}
    assert not r["suffisant"]
    assert {q["element"] for q in r["questions"]} == {"lieu", "moment", "emotion"}


def test_tolerance_accents_et_accords():
    assert clarte.mots_presents_dans_recit("Thailande apres la pluie", C01)
    assert not clarte.mots_presents_dans_recit("forêt tropicale", C01)


def test_reponse_llm_cassee_ne_plante_pas():
    r = clarte.interpreter("pas un dict", C01, seuil=2)
    assert not r["suffisant"] and len(r["questions"]) == 4


def test_ajouter_precisions():
    q = clarte.ajouter_precisions(C08, {"lieu": "à la plage", "emotion": " ", "autre": "x"})
    assert "- lieu : à la plage" in q and "emotion" not in q and "autre" not in q
