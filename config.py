"""Configuration partagée par les scripts (surcharge possible via variables d'environnement)."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Ollama
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "ministral-3:8b")
# Taille de la mémoire de travail du LLM (consigne + extraits + réponse), en tokens.
# Ollama met 4096 par défaut : trop peu depuis l'ajout des pistes (la réponse était coupée).
NUM_CTX = int(os.getenv("NUM_CTX", "16384"))
VISION_MODEL = os.getenv("VISION_MODEL", "qwen2.5vl:3b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")

# Base vectorielle (ChromaDB persistante sur disque)
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", BASE_DIR / "chroma_db"))
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "story")

# Source et découpage
STORY_PATH = Path(os.getenv("STORY_PATH", BASE_DIR / "base_scent_journey.txt"))
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))  # en caractères
CHUNK_OVERLAP_PARAGRAPHS = int(os.getenv("CHUNK_OVERLAP_PARAGRAPHS", "1"))
API_KEY = os.getenv("API_KEY", "") 

# Recherche
TOP_K = int(os.getenv("TOP_K", "4"))

# Articles scientifiques (ingest_articles.py) : collection séparée, facultative.
COLLECTION_ARTICLES = os.getenv("COLLECTION_ARTICLES", "articles")
TOP_K_ARTICLES = int(os.getenv("TOP_K_ARTICLES", "1"))  # 0 = ne pas les utiliser
SCORE_MIN_ARTICLES = float(os.getenv("SCORE_MIN_ARTICLES", "0.52"))  # article sous ce score : ignoré

# Pistes : nombre d'ingrédients du catalogue proposés au LLM (liste fermée)
NB_INGREDIENTS_PISTES = int(os.getenv("NB_INGREDIENTS_PISTES", "20"))  # + 1 par famille manquante

# Contrôle de clarté (clarte.py) : nombre minimum d'éléments (lieu, sensation,
# moment, émotion) à trouver dans le récit avant de lancer l'analyse. 0 = désactivé.
SEUIL_CLARTE = int(os.getenv("SEUIL_CLARTE", "2"))
