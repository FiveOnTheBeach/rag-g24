"""Cherche sur Pixabay une photo qui illustre le souvenir analysé.

Pré-requis :
    1. Créer un compte gratuit sur https://pixabay.com puis ouvrir https://pixabay.com/api/docs/
       une fois connecté : la clé s'affiche en haut de la page.
    2. L'ajouter dans le fichier .env : PIXABAY_API_KEY=…   (jamais dans le code ni sur GitHub)

Test seul (dans le terminal, venv activé) :
    python pixabay.py

Si la clé manque, si Pixabay ne répond pas ou ne trouve rien, la fonction renvoie None :
l'analyse du souvenir n'est jamais bloquée par la photo.
"""
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import certifi  # certificats à jour (déjà installé avec chromadb / ollama)
from dotenv import load_dotenv

# Sur Mac, le Python de python.org n'a pas toujours les certificats système :
# on lui donne ceux de certifi pour éviter l'erreur CERTIFICATE_VERIFY_FAILED.
_SSL = ssl.create_default_context(cafile=certifi.where())

load_dotenv()  # lit le .env aussi quand on lance « python pixabay.py » sans uvicorn
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")
URL_RECHERCHE = "https://pixabay.com/api/"

# Pixabay demande de garder les résultats en cache 24 h : même requête = pas de nouvel appel.
_CACHE: dict[str, tuple[float, dict | None]] = {}
DUREE_CACHE_S = 24 * 3600

TIMEOUT_S = 10          # délai par requête (une connexion 4G peut être lente à établir le HTTPS)
EN_PARALLELE = 3        # recherches simultanées : au-delà, les connexions lentes saturent
BUDGET_TOTAL_S = 15     # au-delà, on abandonne les photos restantes pour ne pas ralentir l'API


