"""Expérience IA générative (Quentin) : 2 prompts x 3 cas, extraction des éléments d'un souvenir.

À lancer dans un terminal, sur l'ordinateur où Ollama tourne avec ministral-3:8b :
    python3 extraction_prompts.py

Aucune bibliothèque à installer (Python standard uniquement), aucune clé API.
Crée le fichier extraction_brute.json, lu ensuite par le notebook ia_generative_prompts.ipynb.
"""
import json
import time
import urllib.request
from datetime import datetime

MODELE = "ministral-3:8b"
OLLAMA_URL = "http://localhost:11434"
OPTIONS = {"temperature": 0, "seed": 42}

CAS = [
    {"id": "Cas 1 - clair",
     "recit": "Le dimanche matin chez ma grand-mère dans le sud, l'odeur de fleur d'oranger et du linge propre séché au soleil, je me sentais en sécurité.",
     "attendu": {"lieu": True, "moment": True, "sensation": True, "emotion": True}},
    {"id": "Cas 2 - flou",
     "recit": "Je ne me souviens plus très bien. C'était quelque part, il faisait doux.",
     "attendu": {"lieu": False, "moment": False, "sensation": False, "emotion": False}},
    {"id": "Cas 3 - partiel",
     "recit": "Une odeur de cannelle et d'orange, je me sentais heureux.",
     "attendu": {"lieu": False, "moment": False, "sensation": True, "emotion": True}},
]

PROMPT_A = """Extrais de ce souvenir le lieu, le moment, la sensation et l'émotion.
Réponds en JSON avec les clés "lieu", "moment", "sensation" et "emotion"."""

PROMPT_B = """Tu vérifies si un récit de souvenir est assez précis pour créer un parfum.
Tu ne dois RIEN deviner : seulement repérer ce qui est écrit dans le récit.

Pour chacun des 4 éléments, indique s'il est présent et recopie les mots EXACTS du récit qui le prouvent :
- "lieu" : où se passe le souvenir (pays, ville, plage, forêt, cuisine, chez quelqu'un...)
- "sensation" : ce qui était perçu par les sens (odeur, météo, température, matière, aliment, fleur, son...)
- "moment" : quand (saison, heure, jour de fête, période de vie, événement...)
- "emotion" : ce que la personne ressentait (joie, tristesse, calme, peur, nostalgie...)

Un élément VAGUE compte comme absent : "quelque part", "un endroit", "un jour", "à un moment",
"c'était bien", "je ne sais plus", "doux" employé seul sans autre détail.
Si un élément est absent, mets "present": false et "mots_du_recit": "".

Réponds uniquement par ce JSON, sans texte autour :
{
 "lieu": {"present": true, "mots_du_recit": ""},
 "moment": {"present": true, "mots_du_recit": ""},
 "sensation": {"present": true, "mots_du_recit": ""},
 "emotion": {"present": true, "mots_du_recit": ""}
}"""

PROMPTS = {"A - simple": PROMPT_A, "B - structuré": PROMPT_B}


def messages_pour(prompt, recit):
    return [{"role": "system", "content": prompt},
            {"role": "user", "content": f"Récit :\n{recit}"}]


def appeler(messages):
    corps = json.dumps({"model": MODELE, "messages": messages, "stream": False,
                        "options": OPTIONS}).encode("utf-8")
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=corps,
                                 headers={"Content-Type": "application/json"})
    debut = time.time()
    with urllib.request.urlopen(req, timeout=300) as rep:
        data = json.loads(rep.read().decode("utf-8"))
    return data["message"]["content"], round(time.time() - debut, 1)


if __name__ == "__main__":
    resultats = []
    for nom, prompt in PROMPTS.items():
        for cas in CAS:
            messages = messages_pour(prompt, cas["recit"])
            brut, duree = appeler(messages)
            resultats.append({"prompt": nom, "cas": cas["id"], "entree": cas["recit"],
                              "messages_envoyes": messages, "sortie_brute": brut, "duree_s": duree})
            print(f"{nom} | {cas['id']} : {duree} s")
    sortie = {"meta": {"modele": MODELE, "options": OPTIONS, "date": datetime.now().isoformat(timespec="seconds"),
                       "execution": "Ollama local, sans clé API"},
              "resultats": resultats}
    with open("extraction_brute.json", "w", encoding="utf-8") as f:
        json.dump(sortie, f, ensure_ascii=False, indent=2)
    print("\nRésultats enregistrés dans extraction_brute.json")
