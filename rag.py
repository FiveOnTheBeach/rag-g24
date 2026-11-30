"""Briques communes : client Ollama, collection Chroma, embeddings."""

from __future__ import annotations

import chromadb
import ollama

import config

_ollama = ollama.Client(host=config.OLLAMA_HOST)


def get_chroma_client() -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=str(config.CHROMA_DIR))


def get_collection(client: chromadb.ClientAPI | None = None):
    client = client or get_chroma_client()
    # Distance cosinus : adaptée aux embeddings de texte
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embed_model": config.EMBED_MODEL},
    )


def embed(texts: list[str], prefix: str = "") -> list[list[float]]:
    """Calcule les embeddings via Ollama.

    `prefix` sert aux modèles qui distinguent requête et document
    (ex. nomic-embed-text : "search_query: " / "search_document: ").
    """
    inputs = [prefix + t for t in texts]
    return _ollama.embed(model=config.EMBED_MODEL, input=inputs)["embeddings"]


def _uses_nomic_prefixes() -> bool:
    return "nomic" in config.EMBED_MODEL


def embed_documents(texts: list[str]) -> list[list[float]]:
    return embed(texts, "search_document: " if _uses_nomic_prefixes() else "")


def embed_query(text: str) -> list[float]:
    return embed([text], "search_query: " if _uses_nomic_prefixes() else "")[0]


def chat(messages: list[dict], temperature: float = 0.2, num_predict: int | None = None) -> str:
    options = {"temperature": temperature}
    if num_predict:
        options["num_predict"] = num_predict  # limite la longueur de la réponse
    response = _ollama.chat(
        model=config.LLM_MODEL,
        messages=messages,
        format="json",
        options=options,
    )
    return response["message"]["content"]