def _chercher(requete: str) -> dict | None:
    if requete in _CACHE and time.time() - _CACHE[requete][0] < DUREE_CACHE_S:
        return _CACHE[requete][1]
    params = urllib.parse.urlencode({
        "key": PIXABAY_API_KEY,
        "q": requete[:100],          # Pixabay limite la requête à 100 caractères
        "lang": "fr",                # les mots-clés sont en français
        "image_type": "photo",
        "orientation": "horizontal",
        "safesearch": "true",
        "per_page": 3,               # minimum accepté par Pixabay
    })
    req = urllib.request.Request(f"{URL_RECHERCHE}?{params}",
                                 headers={"User-Agent": "scent-journey-g24"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S, context=_SSL) as r:
        hits = json.loads(r.read().decode("utf-8")).get("hits", [])
    photo = None
    if hits:
        p = hits[0]
        photo = {
            "requete": requete,
            "url_image": p["webformatURL"],      # ~640 px de large
            "url_grande": p.get("largeImageURL", p["webformatURL"]),
            "description": p.get("tags", ""),
            "photographe": p.get("user", ""),
            "url_pixabay": p["pageURL"],         # page de la photo, pour le crédit
            "credit": f"Photo : {p.get('user', '')} sur Pixabay",
        }
    _CACHE[requete] = (time.time(), photo)
    return photo


def construire_requetes(comprehension: dict) -> list[str]:
    """Du plus précis au plus simple : « forêt après la pluie », puis « forêt »."""
    lieu = (comprehension.get("lieu") or "").strip()
    meteo = (comprehension.get("meteo") or "").strip()
    moment = (comprehension.get("moment") or "").strip()
    requetes = []
    if lieu and meteo:
        requetes.append(f"{lieu} {meteo}")
    if lieu and moment:
        requetes.append(f"{lieu} {moment}")
    if lieu:
        requetes.append(lieu)
    return requetes


def photo_pour_souvenir(comprehension: dict) -> dict | None:
    """Renvoie la première photo trouvée, ou None (clé absente, erreur, aucun résultat)."""
    if not PIXABAY_API_KEY or not isinstance(comprehension, dict):
        return None
    for requete in construire_requetes(comprehension):
        try:
            photo = _chercher(requete)
        except Exception as exc:  # réseau coupé, clé invalide, quota dépassé...
            print(f"[pixabay] échec pour « {requete} » : {exc}")
            return None
        if photo:
            return photo
    return None


def _chercher_avec_reessai(requete: str) -> dict | None:
    """Une 2e tentative si la première échoue (connexion lente, coupure passagère)."""
    try:
        return _chercher(requete)
    except Exception:
        return _chercher(requete)


def _une_photo(mot: str, limite: float) -> dict | None:
    """Photo pour un mot ou groupe de mots. Si rien n'est trouvé, on raccourcit par la fin :
    « épices torréfiées » → « épices » ; « thé à la menthe » → « thé à la » → « thé à » → « thé »."""
    mots = mot.split()
    while mots:
        if time.time() > limite:  # budget de temps dépassé : on n'essaie plus
            return None
        try:
            photo = _chercher_avec_reessai(" ".join(mots))
        except Exception as exc:
            print(f"[pixabay] échec pour « {' '.join(mots)} » : {exc}")
            return None
        if photo:
            return photo
        mots = mots[:-1]
    return None


EMOTION_VISUELLE = {
    "sécurité": "maison chaleureuse", "réconfort": "plaid tasse chaude", "calme": "lac paisible",
    "nostalgie": "photo ancienne", "joie": "enfants qui rient", "tristesse": "pluie sur vitre",
    "sérénité": "lac paisible", "liberté": "champ ouvert", "amour": "mains enlacées",
    "peur": "forêt sombre", "excitation": "feu d'artifice", "apaisement": "lac paisible",
}


def images_pour_comprehension(comprehension: dict) -> dict | None:
    """Une photo par mot de la compréhension (lieu, moment, météo, émotion, chaque élément).

    Les recherches partent 3 par 3, avec un budget de 15 s au total.
    Renvoie par exemple :
    {
      "lieu":    {"mot": "marché Marrakech", "image": {...}},
      "moment":  {"mot": "été après-midi",   "image": {...}},
      "meteo":   {...}, "emotion": {...},
      "elements": [{"mot": "épices torréfiées", "image": {...}}, ...]
    }
    "image" vaut null quand rien n'est trouvé pour ce mot.
    """
    if not PIXABAY_API_KEY or not isinstance(comprehension, dict):
        return None
    champs = {c: comprehension[c].strip() for c in ("lieu", "moment", "meteo", "emotion")
              if isinstance(comprehension.get(c), str) and comprehension[c].strip()}
    elements = [str(e).strip() for e in comprehension.get("elements") or [] if str(e).strip()]

    # Une émotion est abstraite : « sécurité » renvoyait un électricien.
    # On cherche une scène qui l'évoque (le mot affiché ne change pas).
    requetes = dict(champs)
    if "emotion" in requetes:
        requetes["emotion"] = EMOTION_VISUELLE.get(requetes["emotion"].lower(), requetes["emotion"])

    limite = time.time() + BUDGET_TOTAL_S
    with ThreadPoolExecutor(max_workers=EN_PARALLELE) as pool:
        futurs_champs = {c: pool.submit(_une_photo, mot, limite) for c, mot in requetes.items()}
        futurs_elements = [(mot, pool.submit(_une_photo, mot, limite)) for mot in elements]

    resultat = {c: {"mot": champs[c], "image": f.result()} for c, f in futurs_champs.items()}
    resultat["elements"] = [{"mot": mot, "image": f.result()} for mot, f in futurs_elements]
    return resultat


def photos_pour_pistes(pistes: list[dict]) -> None:
    """Ajoute une photo à chaque piste (champ "photo"), à partir de son "mot_image".
    Même budget de 15 s ; "photo" reste null si rien n'est trouvé."""
    if not PIXABAY_API_KEY:
        return
    a_chercher = [p for p in pistes if p.get("mot_image")]
    limite = time.time() + BUDGET_TOTAL_S
    with ThreadPoolExecutor(max_workers=EN_PARALLELE) as pool:
        futurs = [(p, pool.submit(_une_photo, p["mot_image"], limite)) for p in a_chercher]
    for p, f in futurs:
        p["photo"] = f.result()


if __name__ == "__main__":
    # Test : python pixabay.py   → simule la compréhension du souvenir de Marrakech
    exemple = {
        "lieu": "marché Marrakech", "moment": "été après-midi", "meteo": "soleil chaud",
        "emotion": "émerveillement sensoriel",
        "elements": ["épices torréfiées", "fleur d'oranger", "cuir chaud", "thé à la menthe", "cèdre brûlé"],
    }
    debut = time.time()
    images = images_pour_comprehension(exemple)
    for cle, val in (images or {}).items():
        for v in (val if isinstance(val, list) else [val]):
            url = v["image"]["url_image"] if v["image"] else "aucune photo"
            print(f"{cle:9} {v['mot']:25} → {url}")
    print(f"\n{time.time() - debut:.1f} s")
