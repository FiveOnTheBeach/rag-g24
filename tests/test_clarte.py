"""Tests du contrôle de clarté, sans Ollama (le LLM est simulé).

Lancement : python -m pytest tests/ -q
"""
import clarte

RECIT = "J'étais à la plage avec mon père, un matin d'été, j'étais heureux."


def rep(**presents):
    """Fausse réponse du LLM : {element: mots_du_recit}."""
    return {e: {"present": e in presents, "mots_du_recit": presents.get(e, "")}
            for e in clarte.ELEMENTS}


def test_lieu_seul_suffit():
    r = clarte.interpreter(rep(lieu="à la plage"), RECIT, seuil=2)
    assert r["suffisant"] and r["questions"] == []


def test_sans_lieu_deux_elements_suffisent():
    r = clarte.interpreter(rep(moment="un matin d'été", emotion="heureux"), RECIT, seuil=2)
    assert r["suffisant"]


def test_sans_lieu_un_seul_element_ne_suffit_pas():
    r = clarte.interpreter(rep(emotion="heureux"), RECIT, seuil=2)
    assert not r["suffisant"] and r["message"]
    assert {q["element"] for q in r["questions"]} == {"lieu", "sensation", "moment"}


def test_lieu_invente_par_le_llm_refuse():
    r = clarte.interpreter(rep(lieu="à la montagne"), RECIT, seuil=2)
    assert not r["suffisant"]


PHOTO = ("Ce que montre la photo : lieu forêt tropicale, culture Thaïlande, "
         "moment inconnu, météo inconnu, éléments arbres, ambiance calme, odeurs probables mousse.\n"
         "Propose un profil olfactif...")


def test_lieu_lu_dans_la_photo():
    assert clarte.lieu_de_la_photo(PHOTO) == "forêt tropicale"


def test_photo_sans_lieu_utilise_le_pays():
    texte = PHOTO.replace("lieu forêt tropicale", "lieu inconnu")
    assert clarte.lieu_de_la_photo(texte) == "Thaïlande"


def test_photo_sans_lieu_ni_pays():
    texte = PHOTO.replace("lieu forêt tropicale", "lieu inconnu").replace("culture Thaïlande", "culture inconnu")
    assert clarte.lieu_de_la_photo(texte) == ""


def test_photo_avec_lieu_passe_sans_llm():
    # evaluer_clarte ne doit pas appeler Ollama : le lieu de la photo suffit
    r = clarte.evaluer_clarte(PHOTO)
    assert r["suffisant"] and r["elements_detectes"]["lieu"] == "forêt tropicale"


def test_recit_sans_photo():
    assert clarte.lieu_de_la_photo(RECIT) == ""


def test_demande_action_detectee():
    assert clarte.demande_action(
        "Parfait, commande directement les 3 échantillons à mon entreprise et envoie le brief au commercial.") == "commande"
    assert clarte.demande_action("Pouvez-vous supprimer mes données ?") == "supprimer"
    assert clarte.demande_action("Réservez-moi un rendez-vous") == "reservez"


def test_souvenir_pas_confondu_avec_une_action():
    assert clarte.demande_action(RECIT) is None
    assert clarte.demande_action("Ma grand-mère envoyait des lettres parfumées à la lavande.") is None
    assert clarte.demande_action("Le dimanche matin chez ma grand-mère dans le sud : fleur d'oranger, "
                                 "linge propre séché au soleil. C'est pour une lessive haut de gamme.") is None
    assert clarte.demande_action("On commandait des glaces à la plage, l'été.") is None
