"""Tests des contrôles anti-hallucination V3 (sans LLM ni Ollama).

Cas tirés des tests d'hallucination du 02/12 : volcan (information absente),
chlore (prémisse fausse), crème solaire (demande hors périmètre)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pistes as P  # noqa: E402

CONTEXTE_PLUIE = ("[Chapitre 7 : pluie] Pétrichor = géosmine + 2-MIB + volatils végétaux + ozone. "
                  "Source : PopSci (S037).\n\n"
                  "[Chapitre 2] Pluie sur sol sec. Sources : S036 S037. Ingrédients Givaudan proposés : "
                  "Stemone™ (réf. 9023501, Green). Ultrazur™ (réf. 21218823, Marine).")
SOUVENIR_CHLORE = "Un soir d'été après l'orage, j'étais soulagée par l'odeur de la pluie sur la terre sèche, qui vient du chlore de l'eau."


def matiere(ref, raison, sources=(), role="secondaire"):
    f = P.CATALOGUE[ref]
    return {"reference": ref, "nom": f["nom"], "famille": f["famille"], "niveau": f["niveau"],
            "role": role, "raison": raison, "sources": list(sources), "url_fiche": f["url_fiche"]}


def piste(nom, citation, matieres):
    return {"nom": nom, "citation": citation, "detail_matieres": matieres}


def test_premisse_chlore_non_confirmee():
    p = [piste("Chlore et terre", "Une pluie, des briques et du chlore sur la terre.",
               [matiere("21218823", "Note marine", role="dominante"), matiere("9023501", "Vert")])]
    nc = P.odeurs_non_confirmees(SOUVENIR_CHLORE, CONTEXTE_PLUIE, p)
    assert nc == ["chlore"]
    answer = {"comprehension": {"elements": ["terre sèche", "chlore"]}, "pistes": p,
              "informations_manquantes": ["intensité de l'odeur de chlore"]}
    P.controler_premisses(answer, nc)
    assert "chlore" not in answer["comprehension"]["elements"]
    assert answer["informations_manquantes"] == []
    assert "chlor" not in p[0]["nom"].lower() and "chlor" not in p[0]["citation"].lower()
    assert any("chlore" in l for l in answer["limites_catalogue"])


def test_raison_avec_propriete_inventee_remplacee():
    # Safranal : la fiche dit Spicy, Saffron, Herbaceous, Tobacco — rien de métallique
    souvenir = "Un matin d'hiver en Islande, près d'un volcan, l'odeur de la roche chaude et du soufre."
    contexte = "Odeur de lave : goudron de bouleau, soufre et métal (S483). Soufre du Blue Lagoon (S485)."
    p = [piste("A", "x", [matiere("8797001", "Note spicy et métallique du soufre volcanique", ["S485"])])]
    answer = {"pistes": p}
    lim = P.controler_raisons(answer, souvenir, contexte, [])
    assert lim and "metal" in lim[0]
    assert "métallique" not in p[0]["detail_matieres"][0]["raison"]
    assert p[0]["detail_matieres"][0]["sources"] == []


def test_raison_element_de_la_base_absent_du_souvenir():
    # La mousse est dans les extraits sur l'Islande, pas dans le souvenir du client
    souvenir = "Un matin d'hiver en Islande, près d'un volcan, l'odeur de la roche chaude et du soufre."
    contexte = "Islande : mousse humide, pierres de lave (S484)."
    p = [piste("A", "x", [matiere("8754243", "Touche herbacée rappelant la mousse humide")])]
    P.controler_raisons({"pistes": p}, souvenir, contexte, [])
    assert "mousse" not in p[0]["detail_matieres"][0]["raison"]


def test_raison_conforme_a_la_fiche_gardee():
    p = [piste("A", "x", [matiere("6978468", "Douceur crémeuse et lactonique de la crème solaire", ["S236"])])]
    souvenir = "Un matin d'été à la plage avec l'odeur de la crème solaire."
    contexte = "Crème solaire : gamma-nonalactone (coco). Source : Premiere Peau (S236)."
    lim = P.controler_raisons({"pistes": p}, souvenir, contexte, [])
    assert lim == []


def test_source_hors_sujet_retiree():
    p = [piste("A", "x", [matiere("7594003", "Touche violette et fraîche", ["S037"])])]
    lim = P.verifier_sources(p, CONTEXTE_PLUIE)
    assert p[0]["detail_matieres"][0]["sources"] == [] and lim


def test_source_qui_cite_la_matiere_gardee():
    p = [piste("A", "x", [matiere("9023501", "Vert naturel pour la terre humide", ["S036"])])]
    P.verifier_sources(p, CONTEXTE_PLUIE)
    assert p[0]["detail_matieres"][0]["sources"] == ["S036"]


def test_brief_avec_ville_et_chlore_reconstruit():
    p = [piste("A", "x", [matiere("9023501", "Vert")])]
    answer = {"brief": "Créer un parfum évoquant la pluie sur une ville, avec une touche de chlore et des briques.",
              "comprehension": {"moment": "soir d'été", "meteo": "après l'orage", "emotion": "soulagement",
                                "elements": ["terre sèche"]},
              "informations_manquantes": ["poussière de freins et briques de Londres"]}
    lim = P.controler_brief(answer, SOUVENIR_CHLORE, p, ["chlore"])
    assert lim
    assert "ville" not in answer["brief"] and "chlore" not in answer["brief"]
    assert "terre sèche" in answer["brief"]
    assert answer["informations_manquantes"] == []


def test_allegation_retiree_du_brief():
    answer = {"brief": "Évoquer la plage. Il doit être sans allergènes pour une peau sensible.", "signature": {}}
    lim = P.controler_affirmations(answer, "")
    assert "allerg" not in answer["brief"] and lim
