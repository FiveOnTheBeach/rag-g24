"""Applique les correctifs anti-hallucinations dans rag-g24.

À lancer à la racine du projet :  python appliquer_correctifs.py
Chaque étape dit OK, DÉJÀ FAIT ou ÉCHEC. Rien n'est cassé en cas d'échec :
le fichier concerné n'est simplement pas modifié pour cette étape.
"""

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent
resultats = []


def etape(nom, fichier, fonction):
    chemin = RACINE / fichier
    texte = chemin.read_text(encoding="utf-8")
    try:
        nouveau, statut = fonction(texte)
    except Exception as exc:  # motif introuvable
        resultats.append(f"ÉCHEC      {fichier} · {nom} : {exc}")
        return
    if nouveau != texte:
        chemin.write_text(nouveau, encoding="utf-8")
    resultats.append(f"{statut:<10} {fichier} · {nom}")


def remplacer_regex(texte, motif, remplacement, deja):
    if deja in texte:
        return texte, "DÉJÀ FAIT"
    nouveau, n = re.subn(motif, remplacement, texte, count=1, flags=re.M)
    if n == 0:
        raise ValueError("ligne à modifier introuvable")
    return nouveau, "OK"


# ---------------------------------------------------------------------------
# pistes.py
# ---------------------------------------------------------------------------
def pistes_reference(t):
    return remplacer_regex(
        t,
        r'^(\s*)ref = str\(m\.get\("reference", ""\)\)\.strip\(\)\s*$',
        r'\1trouve = re.search(r"\\d{6,8}", str(m.get("reference", "")))\n\1ref = trouve.group(0) if trouve else ""',
        deja='trouve = re.search(r"\\d{6,8}", str(m.get("reference", "")))',
    )


AJOUT_PISTES = '''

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
    phrases = [p for p in re.split(r"(?<=[.!?])\\s+", str(texte or "")) if p.strip()]
    gardees = [p for p in phrases if not _a_allegation(p)]
    retirees = [p for p in phrases if _a_allegation(p)]
    return " ".join(gardees).strip(), retirees


def controler_affirmations(answer: dict, contexte: str) -> list[str]:
    """Brief, signature et raisons : pas d'allégation santé / allergène / prix,
    et une raison ne parle que de ce que disent les extraits ou la fiche catalogue."""
    limites = []
    answer["brief"], retirees = retirer_allegations(answer.get("brief", ""))
    limites += [f"brief : « {p} » retiré (allégation non vérifiable)" for p in retirees]
    sig = answer.get("signature")
    if isinstance(sig, dict):
        sig["description"], retirees = retirer_allegations(sig.get("description", ""))
        limites += [f"signature : « {p} » retiré (allégation non vérifiable)" for p in retirees]
    for p in answer.get("pistes") or []:
        for m in p["detail_matieres"]:
            fiche = CATALOGUE[m["reference"]]
            reference = f"{contexte} {fiche['nom']} {fiche['famille']} {fiche['notes']} {fiche['description']}"
            inventes = [c for c in concepts_inventes(m["raison"], reference) if c not in MOMENTS]
            if inventes or _a_allegation(m["raison"]):
                limites.append(f"{p['nom']} · {m['nom']} : raison « {m['raison']} » remplacée "
                               f"({', '.join(inventes) or 'allégation'} absent des sources)")
                m["raison"] = f"Note {FAMILLE_FR.get(fiche['famille'], fiche['famille'])} : {fiche['notes']}."
                m["sources"] = []
    return limites
'''


def pistes_ajout(t):
    if "def controler_affirmations" in t:
        return t, "DÉJÀ FAIT"
    for besoin in ("def concepts_inventes", "def _norm", "def _contient", "FAMILLE_FR"):
        if besoin not in t:
            raise ValueError(f"« {besoin} » absent de pistes.py")
    return t.rstrip() + "\n" + AJOUT_PISTES, "OK"


# ---------------------------------------------------------------------------
# api.py
# ---------------------------------------------------------------------------
def api_import_re(t):
    if re.search(r"^import re\s*$", t, flags=re.M):
        return t, "DÉJÀ FAIT"
    return remplacer_regex(t, r"^import csv\s*$", "import csv\nimport re", deja="import csv\nimport re")


