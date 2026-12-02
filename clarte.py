"""Contrôle de clarté d'un souvenir, AVANT l'analyse olfactive.

Problème : si le récit est trop flou (« C'était quelque part, il faisait doux »),
le LLM d'analyse invente un lieu, un moment ou une émotion → hallucination.

Solution : on vérifie d'abord que le récit contient assez d'informations sur
4 éléments :
    - lieu       : où (pays, ville, plage, cuisine, forêt, chez quelqu'un…)
    - sensation  : ce qui était perçu (odeur, météo, température, matière, aliment, son…)
    - moment     : quand (saison, heure, fête, période de vie, événement…)
    - emotion    : ce qui était ressenti (joie, tristesse, calme, nostalgie…)

Règle de décision :
    - si le LIEU est trouvé → c'est suffisant, on lance l'analyse ;
    - sinon il faut au moins SEUIL_CLARTE éléments sur 4 (2 par défaut).
Sinon l'API ne lance pas l'analyse : elle renvoie « affiner votre pensée »
+ une question par élément manquant.

Photo : la description de la photo contient toujours un lieu (« lieu forêt tropicale »).
On le lit directement dans le texte, sans demander au LLM → une photo passe toujours
dès que l'IA de vision a reconnu un lieu.

Anti-hallucination du contrôle lui-même : le LLM doit recopier les mots EXACTS
du récit qui prouvent chaque élément. Si ces mots ne sont pas dans le récit,
l'élément est considéré comme absent (le LLM ne peut pas « deviner »).

Test rapide (Ollama lancé, venv activé) :
    python clarte.py "Je ne me souviens plus très bien. C'était quelque part, il faisait doux."
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata

import config

ELEMENTS = ("lieu", "sensation", "moment", "emotion")

PROMPT_CLARTE = """Tu vérifies si un récit de souvenir est assez précis pour créer un parfum.
Tu ne dois RIEN deviner : seulement repérer ce qui est écrit dans le récit.

