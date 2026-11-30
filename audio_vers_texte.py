"""Transforme un enregistrement vocal en texte pour le RAG Scent Journey.

Usage (dans le terminal, dossier rag-g24, venv activé) :
    python audio_vers_texte.py mon_souvenir.m4a

Pré-requis :
    pip install faster-whisper
    (le modèle Whisper se télécharge tout seul au premier lancement, ~500 Mo pour "small",
     puis tout tourne en local, sans connexion)

Formats acceptés : m4a (Dictaphone du Mac / iPhone), mp3, wav, webm et mp4
(ce que produit l'enregistrement du navigateur côté appli web).
"""
import json
import os
import sys
import time

import av
import numpy as np
from faster_whisper import WhisperModel

# "base" = plus rapide, "small" = meilleur compromis en français, "medium" = plus précis mais lent
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

# Vocabulaire donné à Whisper à l'avance : il reconnaît mieux ces mots s'il les "attend".
# À compléter avec les mots que vos tests transcrivent mal.
VOCABULAIRE = (
    "Souvenir olfactif raconté à voix haute. Thaïlande, Marrakech, Bangkok, Kyoto, mousson, "
    "embruns, sous-bois, encens, safran, cannelle, oranges confites, citronnelle, jasmin, "
    "vétiver, patchouli, ylang-ylang, fleur d'oranger, frangipanier, pain d'épices."
)

_modele = None  # chargé une seule fois, au premier appel (le chargement prend quelques secondes)


def _get_modele() -> WhisperModel:
    global _modele
    if _modele is None:
        # int8 sur CPU : rapide et léger sur un Mac à puce Apple
        _modele = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _modele


def charger_audio(chemin_audio: str) -> np.ndarray:
    """Lit le fichier (m4a, mp3, wav, webm...) et le convertit en 16 kHz mono, comme l'attend Whisper.

    On le fait nous-mêmes plutôt que de laisser faster-whisper ouvrir le fichier :
    ça évite l'erreur "open() got an unexpected keyword argument 'metadata_errors'"
    quand les versions de faster-whisper et de PyAV (av) ne correspondent pas.
    """
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    morceaux = []
    with av.open(chemin_audio) as conteneur:
        for frame in conteneur.decode(audio=0):
            for f in resampler.resample(frame):
                morceaux.append(f.to_ndarray())
        for f in resampler.resample(None):  # vide ce qui reste dans le resampler
            morceaux.append(f.to_ndarray())
    if not morceaux:
        raise ValueError("fichier audio vide")
    return np.concatenate(morceaux, axis=1).flatten().astype(np.float32) / 32768.0


def transcrire_audio(chemin_audio: str) -> dict:
    """Renvoie {"texte", "langue", "duree_audio_s", "duree_transcription_s"}."""
    debut = time.time()
    segments, info = _get_modele().transcribe(
        charger_audio(chemin_audio),
        language="fr",              # forcer le français évite les erreurs de détection
        initial_prompt=VOCABULAIRE,
        vad_filter=True,            # coupe les silences (début / fin d'enregistrement)
        beam_size=5,
    )
    texte = " ".join(s.text.strip() for s in segments).strip()
    return {
        "texte": texte,
        "langue": info.language,
        "duree_audio_s": round(info.duration, 1),
        "duree_transcription_s": round(time.time() - debut, 1),
    }


if __name__ == "__main__":
    resultat = transcrire_audio(sys.argv[1])
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
