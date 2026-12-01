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


def _chat_une_fois(messages, temperature, num_predict, repeat_penalty=None) -> str:
    options = {"temperature": temperature, "num_ctx": config.NUM_CTX}
    if num_predict:
        options["num_predict"] = num_predict  # limite la longueur de la réponse
    if repeat_penalty:
        options["repeat_penalty"] = repeat_penalty
    response = _ollama.chat(
        model=config.LLM_MODEL,
        messages=messages,
        format="json",
        options=options,
    )
    return response["message"]["content"]


def chat(messages: list[dict], temperature: float = 0.2, num_predict: int | None = None) -> str:
    """Appel au LLM, avec une 2e tentative si le modèle part en boucle.

    Ollama coupe la génération quand le modèle répète le même morceau
    (« token repeat limit reached ») : on relance alors une fois, un peu moins
    déterministe et avec une pénalité de répétition, pour sortir de la boucle."""
    try:
        return _chat_une_fois(messages, temperature, num_predict)
    except Exception as exc:
        if "repeat" not in str(exc).lower():
            raise
        print(f"[llm] boucle de répétition, nouvel essai : {exc}")
        return _chat_une_fois(messages, max(temperature, 0.5), num_predict, repeat_penalty=1.15)
