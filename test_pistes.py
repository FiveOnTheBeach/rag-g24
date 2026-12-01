"""Tests des pistes de parfum, sans Ollama (le LLM est simulé).

Lancement : python -m pytest tests/ -q
"""
import pistes as pistes

CAT = pistes.CATALOGUE
# Quelques vraies références du catalogue
REF = {i["nom"]: r for r, i in CAT.items()}
ANTHER, ULTRAZUR, JASMONE = REF["Anther"], REF["Ultrazur™"], REF["Jasmone Cis"]
JAVANOL, ISOJASMONE = REF["Javanol™"], REF["Isojasmone B 11"]
AUTORISEES = {ANTHER, ULTRAZUR, JASMONE, JAVANOL, ISOJASMONE}


def m(ref, role="secondaire", sources=()):
    return {"reference": ref, "role": role, "raison": "test", "sources": list(sources)}


def piste(nom, *matieres):
    return {"nom": nom, "citation": "« Une phrase. »", "mot_image": "pluie sur vitre", "matieres": list(matieres)}


def test_catalogue_charge():
    assert len(CAT) == 157
    assert {i["niveau"] for i in CAT.values()} <= {"tete", "coeur", "fond"}


def test_composition_totalise_100_et_suit_les_familles():
    p, lim = pistes.verifier_pistes(
        [piste("Pluie de jade", m(ANTHER, "dominante"), m(ULTRAZUR), m(JASMONE, "touche"))],
        AUTORISEES, set())
    comp = p[0]["composition"]
    assert sum(c["pourcentage"] for c in comp) == 100
    assert all(c["pourcentage"] % 5 == 0 for c in comp)
    familles_matieres = {d["famille"] for d in p[0]["detail_matieres"]}
    assert {c["famille"] for c in comp} == familles_matieres   # roue et matières cohérentes
    assert comp[0]["famille"] == CAT[ANTHER]["famille"]       # la dominante pèse le plus


def test_format_attendu_par_l_appli():
    p, _ = pistes.verifier_pistes(
        [piste("Pluie de jade", m(ANTHER, "dominante"), m(ULTRAZUR), m(JASMONE))], AUTORISEES, set(), "x")
    assert set(p[0]) >= {"id", "lettre", "nom", "citation", "composition", "matieres", "photo"}
    assert p[0]["id"] == "x-A" and p[0]["lettre"] == "A"
    assert p[0]["matieres"] == ["Anther", "Ultrazur™", "Jasmone Cis"]
    assert p[0]["citation"] == "Une phrase."


def test_ingredient_invente_ou_hors_liste_retire():
    hors_liste = next(r for r in CAT if r not in AUTORISEES)
    p, lim = pistes.verifier_pistes(
        [piste("Test", m(ANTHER, "dominante"), m("9999999"), m(hors_liste), m(ULTRAZUR), m(JASMONE))],
        AUTORISEES, set())
    assert p[0]["matieres"] == ["Anther", "Ultrazur™", "Jasmone Cis"]
    assert any("9999999" in l for l in lim) and any("hors de la liste" in l for l in lim)


def test_source_inventee_retiree():
    p, _ = pistes.verifier_pistes(
        [piste("Test", m(ANTHER, "dominante", ["S036", "S999", "ART0001"]), m(ULTRAZUR), m(JASMONE))],
        AUTORISEES, {"S036", "ART0001"})
    assert p[0]["detail_matieres"][0]["sources"] == ["S036", "ART0001"]


def test_piste_trop_courte_ecartee_et_signalee():
    p, lim = pistes.verifier_pistes(
        [piste("A", m(ANTHER, "dominante"), m(ULTRAZUR), m(JASMONE)),
         piste("B", m(JAVANOL, "dominante"), m("0000000"))], AUTORISEES, set())
    assert len(p) == 1
    assert any("piste écartée" in l for l in lim) and any("Seulement 1 piste" in l for l in lim)


def test_une_seule_dominante_et_au_plus_3_pistes():
    trois = [piste(f"P{i}", m(ANTHER, "dominante"), m(ULTRAZUR, "dominante"), m(JASMONE)) for i in range(5)]
    p, lim = pistes.verifier_pistes(trois, AUTORISEES, set())
    assert len(p) == 3 and [x["lettre"] for x in p] == ["A", "B", "C"]
    for x in p:
        assert sum(d["role"] == "dominante" for d in x["detail_matieres"]) == 1


def test_dominantes_rendues_differentes():
    # Le LLM met la même dominante partout : le code la change quand c'est possible
    trois = [piste(f"P{i}", m(ANTHER, "dominante"), m(ULTRAZUR), m(JASMONE)) for i in range(3)]
    p, lim = pistes.verifier_pistes(trois, AUTORISEES, set())
    doms = [x["detail_matieres"][0] for x in p]
    assert all(d["role"] == "dominante" for d in doms)
    assert len({d["famille"] for d in doms}) == 3
    assert [x["composition"][0]["famille"] for x in p] == [d["famille"] for d in doms]
    assert sum("dominante passée" in l for l in lim) == 2


def test_arrondi():
    assert pistes.arrondir_a_100({"a": 1, "b": 1, "c": 1}) in (
        {"a": 35, "b": 35, "c": 30}, {"a": 35, "b": 30, "c": 35}, {"a": 30, "b": 35, "c": 35})
    assert sum(pistes.arrondir_a_100({"a": 50, "b": 1}).values()) == 100
    assert pistes.arrondir_a_100({"a": 50, "b": 1})["b"] == 5   # jamais 0 %


def test_preselection_garde_plusieurs_familles():
    # Vecteurs simulés : 1 dimension par famille
    fams = sorted({i["famille"] for i in CAT.values()})
    vec = {r: [1.0 if f == i["famille"] else 0.0 for f in fams] for r, i in CAT.items()}
    souvenir = [1.0 if f in ("Floral", "Green", "Woody") else 0.0 for f in fams]
    choix = pistes.preselectionner(souvenir, vec, n=20)
    assert {"Floral", "Green", "Woody"} <= {c["famille"] for c in choix}
    # Chaque famille du catalogue a au moins un représentant (Marine compris)
    assert {c["famille"] for c in choix} == set(fams)
    assert len(choix) <= 20 + len(fams)


def test_sources_du_contexte():
    ctx = "Sources : S036 S037. [ART0042] Un titre"
    assert pistes.sources_du_contexte(ctx) == {"S036", "S037", "ART0042"}
