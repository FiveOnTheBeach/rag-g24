"""Tests des pistes de parfum, sans Ollama (le LLM est simulé).

Lancement : python -m pytest tests/ -q
"""
import pistes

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


def test_ingredients_recommandes_par_la_base_ajoutes():
    ctx = ("Ingrédients Givaudan proposés : Butyl Quinoline Secondary (réf. 3005003, Leather - Moss); "
           "Ultrazur™ (réf. 21218823, Marine); Inconnu (réf. 0000000)")
    liste = pistes.ajouter_refs_du_contexte([CAT[ANTHER]], ctx)
    assert [i["nom"] for i in liste] == ["Anther", "Butyl Quinoline Secondary", "Ultrazur™"]


def test_sources_du_contexte():
    ctx = "Sources : S036 S037. [ART0042] Un titre"
    assert pistes.sources_du_contexte(ctx) == {"S036", "S037", "ART0042"}


def test_roue_et_profil_deduits_des_pistes():
    p, _ = pistes.verifier_pistes(
        [piste("A", m(ANTHER, "dominante"), m(ULTRAZUR), m(JASMONE)),
         piste("B", m(JAVANOL, "dominante"), m(ISOJASMONE), m(ANTHER))], AUTORISEES, set())
    roue = pistes.roue_depuis_pistes(p)
    assert sum(r["pourcentage"] for r in roue) == 100
    assert {r["famille"] for r in roue} == {d["famille"] for x in p for d in x["detail_matieres"]}
    profil = pistes.profil_depuis_pistes(p)
    refs = [i["reference"] for niv in profil.values() for i in niv]
    assert len(refs) == len(set(refs)) == 5          # Anther n'apparaît qu'une fois
    assert set(profil) == {"tete", "coeur", "fond"}


SOUVENIR = "La fraîcheur après une averse d'été, sur la terrasse en bois de mes grands-parents. Je me sentais apaisée."


def test_concepts_inventes():
    assert pistes.concepts_inventes("L'odeur de la mer et des plantes méditerranéennes", SOUVENIR) == [
        "mer", "mediterranee"]
    assert pistes.concepts_inventes("La fraîcheur de la pluie d'été sur le bois", SOUVENIR) == []
    assert pistes.concepts_inventes("Après l'orage", SOUVENIR) == ["orage"]
    assert pistes.concepts_inventes("Une note complète", "rien") == []   # « ete » dans « complète » : non


def test_texte_invente_remplace():
    p, _ = pistes.verifier_pistes(
        [piste("Apaisement méditerranéen", m(JASMONE, "dominante"), m(ANTHER), m(JAVANOL))], AUTORISEES, set())
    p[0]["citation"] = "L'odeur de la mer et des plantes méditerranéennes."
    lim = pistes.controler_textes(p, SOUVENIR, {"lieu": "terrasse en bois"})
    assert "méditerran" not in p[0]["nom"] and "mer" not in p[0]["citation"]
    assert "terrasse en bois" in p[0]["citation"] and "Jasmone Cis" in p[0]["citation"]
    assert len(lim) == 2


def test_citation_reparee_plutot_que_remplacee():
    ref = SOUVENIR
    assert pistes.reparer_citation(
        "L'éclat du soleil sur l'eau, la brise salée et la fraîcheur des feuilles après la pluie.", ref
    ) == "La fraîcheur des feuilles après la pluie."
    assert pistes.reparer_citation("L'ombre du figuier, une brise légère.", ref) is None


def test_texte_justifie_par_les_matieres_garde():
    # « marine » est permis si la piste contient un ingrédient marin (Ultrazur™)
    p, _ = pistes.verifier_pistes(
        [piste("Fraîcheur marine", m(ULTRAZUR, "dominante"), m(ANTHER), m(JASMONE))], AUTORISEES, set())
    p[0]["citation"] = "Un air marin après l'averse."
    assert pistes.controler_textes(p, SOUVENIR, {}) == []
    assert p[0]["nom"] == "Fraîcheur marine"


def test_signature_controlee():
    p, _ = pistes.verifier_pistes(
        [piste("A", m(JASMONE, "dominante"), m(ANTHER), m(JAVANOL))], AUTORISEES, set())
    ans = {"comprehension": {"lieu": "terrasse en bois"},
           "signature": {"nom": "Pluie d'été", "description": "Un soir d'orage au bord de la mer."}}
    lim = pistes.controler_signature(ans, SOUVENIR, p)
    assert ans["signature"]["nom"] == "Pluie d'été"
    assert "mer" not in ans["signature"]["description"] and len(lim) == 1


def test_pas_de_faux_positifs():
    for texte in ["L'odeur des feuilles au plus près du bois, à côté de vous",
                  "Une source de fraîcheur, une note complète",
                  "Les feuilles et la terre après la pluie"]:
        assert pistes.concepts_inventes(texte, SOUVENIR + " feuilles terre") == [], texte
    assert pistes.concepts_inventes("Des plantes méditerranéennes", "") == ["mediterranee"]
    assert pistes.concepts_inventes("Une brise légère", SOUVENIR) == ["vent"]


def test_reference_ecrite_avec_le_nom():
    # Bug vu le 02/12 : le LLM écrit « Florhydral™ » au lieu de « 8754243 »
    assert pistes.trouver_reference("Florhydral™") == "8754243"
    assert pistes.trouver_reference("lime oxide") == "7852493"
    assert pistes.trouver_reference("8754243") == "8754243"
    assert pistes.trouver_reference("fleur d'oranger") == "fleur d'oranger"


def test_pistes_avec_noms_au_lieu_des_codes():
    brutes = [{"nom": "Azahar doré", "matieres": [
        {"reference": "Florhydral™", "role": "dominante"},
        {"reference": "Lime Oxide", "role": "secondaire"},
        {"reference": "Undecavertol", "role": "touche"}]}]
    autorisees = {"8754243", "7852493", "9449903"}
    p, lim = pistes.verifier_pistes(brutes, autorisees, set())
    assert len(p) == 1 and len(p[0]["detail_matieres"]) == 3
