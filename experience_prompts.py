"""
Expérience IA générative : comparer 2 formulations de prompt sur 3 souvenirs identiques.

Tâche (extraction) : transformer un souvenir en « brief olfactif » structuré, en JSON :
    {"familles": [3 familles], "notes_evoquees": [...], "ambiance": "..."}

Modèle : LLM exécuté en local avec Ollama -> aucune clé API.

Usage :
    python experience_prompts.py --modele ministral-3:8b --catalogue catalogue_givaudan_complet.csv

Sorties (dossier resultats/) :
    experience_brute.json  : entrées, prompts complets, sorties brutes et scores
    evaluation.csv         : une ligne par (prompt, cas), avec une colonne vide
                             « pertinence_humaine » (1 à 5) à remplir par l'équipe
    synthese.md            : tableau comparatif des deux prompts
"""
import argparse
import csv
import json
import os
import re
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/chat")

# Utilisées seulement si le catalogue n'est pas fourni. Mieux vaut le fournir.
FAMILLES_DEFAUT = ["Floral", "Fruity", "Citrus", "Herbal - Agrestic", "Woody", "Green", "Ambery",
    "Spicy", "Musky", "Leather - Moss", "Gourmand", "Aldehydic", "Marine"]

# ---------------------------------------------------------------------------
# 1. Les trois cas de test, identiques pour les deux prompts.
#    "attendu" = référence fixée par l'équipe AVANT de lancer l'expérience.
#    Adapter les noms de familles à ceux du catalogue si besoin.
# ---------------------------------------------------------------------------
CAS = [
    {
        "id": "C1",
        "souvenir": "Une averse d'été sur la terrasse en bois de mes grands-parents, "
                    "l'odeur de la terre mouillée et du jardin juste après la pluie.",
        "attendu": ["Marine", "Green", "Woody"],
    },
    {
        "id": "C2",
        "souvenir": "Le marché provençal un samedi matin : les cagettes de citrons, "
                    "les bouquets de lavande et de thym, les pêches bien mûres.",
        "attendu": ["Citrus", "Herbal - Agrestic", "Fruity"],
    },
    {
        "id": "C3",
        "souvenir": "Un feu de cheminée dans un chalet après une journée de ski, "
                    "un chocolat chaud à la cannelle et une couverture en laine.",
        "attendu": ["Woody", "Spicy", "Gourmand"],
    },
]

# ---------------------------------------------------------------------------
# 2. Les deux formulations de prompt.
# ---------------------------------------------------------------------------
# Prompt A : consigne courte, sans liste fermée, sans schéma, sans exemple.
PROMPT_A = (
    "Voici un souvenir : « {souvenir} »\n"
    "Donne les 3 familles olfactives principales, les notes évoquées et l'ambiance. "
    "Réponds en JSON."
)

# Prompt B : rôle + liste fermée + règles + schéma exact + un exemple (few-shot).
# L'exemple porte sur un souvenir différent des cas de test.
PROMPT_B_SYSTEME = (
    "Tu es un assistant parfumeur chez Givaudan. Tu transformes un souvenir en brief olfactif.\n"
    "Règles :\n"
    "1. Choisis EXACTEMENT 3 familles, uniquement dans cette liste : {familles}.\n"
    "2. Classe-les de la plus importante à la moins importante.\n"
    "3. « notes_evoquees » : 3 à 5 odeurs concrètes citées ou suggérées par le souvenir.\n"
    "4. « ambiance » : une phrase de 20 mots maximum.\n"
    "5. Réponds UNIQUEMENT avec un objet JSON valide, sans texte autour, au format :\n"
    '{{"familles": ["...", "...", "..."], "notes_evoquees": ["..."], "ambiance": "..."}}'
)
PROMPT_B_EXEMPLE_USER = "Souvenir : « Une promenade en forêt de pins en automne, les aiguilles sous les pieds. »"
PROMPT_B_EXEMPLE_ASSISTANT = json.dumps(
    {
        "familles": ["Woody", "Green", "Herbal - Agrestic"],
        "notes_evoquees": ["aiguilles de pin", "résine", "sous-bois humide"],
        "ambiance": "Une marche calme et fraîche dans une forêt de pins, un jour d'automne.",
    },
    ensure_ascii=False,
)
PROMPT_B_USER = "Souvenir : « {souvenir} »"