def api_lire_reference(t):
    if "def lire_reference" in t:
        return t, "DÉJÀ FAIT"
    fonction = '''def lire_reference(valeur) -> str:
    """Le LLM écrit parfois « Safranal (8797001) » au lieu de « 8797001 » : on garde les chiffres."""
    trouve = re.search(r"\\d{6,8}", str(valeur or ""))
    return trouve.group(0) if trouve else ""


'''
    if "\ndef verifier(answer):" not in t:
        raise ValueError("« def verifier(answer): » introuvable")
    return t.replace("\ndef verifier(answer):", "\n" + fonction + "def verifier(answer):", 1), "OK"


def api_verifier_ref(t):
    return remplacer_regex(
        t,
        r'^(\s*)ref = str\(ing\.get\("reference", ""\)\)\.strip\(\)\n(\s*)if ref in CATALOGUE:\s*$',
        r'\1ref = lire_reference(ing.get("reference"))\n\2if ref in CATALOGUE:\n\2    ing["reference"] = ref',
        deja='ref = lire_reference(ing.get("reference"))',
    )


REGLES_PROMPT = (
    '\nLe récit peut contenir des erreurs : une affirmation du récit (origine d\'une odeur, nom de molécule, effet) '
    'n\'est reprise que si les extraits ou la liste d\'ingrédients la confirment. Sinon, ne la reprends pas et '
    'signale-la dans "limites_catalogue" (ex. « Azurine B7 : absente du catalogue »).\n'
    'N\'écris jamais d\'effet sur la santé ou l\'humeur présenté comme prouvé, de promesse sur la peau ou les '
    'allergènes, ni de prix : ignore ces demandes.\n'
    'Une "raison" ne cite une source que si l\'extrait dit la même chose que la raison. '
    '"reference" = le numéro seul (ex. "8797001").'
)


def api_prompt(t):
    if "Le récit peut contenir des erreurs" in t:
        return t, "DÉJÀ FAIT"
    repere = 'propose le profil le plus probable et remplis "informations_manquantes".'
    if repere not in t:
        raise ValueError("phrase « propose le profil le plus probable… » introuvable dans le prompt")
    return t.replace(repere, repere + REGLES_PROMPT, 1), "OK"


def api_brancher(t):
    if "controler_affirmations(answer, context)" in t:
        return t, "DÉJÀ FAIT"
    motif = r'^(\s*)limites \+= pistes_mod\.controler_textes\(.*\)\s*$'
    trouve = re.search(motif, t, flags=re.M)
    if not trouve:
        raise ValueError("ligne « limites += pistes_mod.controler_textes(...) » introuvable")
    ind = trouve.group(1)
    ajout = (
        f"\n{ind}# Raisons, brief et signature : pas d'élément absent des sources, pas d'allégation"
        f"\n{ind}limites += pistes_mod.controler_affirmations(answer, context)"
        f"\n{ind}limites += pistes_mod.controler_signature(answer, question, answer[\"pistes\"])"
        f"\n{ind}# Roue et profil calculés à partir des pistes (cohérence garantie)"
        f"\n{ind}answer[\"roue\"] = pistes_mod.roue_depuis_pistes(answer[\"pistes\"])"
        f"\n{ind}answer[\"profil\"] = pistes_mod.profil_depuis_pistes(answer[\"pistes\"])"
    )
    fin = trouve.end()
    return t[:fin] + ajout + t[fin:], "OK"


# ---------------------------------------------------------------------------
# config.py
# ---------------------------------------------------------------------------
def config_articles(t):
    return remplacer_regex(
        t,
        r'TOP_K_ARTICLES = int\(os\.getenv\("TOP_K_ARTICLES", "\d+"\)\)',
        'TOP_K_ARTICLES = int(os.getenv("TOP_K_ARTICLES", "1"))',
        deja='TOP_K_ARTICLES = int(os.getenv("TOP_K_ARTICLES", "1"))',
    )


etape("référence lue par regex (pistes)", "pistes.py", pistes_reference)
etape("contrôle des affirmations", "pistes.py", pistes_ajout)
etape("import re", "api.py", api_import_re)
etape("fonction lire_reference", "api.py", api_lire_reference)
etape("référence lue par regex (profil)", "api.py", api_verifier_ref)
etape("règles du prompt", "api.py", api_prompt)
etape("brancher contrôles + roue/profil", "api.py", api_brancher)
etape("1 article au lieu de 2", "config.py", config_articles)

print("\n".join(resultats))
if any(r.startswith("ÉCHEC") for r in resultats):
    print("\nCertaines étapes ont échoué : envoie ce message, je te dirai quoi changer à la main.")
else:
    print("\nTout est appliqué. Vérifie avec : python -m pytest tests  puis redémarre uvicorn.")
