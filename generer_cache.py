"""Génère le cache des réponses de l'IA pour la prod de Scent Journey.

Pourquoi : en prod, l'application ne peut pas appeler ce service tout le mois
(le PC devrait rester allumé avec le tunnel ngrok). On fait donc analyser une
liste de souvenirs à l'avance, par le vrai modèle, et l'application ressert
ces réponses. Aucune réponse n'est écrite ou retouchée à la main.

Utilisation :
  1. Démarrer Ollama, puis le service, dans ce dossier :
       python -m uvicorn api:app --port 8000 --env-file .env
  2. Commiter les changements en cours (le commit sert de version du prompt).
  3. Dans un autre terminal, dans ce dossier :
       python generer_cache.py

Entrée  : souvenirs_cache.txt (un souvenir par ligne, # = commentaire).
Sortie  : cache/cache-ia.json et cache/photos/ (à envoyer au tech-lead).
Il faut API_KEY (et PIXABAY_API_KEY pour les photos) dans le fichier .env.
"""

import json
import os
import shutil
import ssl
import certifi
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

DOSSIER = Path(__file__).resolve().parent
load_dotenv(DOSSIER / ".env")

URL_ASK = os.getenv("CACHE_URL_ASK", "http://127.0.0.1:8000/ask")
CLE_API = os.getenv("API_KEY", "")
FICHIER_SOUVENIRS = DOSSIER / "souvenirs_cache.txt"
SORTIE = DOSSIER / "cache"
PHOTOS = SORTIE / "photos"
DELAI_ASK_S = 300  # une analyse prend 20 à 40 s ; on laisse de la marge
DELAI_PHOTO_S = 30


def lire_souvenirs() -> list[str]:
    if not FICHIER_SOUVENIRS.exists():
        sys.exit(f"Fichier introuvable : {FICHIER_SOUVENIRS.name} (un souvenir par ligne).")
    lignes = FICHIER_SOUVENIRS.read_text(encoding="utf-8").splitlines()
    souvenirs = [l.strip() for l in lignes if l.strip() and not l.strip().startswith("#")]
    if not souvenirs:
        sys.exit(f"{FICHIER_SOUVENIRS.name} ne contient aucun souvenir.")
    if len(set(souvenirs)) != len(souvenirs):
        sys.exit(f"{FICHIER_SOUVENIRS.name} contient deux fois le même souvenir.")
    return souvenirs


def version_prompt() -> str:
    """Le commit du dépôt : il identifie le prompt utilisé (api.py, clarte.py…)."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=DOSSIER, capture_output=True,
                              text=True, check=True).stdout.strip()
    try:
        modifies = [l for l in git("status", "--porcelain").splitlines()
                    if l.endswith(".py") and not l.endswith("generer_cache.py")]
        if modifies:
            sys.exit("Des fichiers .py ne sont pas commités :\n  " + "\n  ".join(modifies)
                     + "\nCommitez-les d'abord : le commit sert de version du prompt.")
        return git("rev-parse", "--short", "HEAD")
    except (subprocess.CalledProcessError, FileNotFoundError):
        sys.exit("Impossible de lire le commit : lancez le script dans le dépôt git.")


def appeler_ask(souvenir: str) -> dict:
    corps = json.dumps({"question": souvenir, "forcer": True}).encode("utf-8")
    req = urllib.request.Request(URL_ASK, data=corps, method="POST", headers={
        "Content-Type": "application/json",
        "X-API-Key": CLE_API,
    })
    with urllib.request.urlopen(req, timeout=DELAI_ASK_S) as r:
        return json.loads(r.read().decode("utf-8"))


def telecharger(url: str, chemin: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "scent-journey-g24"})
    contexte = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(req, timeout=DELAI_PHOTO_S, context=contexte) as r:
        chemin.write_bytes(r.read())


def photos_de(reponse: dict) -> list[tuple[str, dict]]:
    """Les photos de la réponse : (nom, photo). La photo principale s'appelle
    « image » ; celles des mots, « lieu », « moment »… et « element-1 », « element-2 »…"""
    trouvees = []
    if isinstance(reponse.get("image"), dict):
        trouvees.append(("image", reponse["image"]))
    images = reponse.get("images") or {}
    for cle, valeur in images.items():
        if cle == "elements" and isinstance(valeur, list):
            for n, element in enumerate(valeur, 1):
                if isinstance(element, dict) and isinstance(element.get("image"), dict):
                    trouvees.append((f"element-{n}", element["image"]))
        elif isinstance(valeur, dict) and isinstance(valeur.get("image"), dict):
            trouvees.append((cle, valeur["image"]))
    return trouvees


def main() -> None:
    if not CLE_API:
        sys.exit("API_KEY manquante dans .env : le service refuserait les appels.")
    souvenirs = lire_souvenirs()
    version = version_prompt()

    # On repart d'un dossier vide : pas de vieilles photos d'une génération précédente
    if SORTIE.exists():
        shutil.rmtree(SORTIE)
    PHOTOS.mkdir(parents=True)

    entrees, erreurs, modeles = [], [], set()
    for n, souvenir in enumerate(souvenirs, 1):
        print(f"[{n}/{len(souvenirs)}] {souvenir[:70]}…")
        try:
            reponse = appeler_ask(souvenir)
        except urllib.error.HTTPError as e:
            erreurs.append(f"n° {n} : HTTP {e.code} ({e.read().decode('utf-8', 'replace')[:200]})")
            continue
        except Exception as e:  # service arrêté, délai dépassé…
            erreurs.append(f"n° {n} : {e}")
            continue

        if reponse.get("statut", "ok") != "ok" or not isinstance(reponse.get("answer"), dict):
            erreurs.append(f"n° {n} : pas d'analyse structurée (statut {reponse.get('statut')})")
            continue
        modeles.add(reponse.get("model"))

        photos = {}
        for nom, photo in photos_de(reponse):
            url = photo.get("url_image")
            if not url:
                continue
            fichier = f"{n:02d}-{nom}.jpg"
            try:
                telecharger(url, PHOTOS / fichier)
                photos[nom] = f"photos/{fichier}"
            except Exception as e:
                print(f"    photo « {nom} » non téléchargée : {e}")
        if not photos:
            print("    aucune photo (PIXABAY_API_KEY absente du .env ?)")

        entrees.append({"souvenir": souvenir, "reponse": reponse, "photos": photos})
        print(f"    ok, {len(photos)} photo(s)")

    if len(modeles) > 1:
        sys.exit(f"Plusieurs modèles dans les réponses ({modeles}) : un seul par fichier.")
    if not entrees:
        sys.exit("Aucune réponse obtenue : vérifiez que le service tourne sur le port 8000.\n"
                 + "\n".join(erreurs))

    cache = {
        "model": modeles.pop(),
        "version_prompt": version,
        "genere_le": datetime.now().astimezone().isoformat(timespec="seconds"),
        "entrees": entrees,
    }
    (SORTIE / "cache-ia.json").write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\n{len(entrees)} souvenir(s) dans cache/cache-ia.json, "
          f"{len(list(PHOTOS.iterdir()))} photo(s) dans cache/photos/.")
    if erreurs:
        print("Souvenirs ignorés (à signaler au tech-lead) :")
        for e in erreurs:
            print("  - " + e)
        sys.exit(1)


if __name__ == "__main__":
    main()