def messages_prompt_a(souvenir, familles):
    return [{"role": "user", "content": PROMPT_A.format(souvenir=souvenir)}]


def messages_prompt_b(souvenir, familles):
    return [
        {"role": "system", "content": PROMPT_B_SYSTEME.format(familles=", ".join(familles))},
        {"role": "user", "content": PROMPT_B_EXEMPLE_USER},
        {"role": "assistant", "content": PROMPT_B_EXEMPLE_ASSISTANT},
        {"role": "user", "content": PROMPT_B_USER.format(souvenir=souvenir)},
    ]


PROMPTS = {
    "A_simple": messages_prompt_a,
    "B_structure": messages_prompt_b,
}


# ---------------------------------------------------------------------------
# 3. Appel au modèle
# ---------------------------------------------------------------------------
def appeler_modele(modele, messages, temperature, seed):
    """Appelle Ollama. On n'utilise PAS l'option format=json, pour mesurer
    si le prompt suffit à obtenir un JSON valide."""
    t0 = time.time()
    corps = json.dumps({
        "model": modele,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature, "seed": seed},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=corps, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as rep:
        data = json.loads(rep.read().decode("utf-8"))
    return {
        "texte": data["message"]["content"],
        "modele_reel": data.get("model", modele),
        "duree_s": round(time.time() - t0, 2),
    }


# ---------------------------------------------------------------------------
# 4. Évaluation automatique
# ---------------------------------------------------------------------------
def normaliser(s):
    s = unicodedata.normalize("NFD", str(s).strip().lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def extraire_json(texte):
    """Renvoie (objet, json_direct). json_direct = True si la réponse est
    du JSON pur, False si on a dû le chercher dans du texte."""
    try:
        return json.loads(texte), True
    except (json.JSONDecodeError, TypeError):
        pass
    m = re.search(r"\{.*\}", texte or "", flags=re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0)), False
        except json.JSONDecodeError:
            pass
    return None, False


def evaluer(texte, attendu, familles_catalogue):
    obj, json_direct = extraire_json(texte)
    res = {
        "json_valide": obj is not None and isinstance(obj, dict),
        "json_sans_texte_autour": json_direct,
        "cles_ok": False,
        "trois_familles": False,
        "ambiance_20_mots": False,
        "familles_predites": [],
        "part_familles_du_catalogue": 0.0,
        "precision": 0.0,
        "rappel": 0.0,
        "f1": 0.0,
    }
    if not res["json_valide"]:
        res["format_global_ok"] = False
        return res

    res["cles_ok"] = {"familles", "notes_evoquees", "ambiance"} <= set(obj.keys())
    familles = obj.get("familles", [])
    if not isinstance(familles, list):
        familles = [familles]
    familles = [str(f) for f in familles]
    res["familles_predites"] = familles
    res["trois_familles"] = len(familles) == 3
    ambiance = obj.get("ambiance", "")
    res["ambiance_20_mots"] = isinstance(ambiance, str) and 0 < len(ambiance.split()) <= 20

    cat = {normaliser(f) for f in familles_catalogue}
    pred = [normaliser(f) for f in familles]
    gold = {normaliser(f) for f in attendu}
    if pred:
        res["part_familles_du_catalogue"] = round(sum(p in cat for p in pred) / len(pred), 2)
        vrais = len(set(pred) & gold)
        res["precision"] = round(vrais / len(set(pred)), 2)
        res["rappel"] = round(vrais / len(gold), 2)
        if vrais:
            res["f1"] = round(2 * res["precision"] * res["rappel"] / (res["precision"] + res["rappel"]), 2)

    res["format_global_ok"] = all(
        res[k] for k in ("json_valide", "json_sans_texte_autour", "cles_ok", "trois_familles", "ambiance_20_mots")
    )
    return res


# ---------------------------------------------------------------------------
# 5. Programme principal
# ---------------------------------------------------------------------------
def charger_familles(chemin):
    if not chemin:
        print("! Catalogue non fourni : liste de familles par défaut utilisée.")
        return FAMILLES_DEFAUT
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        sep = ";" if ";" in f.readline() else ","
        f.seek(0)
        lignes = list(csv.DictReader(f, delimiter=sep))
    col = "famille_olfactive" if "famille_olfactive" in lignes[0] else "famille"
    familles = sorted({(l[col] or "").strip() for l in lignes} - {""})
    print(f"Familles du catalogue ({len(familles)}) : {familles}")
    return familles


def verifier_references(familles):
    cat = {normaliser(f) for f in familles}
    for cas in CAS:
        absentes = [f for f in cas["attendu"] if normaliser(f) not in cat]
        if absentes:
            print(f"! {cas['id']} : familles attendues absentes du catalogue : {absentes}. "
                  "Corriger CAS[...]['attendu'] avant de conclure.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modele", required=True, help="Nom du modèle Ollama, ex. ministral-3:8b")
    ap.add_argument("--catalogue", default=None, help="CSV du catalogue (colonne 'famille')")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--sortie", default="resultats")
    args = ap.parse_args()

    familles = charger_familles(args.catalogue)
    verifier_references(familles)
    sortie = Path(args.sortie)
    sortie.mkdir(exist_ok=True)

    lignes, brut = [], []
    modele_reel = args.modele
    for nom_prompt, construire in PROMPTS.items():
        for cas in CAS:
            messages = construire(cas["souvenir"], familles)
            print(f"-> {nom_prompt} / {cas['id']} ...", end=" ", flush=True)
            rep = appeler_modele(args.modele, messages, args.temperature, args.seed)
            modele_reel = rep["modele_reel"]
            ev = evaluer(rep["texte"], cas["attendu"], familles)
            print(f"{rep['duree_s']} s | format {'OK' if ev['format_global_ok'] else 'KO'} | F1 {ev['f1']}")

            brut.append({
                "prompt": nom_prompt, "cas": cas["id"], "souvenir": cas["souvenir"],
                "attendu": cas["attendu"], "messages_envoyes": messages,
                "sortie_brute": rep["texte"], "duree_s": rep["duree_s"], "evaluation": ev,
            })
            lignes.append({
                "prompt": nom_prompt, "cas": cas["id"], "duree_s": rep["duree_s"],
                "attendu": " | ".join(cas["attendu"]),
                "predit": " | ".join(ev["familles_predites"]),
                "format_global_ok": ev["format_global_ok"],
                "json_valide": ev["json_valide"],
                "json_sans_texte_autour": ev["json_sans_texte_autour"],
                "cles_ok": ev["cles_ok"], "trois_familles": ev["trois_familles"],
                "ambiance_20_mots": ev["ambiance_20_mots"],
                "part_familles_du_catalogue": ev["part_familles_du_catalogue"],
                "precision": ev["precision"], "rappel": ev["rappel"], "f1": ev["f1"],
                "pertinence_humaine": "",  # à remplir par l'équipe : 1 (hors sujet) à 5 (très juste)
                "sortie_brute": rep["texte"].replace("\n", " "),
            })

    meta = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "modele": modele_reel,
        "execution": "local via Ollama (aucune clé API)",
        "temperature": args.temperature,
        "seed": args.seed,
        "tache": "extraction d'un brief olfactif JSON à partir d'un souvenir",
        "familles_autorisees": familles,
    }
    (sortie / "experience_brute.json").write_text(
        json.dumps({"meta": meta, "resultats": brut}, ensure_ascii=False, indent=2), encoding="utf-8")

    with open(sortie / "evaluation.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(lignes)

    # Synthèse par prompt
    md = [f"# Synthèse : modèle `{modele_reel}`, température {args.temperature}\n",
          "| Prompt | Format respecté | JSON valide | Familles du catalogue | F1 moyen | Temps moyen (s) |",
          "|---|---|---|---|---|---|"]
    for nom_prompt in PROMPTS:
        sel = [l for l in lignes if l["prompt"] == nom_prompt]
        n = len(sel)
        md.append(
            f"| {nom_prompt} | {sum(l['format_global_ok'] for l in sel)}/{n} "
            f"| {sum(l['json_valide'] for l in sel)}/{n} "
            f"| {sum(l['part_familles_du_catalogue'] for l in sel) / n:.0%} "
            f"| {sum(l['f1'] for l in sel) / n:.2f} "
            f"| {sum(l['duree_s'] for l in sel) / n:.1f} |"
        )
    md.append("\nPertinence humaine : à compléter dans evaluation.csv (colonne pertinence_humaine).")
    (sortie / "synthese.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    print(f"\nFichiers écrits dans {sortie.resolve()}")


if __name__ == "__main__":
    main()
