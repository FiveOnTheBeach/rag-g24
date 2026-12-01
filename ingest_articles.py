"""Charge le corpus d'articles scientifiques (collecte_corpus.py) dans ChromaDB.

Une collection à part (« articles »), à côté de la base Scent Journey :
un morceau par article = titre + résumé, avec son identifiant ART0001…
que le LLM peut citer dans les pistes.

Usage :
    python collecte_corpus.py --email ton.adresse@gmail.com   # crée corpus/articles.jsonl
    python ingest_articles.py                                  # ou : python ingest_articles.py autre.jsonl
"""

import json
import sys
from pathlib import Path

import config
import rag

LOT = 32  # articles envoyés ensemble au modèle d'embeddings


def main() -> None:
    chemin = Path(sys.argv[1]) if len(sys.argv) > 1 else config.BASE_DIR / "corpus" / "articles.jsonl"
    articles = [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(f"{len(articles)} articles lus dans {chemin}")

    client = rag.get_chroma_client()
    try:
        client.delete_collection(config.COLLECTION_ARTICLES)  # repart de zéro
    except Exception:
        pass
    collection = client.create_collection(
        name=config.COLLECTION_ARTICLES,
        metadata={"hnsw:space": "cosine", "embed_model": config.EMBED_MODEL},
    )

    for debut in range(0, len(articles), LOT):
        lot = articles[debut:debut + LOT]
        # L'identifiant est écrit dans le texte : le LLM le voit et peut le citer
        documents = [f"[{a['id']}] {a['titre']}\n{a['resume']}" for a in lot]
        metadatas = [{
            "id": a["id"], "titre": a["titre"], "annee": a.get("annee") or 0,
            "revue": a.get("revue") or "", "doi": a.get("doi") or "",
            "url": a.get("url") or "", "themes": ", ".join(a.get("themes") or []),
        } for a in lot]
        collection.add(ids=[a["id"] for a in lot], documents=documents, metadatas=metadatas,
                       embeddings=rag.embed_documents(documents))
        print(f"  {min(debut + LOT, len(articles))}/{len(articles)}")

    print(f"OK : {collection.count()} articles dans la collection '{config.COLLECTION_ARTICLES}'")


if __name__ == "__main__":
    main()
