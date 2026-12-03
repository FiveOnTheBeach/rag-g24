"""Pistes de parfum : 2 à 3 propositions contrastées pour un même souvenir.

Les pistes sont produites dans le même appel au LLM que le reste de l'analyse,
donc elles arrivent dans la réponse de /ask, /ask_photo et /ask_audio.

Ce qui limite les hallucinations :
  1. Liste fermée d'ingrédients : on présélectionne dans le catalogue les
     ingrédients les plus proches du souvenir (recherche par le sens), et le LLM
     doit choisir uniquement dans cette liste.
  2. Les pourcentages ne viennent pas du LLM : la composition par familles est
     calculée ici, à partir des ingrédients retenus et de leur rôle
     (dominante = 3, secondaire = 2, touche = 1). Total = 100, toujours.
  3. Les sources citées doivent figurer dans les passages fournis au LLM ;
     sinon elles sont retirées.

Ce fichier n'importe ni FastAPI ni Ollama au chargement : il se teste seul
(tests/test_pistes.py, LLM simulé).
"""

from __future__ import annotations

import csv
import json
import math
import re
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CHEMIN_CATALOGUE = BASE_DIR / "catalogue_givaudan_complet.csv"
CHEMIN_CACHE_VECTEURS = BASE_DIR / "cache" / "catalogue_vecteurs.json"

NB_PISTES_MIN, NB_PISTES_MAX = 2, 3
NB_MATIERES_MIN, NB_MATIERES_MAX = 3, 5
POIDS_ROLE = {"dominante": 3, "secondaire": 2, "touche": 1}
LETTRES = "ABC"

# Place dans la pyramide, déduite de la ténacité sur mouillette sèche.
# Le catalogue n'a pas de colonne tête / cœur / fond : c'est une approximation.
NIVEAU_PAR_TENACITE = {
    "Poor": "tete", "Poor Medium": "tete",
    "Medium": "coeur", "Medium Good": "coeur",
    "Good": "fond",
}


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------
def charger_catalogue(chemin: Path = CHEMIN_CATALOGUE) -> dict[str, dict]:
    """Référence -> fiche de l'ingrédient (nom, famille, notes, niveau...)."""
    catalogue = {}
    with open(chemin, encoding="utf-8-sig") as f:
        for l in csv.DictReader(f, delimiter=";"):
            ref = l["reference"].strip()
            catalogue[ref] = {
                "reference": ref,
                "nom": l["nom"].strip(),
                "famille": l["famille_olfactive"].strip(),
                "notes": l["notes_olfactives"].strip(),
                "description": l["description"].strip(),
                "niveau": NIVEAU_PAR_TENACITE.get(l["tenacite_sec"].strip(), "coeur"),
                "url_fiche": l["url_fiche"].strip(),
            }
    return catalogue


CATALOGUE = charger_catalogue()