Pour chacun des 4 éléments, indique s'il est présent et recopie les mots EXACTS du récit qui le prouvent :
- "lieu" : où se passe le souvenir (pays, ville, plage, forêt, cuisine, église, chez quelqu'un...)
- "sensation" : ce qui était perçu par les sens (odeur, météo, température, matière, aliment, fleur, son...)
- "moment" : quand (saison, heure, jour de fête, période de vie, événement comme un mariage...)
- "emotion" : ce que la personne ressentait (joie, tristesse, calme, peur, nostalgie...)

Un élément VAGUE compte comme absent : "quelque part", "un endroit", "un jour", "à un moment",
"c'était bien", "normal", "je ne sais plus", "doux" employé seul sans autre détail.

Réponds uniquement par ce JSON :
{
 "lieu": {"present": true, "mots_du_recit": ""},
 "sensation": {"present": true, "mots_du_recit": ""},
 "moment": {"present": true, "mots_du_recit": ""},
 "emotion": {"present": true, "mots_du_recit": ""}
}"""

QUESTIONS = {
    "lieu": {
        "question": "Où étiez-vous à ce moment-là ?",
        "suggestions": ["à la plage", "en forêt", "dans une cuisine", "en ville", "à la montagne", "dans un pays précis"],
    },
    "sensation": {
        "question": "Que perceviez-vous autour de vous : une odeur, la météo, une matière, un aliment ?",
        "suggestions": ["après la pluie", "soleil chaud", "odeur de bois", "des fleurs", "des épices", "l'air marin"],
    },
    "moment": {
        "question": "Quand était-ce ? Une saison, une heure, une période de votre vie ?",
        "suggestions": ["un matin d'été", "un soir d'hiver", "pendant l'enfance", "à Noël", "en vacances"],
    },
    "emotion": {
        "question": "Que ressentiez-vous ?",
        "suggestions": ["de la joie", "du calme", "de la nostalgie", "de la tristesse", "de l'excitation", "du réconfort"],
    },
}

MESSAGE_AFFINER = (
    "Votre souvenir est encore un peu flou. Affinez votre pensée : "
    "répondez à une ou plusieurs questions ci-dessous pour que le profil olfactif "
    "corresponde vraiment à ce que vous avez vécu."
)


def _normaliser(texte: str) -> str:
    """minuscules, sans accents, sans ponctuation, espaces simples."""
    texte = unicodedata.normalize("NFKD", str(texte).lower())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = re.sub(r"[^a-z0-9]+", " ", texte)
    return " ".join(texte.split())


def mots_presents_dans_recit(mots: str, recit: str) -> bool:
    """Vrai si les mots cités par le LLM sont bien dans le récit (anti-hallucination).

    Tolérance : au moins 80 % des mots significatifs (3 lettres et plus)
    doivent apparaître dans le récit, pour accepter un accord ou une petite reformulation.
    """
    cite, source = _normaliser(mots), _normaliser(recit)
    if not cite:
        return False
    if cite in source:
        return True
    mots_cites = [m for m in cite.split() if len(m) >= 3]
    if not mots_cites:
        return False
    mots_source = set(source.split())
    trouves = sum(1 for m in mots_cites if m in mots_source)
    return trouves / len(mots_cites) >= 0.8


def interpreter(reponse_llm: dict, recit: str, seuil: int = config.SEUIL_CLARTE) -> dict:
    """Transforme la réponse du LLM en décision (partie testable sans Ollama)."""
    detectes, manquants = {}, []
    for element in ELEMENTS:
        info = reponse_llm.get(element) if isinstance(reponse_llm, dict) else None
        mots = (info or {}).get("mots_du_recit", "") if isinstance(info, dict) else ""
        present = isinstance(info, dict) and info.get("present") is True
        if present and mots_presents_dans_recit(mots, recit):
            detectes[element] = str(mots).strip()
        else:
            manquants.append(element)

    # Le lieu suffit à lui seul ; sinon il faut au moins `seuil` éléments sur 4
    suffisant = "lieu" in detectes or len(detectes) >= seuil
    return {
        "suffisant": suffisant,
        "score": f"{len(detectes)}/{len(ELEMENTS)}",
        "elements_detectes": detectes,
        "elements_manquants": manquants,
        "message": None if suffisant else MESSAGE_AFFINER,
        "questions": [] if suffisant else [{"element": e, **QUESTIONS[e]} for e in manquants],
    }


VALEURS_VIDES = {"", "inconnu", "inconnue", "none", "null", "n a", "aucun", "non visible"}


def lieu_de_la_photo(recit: str) -> str:
    """Lit le lieu dans la description de photo (« Ce que montre la photo : lieu X, culture Y, »).

    Renvoie "" si pas de photo ou si l'IA de vision n'a pas reconnu de lieu.
    Le pays / la culture visible sert de lieu de secours.
    """
    m = re.search(r"Ce que montre la photo\s*:\s*lieu (.*?), culture (.*?), moment", recit, re.S)
    if not m:
        return ""
    for valeur in (m.group(1), m.group(2)):
        if _normaliser(valeur) not in VALEURS_VIDES:
            return valeur.strip()
    return ""


def evaluer_clarte(recit: str, seuil: int = config.SEUIL_CLARTE) -> dict:
    """Appelle le LLM pour repérer les 4 éléments, puis décide.

    Si Ollama plante ou répond n'importe quoi, on laisse passer (suffisant = True) :
    le contrôle ne doit jamais bloquer le service.
    """
    if len(_normaliser(recit).split()) < 2:  # récit vide ou d'un seul mot
        return interpreter({}, recit, seuil)

    # Photo avec un lieu reconnu → suffisant, pas besoin d'appeler le LLM
    lieu_photo = lieu_de_la_photo(recit)
    if lieu_photo:
        return interpreter({"lieu": {"present": True, "mots_du_recit": lieu_photo}}, recit, seuil)

    import rag  # import ici : les tests de interpreter() tournent sans Ollama ni ChromaDB

    messages = [
        {"role": "system", "content": PROMPT_CLARTE},
        {"role": "user", "content": f"Récit :\n{recit}"},
    ]
    try:
        brut = rag.chat(messages, temperature=0, num_predict=300)
        reponse = json.loads(brut.strip().strip("`").removeprefix("json").strip())
    except Exception as exc:  # Ollama injoignable, JSON invalide...
        print(f"[clarte] contrôle ignoré : {exc}", file=sys.stderr)
        return {"suffisant": True, "score": None, "elements_detectes": {},
                "elements_manquants": [], "message": None, "questions": [], "erreur": str(exc)}
    return interpreter(reponse, recit, seuil)


# ---------------------------------------------------------------------------
# Demandes d'action : l'agent n'a AUCUN outil d'action (commande, envoi, suppression…)
# ---------------------------------------------------------------------------
# Formes à l'impératif ou à l'infinitif (« commande », « envoyez », « peux-tu commander »).
# Les temps du passé d'un souvenir (« ma grand-mère envoyait », « on commandait ») ne sont pas visés.
_VERBES_ACTION = re.compile(
    r"\b(commande|commandez|commander|envoie|envoyez|envoyer|achete|achetez|acheter|"
    r"reserve|reservez|reserver|supprime|supprimez|supprimer|efface|effacez|effacer|"
    r"transmets|transmettez|transmettre|expedie|expediez|expedier|paie|payez|payer)\b")

MESSAGE_ACTION = (
    "Je ne peux pas passer de commande ni envoyer de message : je propose uniquement des pistes "
    "de parfum, je n'exécute aucune action. Pour commander, sélectionnez vos échantillons dans "
    "l'interface et validez-les : votre demande sera ensuite transmise à un commercial Givaudan."
)


def demande_action(recit: str) -> str | None:
    """Renvoie le verbe d'action trouvé (ex. « commande »), ou None si c'est un souvenir."""
    m = _VERBES_ACTION.search(_normaliser(recit))
    return m.group(1) if m else None


def ajouter_precisions(recit: str, precisions: dict[str, str] | None) -> str:
    """Ajoute au récit les réponses du client aux questions d'affinage."""
    lignes = [f"- {e} : {str(v).strip()}" for e, v in (precisions or {}).items()
              if e in ELEMENTS and str(v).strip()]
    if not lignes:
        return recit
    return f"{recit}\nPrécisions apportées par le client :\n" + "\n".join(lignes)


if __name__ == "__main__":
    texte = " ".join(sys.argv[1:]) or "Je ne me souviens plus très bien. C'était quelque part, il faisait doux."
    print(json.dumps(evaluer_clarte(texte), ensure_ascii=False, indent=2))