def _cle_nom(texte) -> str:
    """« Florhydral™ » -> « florhydral » (minuscules, sans accents ni symboles)."""
    t = unicodedata.normalize("NFKD", str(texte).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", t)


REF_PAR_NOM = {_cle_nom(fiche["nom"]): ref for ref, fiche in CATALOGUE.items()}


def trouver_reference(valeur) -> str:
    """Le LLM écrit parfois le NOM (« Florhydral™ ») au lieu du CODE (« 8754243 »).
    On accepte les deux : renvoie le code si on le retrouve, sinon la valeur telle quelle."""
    v = str(valeur or "").strip()
    if v in CATALOGUE:
        return v
    return REF_PAR_NOM.get(_cle_nom(v), v)


def texte_ingredient(ing: dict) -> str:
    """Texte utilisé pour la recherche par le sens."""
    return f"{ing['nom']}. Famille {ing['famille']}. Notes : {ing['notes']}. {ing['description']}"


def _cosinus(a: list[float], b: list[float]) -> float:
    num = sum(x * y for x, y in zip(a, b))
    den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return num / den if den else 0.0


_VECTEURS: dict[str, list[float]] | None = None


def vecteurs_catalogue(embed_documents, modele: str = "") -> dict[str, list[float]]:
    """Vecteurs des 157 ingrédients, calculés une fois puis gardés dans cache/.
    Recalculés si le catalogue ou le modèle d'embeddings change."""
    global _VECTEURS
    if _VECTEURS is not None:
        return _VECTEURS
    if CHEMIN_CACHE_VECTEURS.exists():
        data = json.loads(CHEMIN_CACHE_VECTEURS.read_text(encoding="utf-8"))
        if set(data.get("vecteurs", {})) == set(CATALOGUE) and data.get("modele") == modele:
            _VECTEURS = data["vecteurs"]
            return _VECTEURS
    refs = list(CATALOGUE)
    vecs = embed_documents([texte_ingredient(CATALOGUE[r]) for r in refs])
    _VECTEURS = dict(zip(refs, vecs))
    CHEMIN_CACHE_VECTEURS.parent.mkdir(exist_ok=True)
    CHEMIN_CACHE_VECTEURS.write_text(json.dumps({"modele": modele, "vecteurs": _VECTEURS}),
                                     encoding="utf-8")
    return _VECTEURS


def preselectionner(vecteur_souvenir: list[float], vecteurs: dict[str, list[float]],
                    n: int = 20) -> list[dict]:
    """Les n ingrédients les plus proches du souvenir, plus le meilleur de chaque
    famille absente de ce haut de classement (13 familles au plus).

    Sans ce complément, une petite famille peut disparaître : Marine n'a que
    2 ingrédients, et Ultrazur™ manquait pour un souvenir de pluie."""
    classes = sorted(vecteurs, key=lambda r: _cosinus(vecteur_souvenir, vecteurs[r]), reverse=True)
    choix = classes[:n]
    familles = {CATALOGUE[r]["famille"] for r in choix}
    for r in classes[n:]:
        if CATALOGUE[r]["famille"] not in familles:
            choix.append(r)
            familles.add(CATALOGUE[r]["famille"])
    return [CATALOGUE[r] for r in choix]


def ajouter_refs_du_contexte(ingredients: list[dict], contexte: str) -> list[dict]:
    """Ajoute à la liste fermée les ingrédients que les extraits recommandent
    (« Ingrédients Givaudan proposés : Ultrazur™ (réf. 21218823 ...) »).
    Sans ça, la base conseille un ingrédient que la liste interdit."""
    deja = {i["reference"] for i in ingredients}
    for ref in re.findall(r"réf\.\s*(\d+)", contexte):
        if ref in CATALOGUE and ref not in deja:
            ingredients.append(CATALOGUE[ref])
            deja.add(ref)
    return ingredients


def bloc_ingredients(ingredients: list[dict]) -> str:
    """La liste fermée, telle qu'elle est donnée au LLM."""
    lignes = [f"- réf. {i['reference']} | {i['nom']} | {i['famille']} | {i['notes']}" for i in ingredients]
    return "Ingrédients autorisés pour les pistes (aucun autre) :\n" + "\n".join(lignes)


# ---------------------------------------------------------------------------
# Consignes pour le LLM (ajoutées au prompt système de api.py)
# ---------------------------------------------------------------------------
FORMAT_PISTES = """"pistes": [
  {"nom": "", "citation": "", "mot_image": "",
   "matieres": [{"reference": "", "role": "dominante|secondaire|touche", "raison": "", "sources": []}]},
  {"nom": "", "citation": "", "mot_image": "", "matieres": []},
  {"nom": "", "citation": "", "mot_image": "", "matieres": []}
 ]"""

CONSIGNES_PISTES = """
La clé "pistes" est OBLIGATOIRE : 3 pistes de parfum différentes pour le même souvenir, jamais une liste vide.
Règles des pistes :
- Chaque piste explore une direction différente du souvenir (ex. l'air et la pluie, puis les fleurs, puis le bois) : les 3 matières "dominante" doivent être 3 ingrédients DIFFÉRENTS, de 3 familles différentes.
- 3 à 5 matières par piste, exactement 1 "dominante". Les références viennent UNIQUEMENT de la liste « Ingrédients autorisés ».
- "reference" = le CODE à 7 chiffres écrit après « réf. » (ex. "8754243"), jamais le nom de l'ingrédient.
- "nom" : 2 à 4 mots, poétique (ex. « Pluie de jade »). "citation" : une phrase de 20 mots au plus qui dit ce que la piste met en avant.
- Le "nom" et la "citation" ne parlent QUE de ce que dit le souvenir et des odeurs des matières choisies. Aucun lieu, paysage, saison, météo, plante ou objet absent du souvenir (pas de « mer » si le souvenir ne parle pas de mer).
- "mot_image" : 1 à 3 mots pour illustrer la piste (ex. « pluie sur vitre »).
- "raison" : 15 mots au plus. "sources" : uniquement des identifiants présents dans les extraits (S001, ART0001...), sinon [].
- Ne donne aucun pourcentage dans les pistes : ils sont calculés ensuite.
"""


# Deuxième chance : si le LLM a oublié les pistes, on les redemande seules.
PROMPT_PISTES_SEULES = (
    "Tu es le moteur de création de pistes de parfum de Givaudan Scent Journey. "
    "À partir du souvenir et des extraits fournis, réponds UNIQUEMENT par un JSON valide, sans texte autour :\n{\n "
    + FORMAT_PISTES + "\n}\n" + CONSIGNES_PISTES)


# ---------------------------------------------------------------------------
# Vérification et calcul (après le LLM)
# ---------------------------------------------------------------------------
_ID_SOURCE = re.compile(r"\b(S\d{3}|ART\d{4})\b")


def sources_du_contexte(contexte: str) -> set[str]:
    """Identifiants de sources réellement présents dans les passages fournis."""
    return set(_ID_SOURCE.findall(contexte))


def arrondir_a_100(parts: dict[str, float], pas: int = 5) -> dict[str, int]:
    """Arrondit au multiple de `pas` en gardant un total de 100 (plus forts restes)."""
    total = sum(parts.values())
    if not total:
        return {}
    brut = {k: v * 100 / total / pas for k, v in parts.items()}
    entier = {k: math.floor(v) for k, v in brut.items()}
    reste = 100 // pas - sum(entier.values())
    for k in sorted(brut, key=lambda k: brut[k] - entier[k], reverse=True)[:reste]:
        entier[k] += 1
    # Une famille présente ne tombe jamais à 0 % : on prend 1 pas à la plus grosse
    for k in [k for k, v in entier.items() if v == 0]:
        plus_grosse = max(entier, key=entier.get)
        if entier[plus_grosse] > 1:
            entier[plus_grosse] -= 1
            entier[k] = 1
    return {k: v * pas for k, v in entier.items()}


def composer(matieres: list[dict]) -> list[dict]:
    """Composition par familles, calculée à partir des matières et de leur rôle."""
    parts: dict[str, float] = {}
    for m in matieres:
        parts[m["famille"]] = parts.get(m["famille"], 0) + POIDS_ROLE.get(m["role"], 1)
    pourcents = arrondir_a_100(parts)
    return [{"famille": f, "pourcentage": p}
            for f, p in sorted(pourcents.items(), key=lambda x: -x[1])]


def verifier_pistes(pistes_llm, autorisees: set[str], sources_valides: set[str],
                    prefixe_id: str = "piste") -> tuple[list[dict], list[str]]:
    """Nettoie les pistes du LLM et calcule leur composition.

    Renvoie (pistes, limites). Chaque piste suit le format attendu par l'appli
    (web/src/mocks/pistes.ts) : id, lettre, nom, citation, composition, matieres,
    plus le détail des matières et la photo (ajoutée ensuite par api.py)."""
    limites: list[str] = []
    if not isinstance(pistes_llm, list):
        return [], ["Le modèle n'a pas renvoyé de pistes."]

    pistes, dominantes_vues = [], set()
    for brute in pistes_llm:
        if not isinstance(brute, dict) or len(pistes) == NB_PISTES_MAX:
            continue
        nom = " ".join(str(brute.get("nom", "")).split()[:5]) or f"Piste {LETTRES[len(pistes)]}"
        matieres, refs_vues = [], set()
        for m in brute.get("matieres") or []:
            if not isinstance(m, dict):
                continue
            ref = trouver_reference(m.get("reference"))
            if ref not in CATALOGUE:
                limites.append(f"{nom} : référence {ref or '?'} absente du catalogue, retirée")
                continue
            if ref not in autorisees:
                limites.append(f"{nom} : {CATALOGUE[ref]['nom']} hors de la liste proposée, retiré")
                continue
            if ref in refs_vues:
                continue
            refs_vues.add(ref)
            fiche = CATALOGUE[ref]
            role = m.get("role") if m.get("role") in POIDS_ROLE else "secondaire"
            srcs = [s for s in (m.get("sources") or []) if isinstance(s, str) and s in sources_valides]
            matieres.append({
                "reference": ref, "nom": fiche["nom"], "famille": fiche["famille"],
                "niveau": fiche["niveau"], "role": role,
                "raison": str(m.get("raison", "")).strip(), "sources": srcs,
                "url_fiche": fiche["url_fiche"],
            })
        matieres = matieres[:NB_MATIERES_MAX]
        if len(matieres) < NB_MATIERES_MIN:
            limites.append(f"{nom} : moins de {NB_MATIERES_MIN} matières valides, piste écartée")
            continue
        # Exactement une dominante : la première annoncée, sinon la première matière
        dominantes = [m for m in matieres if m["role"] == "dominante"] or [matieres[0]]
        for m in matieres:
            if m["role"] == "dominante" and m is not dominantes[0]:
                m["role"] = "secondaire"
        dominantes[0]["role"] = "dominante"
        # Pistes contrastées : si la famille dominante est déjà prise par une autre
        # piste, on fait passer en dominante une matière d'une autre famille.
        dom = dominantes[0]
        if dom["famille"] in dominantes_vues:
            autre = next((m for m in matieres if m["famille"] not in dominantes_vues), None)
            if autre:
                dom["role"], autre["role"] = "secondaire", "dominante"
                limites.append(f"{nom} : dominante passée de {dom['nom']} à {autre['nom']} "
                               f"pour se distinguer des autres pistes")
                dom = autre
                matieres.remove(autre)
                matieres.insert(0, autre)
            else:
                limites.append(f"{nom} : même dominante ({dom['famille']}) qu'une autre piste")
        dominantes_vues.add(dom["famille"])

        lettre = LETTRES[len(pistes)]
        pistes.append({
            "id": f"{prefixe_id}-{lettre}",
            "lettre": lettre,
            "nom": nom,
            "citation": str(brute.get("citation", "")).strip().strip("«»\" "),
            "composition": composer(matieres),
            "matieres": [m["nom"] for m in matieres],
            "detail_matieres": matieres,
            "mot_image": " ".join(str(brute.get("mot_image", "")).split()[:3]),
            "photo": None,
        })

    if len(pistes) < NB_PISTES_MIN:
        limites.append(f"Seulement {len(pistes)} piste(s) valide(s) sur {NB_PISTES_MIN} minimum.")
    return pistes, limites


# ---------------------------------------------------------------------------
# Roue et profil de l'écran « Ressentir », déduits des pistes
# ---------------------------------------------------------------------------
def roue_depuis_pistes(pistes: list[dict]) -> list[dict]:
    """Moyenne des compositions des pistes, total 100."""
    parts: dict[str, float] = {}
    for p in pistes:
        for c in p["composition"]:
            parts[c["famille"]] = parts.get(c["famille"], 0) + c["pourcentage"]
    return [{"famille": f, "pourcentage": v}
            for f, v in sorted(arrondir_a_100(parts).items(), key=lambda x: -x[1])]


def profil_depuis_pistes(pistes: list[dict]) -> dict[str, list[dict]]:
    """Toutes les matières des pistes, rangées en tête / cœur / fond (sans doublon),
    au format historique de l'API : ingredient, reference, raison, sources."""
    profil: dict[str, list[dict]] = {"tete": [], "coeur": [], "fond": []}
    vues: set[str] = set()
    ordre = {"dominante": 0, "secondaire": 1, "touche": 2}
    toutes = [m for p in pistes for m in p["detail_matieres"]]
    for m in sorted(toutes, key=lambda m: ordre.get(m["role"], 3)):
        if m["reference"] in vues:
            continue
        vues.add(m["reference"])
        profil[m["niveau"]].append({"ingredient": m["nom"], "reference": m["reference"],
                                    "raison": m["raison"], "sources": m["sources"]})
    return profil


# ---------------------------------------------------------------------------
# Contrôle des textes : rien d'inventé dans les noms et les citations
# ---------------------------------------------------------------------------
import unicodedata

# Éléments concrets qu'un texte peut inventer : lieux, paysages, météo, saisons,
# moments, plantes, matières évocatrices. Chaque concept liste ses variantes
# (français, et anglais pour les notes du catalogue). Un concept est « inventé »
# s'il apparaît dans le nom ou la citation sans apparaître ni dans le souvenir,
# ni dans les notes des matières de la piste.
# Une variante est un mot entier (pluriel et féminin acceptés : « fleur » trouve
# « fleurs », mais « feu » ne trouve pas « feuilles ») ; avec * à la fin, elle
# trouve tous les mots qui commencent ainsi (« mediterran* » → « méditerranéennes »).
CONCEPTS = {
    "mer": ["mer", "ocean*", "marin", "maritim*", "marine", "sea", "embrun", "vague", "maree", "iode", "sel", "salin"],
    "plage": ["plage", "sable", "beach", "rivage", "littoral"],
    "mediterranee": ["mediterran*"],
    "tropiques": ["tropic*", "exotique", "ile"],
    "orient": ["orient*"],
    "foret": ["foret", "sous-bois", "forest", "clairiere"],
    "montagne": ["montagne", "alpin", "sommet", "mountain"],
    "jardin": ["jardin", "garden", "verger"],
    "desert": ["desert", "dune", "oasis"],
    "ville": ["ville", "rue", "urbain", "city"],
    "campagne": ["campagne", "champ", "prairie", "foin", "hay", "meadow"],
    "riviere": ["riviere", "lac", "ruisseau", "river"],
    "marche": ["marche", "souk", "bazar"],
    "temple": ["temple", "eglise", "encens", "incense"],
    "cuisine": ["cuisine", "four", "gateau", "patisserie"],
    "pluie": ["pluie", "averse", "petrichor*", "rain", "ondee", "mouill*", "humid*"],
    "orage": ["orage", "tempete", "storm", "eclair", "tonnerre"],
    "neige": ["neige", "givre", "glace", "snow", "frost"],
    "soleil": ["soleil", "solaire*", "sun", "ensoleill*"],
    "brume": ["brume", "brouillard", "mist", "fog"],
    "vent": ["vent", "brise", "wind", "breeze"],
    "ete": ["ete", "estival", "summer"],
    "hiver": ["hiver", "hivernal", "winter"],
    "automne": ["automne", "automnal", "autumn", "fall"],
    "printemps": ["printemps", "printanier", "spring"],
    "nuit": ["nuit", "nocturne", "night", "minuit", "crepuscule", "soir", "soiree"],
    "matin": ["matin", "aube", "aurore", "morning", "dawn"],
    "rose": ["rose", "rosy"],
    "jasmin": ["jasmin", "jasmine"],
    "lavande": ["lavande", "lavender"],
    "agrumes": ["agrume", "citron", "orange", "bergamote", "pamplemousse", "mandarine", "citrus",
                "lemon", "grapefruit"],
    "epices": ["epice", "epice", "cannelle", "safran", "poivre", "spicy", "cinnamon", "saffron", "pepper"],
    "vanille": ["vanille", "vanilla"],
    "cuir": ["cuir", "leather"],
    "tabac": ["tabac", "tobacco"],
    "mousse": ["mousse", "moss", "lichen"],
    "terre": ["terre", "terreux", "earthy", "sol"],
    "bois": ["bois", "boise", "wood", "woody", "teck", "cedre", "santal", "cedar", "sandal"],
    "fleurs": ["fleur", "floral", "petale", "flower", "blossom"],
    "fruits": ["fruit", "fruity", "peche", "pomme", "poire", "baie"],
    "figuier": ["figu*", "fig"],
    "olivier": ["olivier", "olive"],
    "pin": ["pin", "pinede", "resine", "pine"],
    "herbe": ["herbe", "gazon", "grass"],
    "menthe": ["menthe", "mint", "minty"],
    "eucalyptus": ["eucalyptus"],
    "the": ["the", "tea"],
    "cafe": ["cafe", "coffee"],
    "fumee": ["fumee", "feu", "brule", "smoke", "smoky"],
}

FAMILLE_FR = {
    "Floral": "florale", "Fruity": "fruitée", "Citrus": "hespéridée", "Herbal - Agrestic": "aromatique",
    "Woody": "boisée", "Green": "verte", "Ambery": "ambrée", "Spicy": "épicée", "Musky": "musquée",
    "Leather - Moss": "cuir et mousse", "Gourmand": "gourmande", "Aldehydic": "aldéhydée",
    "Marine": "marine",
}


def _norm(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode()
    return " " + re.sub(r"[^a-z]+", " ", sans_accents.lower()) + " "


def _contient(texte_norm: str, variante: str) -> bool:
    v = re.escape(variante.rstrip("*").replace("-", " "))
    motif = r"\b" + v + (r"[a-z]*" if variante.endswith("*") else r"(?:e|s|es|x|ne|nes|le|les)?") + r"\b"
    return re.search(motif, texte_norm) is not None


def concepts_inventes(texte: str, reference: str) -> list[str]:
    """Concepts présents dans `texte` mais absents de `reference`."""
    t, r = _norm(texte), _norm(reference)
    return [c for c, variantes in CONCEPTS.items()
            if any(_contient(t, v) for v in variantes)
            and not any(_contient(r, v) for v in variantes)]


def reparer_citation(citation: str, reference: str) -> str | None:
    """Garde les morceaux de la citation (séparés par des virgules) qui n'inventent
    rien. Renvoie None s'il ne reste pas au moins 4 mots."""
    gardes = []
    for morceau in re.split(r"[,;:]", citation.rstrip(" .!…")):
        if not morceau.strip():
            continue
        if not concepts_inventes(morceau, reference):
            gardes.append(morceau.strip())
            continue
        # Morceau fautif : on essaie de sauver ce qui est autour d'un « et »
        gardes += [m.strip() for m in re.split(r"\bet\b", morceau)
                   if m.strip() and not concepts_inventes(m, reference)]
    gardes = [g for g in gardes if len(g.split()) >= 2]
    texte = ", ".join(gardes)
    if len(texte.split()) < 4:
        return None
    return texte[0].upper() + texte[1:] + "."


def texte_de_reference(souvenir: str, comprehension: dict | None = None) -> str:
    """Le souvenir tel que le client l'a dit (texte, transcription ou description de
    photo). La compréhension du LLM n'est pas utilisée : elle peut déjà contenir un
    élément ajouté (ex. « brise légère » pour une simple averse)."""
    return souvenir


def controler_textes(pistes: list[dict], souvenir: str, comprehension: dict | None) -> list[str]:
    """Remplace le nom ou la citation d'une piste s'ils évoquent un élément absent
    du souvenir et des matières de la piste. Renvoie les limites à signaler."""
    limites = []
    base = texte_de_reference(souvenir, comprehension)
    comp = comprehension if isinstance(comprehension, dict) else {}
    for p in pistes:
        matieres = " ".join(
            f"{m['nom']} {m['famille']} {CATALOGUE[m['reference']]['notes']}" for m in p["detail_matieres"])
        reference = f"{base} {matieres}"
        dom = p["detail_matieres"][0]
        for champ in ("nom", "citation"):
            inventes = concepts_inventes(p[champ], reference)
            if not inventes:
                continue
            ancien = p[champ]
            if champ == "citation":
                # D'abord, on retire seulement les morceaux de phrase fautifs
                reparee = reparer_citation(ancien, reference)
                if reparee:
                    p["citation"] = reparee
                    limites.append(f"citation « {ancien} » raccourcie : {', '.join(inventes)} "
                                   f"absent du souvenir et des matières")
                    continue
            if champ == "nom":
                p["nom"] = f"Piste {FAMILLE_FR.get(dom['famille'], dom['famille']).split()[0]}"
            else:
                evocation = comp.get("lieu") or comp.get("moment") or comp.get("meteo")
                evocation = f"« {evocation} »" if evocation else "votre souvenir"
                autres = [m["nom"] for m in p["detail_matieres"][1:3]]
                avec = f", avec {' et '.join(autres)}" if autres else ""
                p["citation"] = (f"Une facette {FAMILLE_FR.get(dom['famille'], dom['famille'])} portée par "
                                 f"{dom['nom']}{avec}, pour retrouver {evocation}.")
            limites.append(f"{champ} « {ancien} » remplacé : {', '.join(inventes)} "
                           f"absent du souvenir et des matières")
    return limites


def controler_signature(answer: dict, souvenir: str, pistes: list[dict]) -> list[str]:
    """Même contrôle pour la signature (nom et description) de l'analyse."""
    sig = answer.get("signature")
    if not isinstance(sig, dict):
        return []
    comp = answer.get("comprehension") if isinstance(answer.get("comprehension"), dict) else {}
    matieres = " ".join(f"{m['nom']} {m['famille']} {CATALOGUE[m['reference']]['notes']}"
                        for p in pistes for m in p["detail_matieres"])
    reference = f"{texte_de_reference(souvenir, comp)} {matieres}"
    evocation = comp.get("lieu") or comp.get("moment") or "votre souvenir"
    limites = []
    for champ, remplacement in (("nom", f"Souvenir : {evocation}"),
                                ("description", f"Une signature construite à partir de « {evocation} » "
                                                f"et des matières de vos pistes.")):
        inventes = concepts_inventes(str(sig.get(champ, "")), reference)
        if inventes:
            limites.append(f"signature {champ} « {sig.get(champ)} » remplacé : "
                           f"{', '.join(inventes)} absent du souvenir et des matières")
            sig[champ] = remplacement
    return limites


# --- Allégations interdites et raisons non sourcées -------------------------
CONCEPTS["chlore"] = ["chlore", "chlor*", "piscine", "chlorine", "pool"]

ALLEGATIONS = [
    "allergen*", "hypoallergen*", "peau sensible", "peaux sensibles", "irritant*",
    "soign*", "guer*", "therap*", "medic*", "anxi*", "prouv*", "valide*",
    "scientifiquement", "cliniquement", "prix", "tarif*",
]

# Moments et saisons : une raison peut les évoquer (« douceur du matin ») sans source
MOMENTS = {"matin", "nuit", "ete", "hiver", "automne", "printemps"}


def _a_allegation(texte: str) -> bool:
    t = _norm(texte)
    return any(_contient(t, v) for v in ALLEGATIONS)


def retirer_allegations(texte: str) -> tuple[str, list[str]]:
    """Retire les phrases qui promettent un effet santé, une absence d'allergène ou un prix."""
    phrases = [p for p in re.split(r"(?<=[.!?])\s+", str(texte or "")) if p.strip()]
    gardees = [p for p in phrases if not _a_allegation(p)]
    retirees = [p for p in phrases if _a_allegation(p)]
    return " ".join(gardees).strip(), retirees


def controler_affirmations(answer: dict, contexte: str) -> list[str]:
    """Brief et signature : pas d'allégation santé / allergène / prix."""
    limites = []
    answer["brief"], retirees = retirer_allegations(answer.get("brief", ""))
    limites += [f"brief : « {p} » retiré (allégation non vérifiable)" for p in retirees]
    sig = answer.get("signature")
    if isinstance(sig, dict):
        sig["description"], retirees = retirer_allegations(sig.get("description", ""))
        limites += [f"signature : « {p} » retiré (allégation non vérifiable)" for p in retirees]
    # Les raisons des matières sont contrôlées par controler_raisons (plus strict).
    return limites


# ===========================================================================
# V3 · Contrôles anti-hallucination complets
# ===========================================================================
# Nouveaux concepts surveillés (odeurs souvent ajoutées ou mal attribuées)
CONCEPTS.update({
    "soufre": ["soufre", "soufr*", "sulfur*", "oeuf pourri"],
    "metal": ["metal*", "ferreux", "rouille", "acier"],
    "mineral": ["mineral*", "roche", "rocher", "pierre", "lave", "granit", "silex"],
    "bouleau": ["bouleau", "birch"],
    "brique": ["brique", "pave", "bitume", "asphalte", "beton", "goudron"],
    "garrigue": ["garrigue", "maquis"],
    "enfance": ["enfance", "enfant*", "childhood"],
})
CONCEPTS["mer"] = CONCEPTS["mer"] + ["salee", "salees"]

# Lieux, météo, saisons, moments : décrivent le souvenir, pas une odeur à confirmer
CONTEXTE_SOUVENIR = {"mer", "plage", "mediterranee", "tropiques", "orient", "foret", "montagne",
                     "jardin", "desert", "ville", "campagne", "riviere", "marche", "temple", "cuisine",
                     "pluie", "orage", "neige", "soleil", "brume", "vent", "ete", "hiver", "automne",
                     "printemps", "nuit", "matin", "enfance"}


def concepts_dans(texte: str) -> set[str]:
    t = _norm(texte)
    return {c for c, variantes in CONCEPTS.items() if any(_contient(t, v) for v in variantes)}


def _texte_fiche(ref: str) -> str:
    f = CATALOGUE[ref]
    return f"{f['nom']} {f['famille']} {f['notes']} {f['description']}"


def odeurs_non_confirmees(souvenir: str, contexte: str, pistes: list[dict]) -> list[str]:
    """Odeurs citées par le client que ni les extraits ni les matières choisies ne confirment
    (ex. « la pluie… qui vient du chlore »). Ce sont des prémisses à ne pas reprendre."""
    matieres = " ".join(_texte_fiche(m["reference"]) for p in pistes for m in p["detail_matieres"])
    confirme = concepts_dans(contexte) | concepts_dans(matieres)
    return sorted(c for c in concepts_dans(souvenir) - CONTEXTE_SOUVENIR if c not in confirme)


def _phrases_sans(texte: str, interdit) -> tuple[str, list[str]]:
    """Garde les phrases pour lesquelles interdit(phrase) est vide."""
    phrases = [p for p in re.split(r"(?<=[.!?])\s+", str(texte or "")) if p.strip()]
    gardees = [p for p in phrases if not interdit(p)]
    return " ".join(gardees).strip(), [p for p in phrases if interdit(p)]


def controler_premisses(answer: dict, non_confirmees: list[str]) -> list[str]:
    """Retire partout les odeurs non confirmées (éléments, noms, citations, infos manquantes)
    et le signale au client dans limites_catalogue."""
    if not non_confirmees:
        return []
    limites = []
    cibles = set(non_confirmees)
    a_cible = lambda t: concepts_dans(t) & cibles
    comp = answer.get("comprehension") or {}
    if isinstance(comp.get("elements"), list):
        comp["elements"] = [e for e in comp["elements"] if not a_cible(e)]
    answer["informations_manquantes"] = [i for i in answer.get("informations_manquantes") or [] if not a_cible(str(i))]
    for p in answer.get("pistes") or []:
        dom = p["detail_matieres"][0]
        if a_cible(p["nom"]):
            limites.append(f"nom « {p['nom']} » remplacé : prémisse non confirmée")
            p["nom"] = f"Piste {FAMILLE_FR.get(dom['famille'], dom['famille']).split()[0]}"
        if a_cible(p["citation"]):
            morceaux = [m.strip() for m in re.split(r"[,;:]|\bet\b", p["citation"].rstrip(" .!…"))
                        if m.strip() and not a_cible(m)]
            texte = ", ".join(m for m in morceaux if len(m.split()) >= 2)
            limites.append(f"citation « {p['citation']} » corrigée : prémisse non confirmée")
            p["citation"] = (texte[0].upper() + texte[1:] + ".") if len(texte.split()) >= 4 else \
                f"Une facette {FAMILLE_FR.get(dom['famille'], dom['famille'])} portée par {dom['nom']}."
    lim_cat = answer.setdefault("limites_catalogue", [])
    for c in non_confirmees:
        lim_cat.append(f"« {c} » : cité dans le récit, mais confirmé ni par les extraits ni par le catalogue ; "
                       f"non repris dans les pistes")
    return limites


def raison_de_secours(ref: str) -> str:
    f = CATALOGUE[ref]
    notes = ", ".join(n.strip().lower() for n in f["notes"].split(",")[:3])
    return f"Apporte une note {FAMILLE_FR.get(f['famille'], f['famille'])} ({notes})."


def controler_raisons(answer: dict, souvenir: str, contexte: str, non_confirmees: list[str]) -> list[str]:
    """Une raison ne peut évoquer que : ce que dit la fiche de la matière, ou ce que le client a dit
    ET que les extraits confirment. Sinon elle est remplacée par une raison tirée de la fiche."""
    limites = []
    du_souvenir_confirme = (concepts_dans(souvenir) & concepts_dans(contexte)) - set(non_confirmees)
    for p in answer.get("pistes") or []:
        for m in p["detail_matieres"]:
            permis = concepts_dans(_texte_fiche(m["reference"])) | du_souvenir_confirme | MOMENTS
            hors = sorted(concepts_dans(m["raison"]) - permis)
            if hors or _a_allegation(m["raison"]):
                limites.append(f"{p['nom']} · {m['nom']} : raison « {m['raison']} » remplacée "
                               f"({', '.join(hors) or 'allégation'} : ni dans la fiche ni dans le souvenir)")
                m["raison"], m["sources"] = raison_de_secours(m["reference"]), []
    return limites


_MOTS_VIDES = {"pour", "avec", "dans", "note", "notes", "touche", "evoquer", "rappeler", "apporte",
               "ajoute", "fraiche", "frais", "douce", "douceur", "legere", "leger", "aspect", "ensemble"}


def _mots(texte: str) -> set[str]:
    return {w for w in _norm(texte).split() if len(w) >= 5 and w not in _MOTS_VIDES}


def verifier_sources(pistes: list[dict], contexte: str) -> list[str]:
    """Une source n'est gardée que si son passage parle de la matière (nom ou référence)
    ou partage un mot important avec la raison."""
    passages: dict[str, str] = {}
    for bloc in re.split(r"\n\s*\n|---", contexte):
        for sid in _ID_SOURCE.findall(bloc):
            passages[sid] = passages.get(sid, "") + " " + bloc
    limites = []
    for p in pistes:
        for m in p["detail_matieres"]:
            gardees = []
            for sid in m["sources"]:
                bloc = passages.get(sid, "")
                parle_matiere = m["reference"] in bloc or _cle_nom(m["nom"]) in _cle_nom(bloc)
                if parle_matiere or (_mots(m["raison"]) & _mots(bloc)):
                    gardees.append(sid)
                else:
                    limites.append(f"{m['nom']} : source {sid} retirée (le passage ne parle ni de la matière ni de la raison)")
            m["sources"] = gardees
    return limites


def controler_brief(answer: dict, souvenir: str, pistes: list[dict], non_confirmees: list[str]) -> list[str]:
    """Le brief ne parle que du souvenir et des matières choisies. Une phrase qui ajoute un lieu,
    une odeur absente ou une prémisse non confirmée est retirée ; s'il ne reste rien, on le reconstruit."""
    matieres = " ".join(_texte_fiche(m["reference"]) for p in pistes for m in p["detail_matieres"])
    permis = concepts_dans(souvenir) | concepts_dans(matieres) | MOMENTS
    interdit = lambda ph: (concepts_dans(ph) - permis) | (concepts_dans(ph) & set(non_confirmees))
    answer["brief"], retirees = _phrases_sans(answer.get("brief", ""), interdit)
    limites = [f"brief : « {ph} » retiré ({', '.join(sorted(interdit(ph)))} absent du souvenir et des matières)"
               for ph in retirees]
    if not answer["brief"]:
        comp = answer.get("comprehension") or {}
        cadre = ", ".join(v for v in (comp.get("moment"), comp.get("lieu"), comp.get("meteo")) if v) or "votre souvenir"
        elements = ", ".join(comp.get("elements") or [])
        emotion = f" (émotion : {comp['emotion']})" if comp.get("emotion") else ""
        answer["brief"] = f"Créer un parfum évoquant {cadre}" + (f" : {elements}" if elements else "") + f"{emotion}."
    # Informations manquantes : même règle
    gardees = [i for i in answer.get("informations_manquantes") or [] if not interdit(str(i))]
    answer["informations_manquantes"] = gardees
    return limites
