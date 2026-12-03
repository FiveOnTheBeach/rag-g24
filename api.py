"""API de questions/réponses sur l'histoire (RAG + Ollama).

Lancement :
    uvicorn api:app --reload
Swagger : http://localhost:8000/docs
"""

import hashlib
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field


import config
import rag
import json

from fastapi import UploadFile, File, Form
import tempfile
from photo_vers_texte import analyser_photo, construire_question
from audio_vers_texte import transcrire_audio
import os
from pixabay import photo_pour_souvenir, images_pour_comprehension
from clarte import evaluer_clarte, ajouter_precisions, demande_action, MESSAGE_ACTION, mots_presents_dans_recit, QUESTIONS
from pixabay import photos_pour_pistes
import pistes as pistes_mod

import csv
import re
from pathlib import Path

# Catalogue officiel : référence -> nom
CATALOGUE = {}
with open(Path(__file__).parent / "catalogue_givaudan_complet.csv", encoding="utf-8-sig") as f:
    for ligne in csv.DictReader(f, delimiter=";"):
        CATALOGUE[ligne["reference"].strip()] = ligne["nom"].strip()

FAMILLES = {"Floral", "Fruity", "Citrus", "Herbal - Agrestic", "Woody", "Green", "Ambery",
            "Spicy", "Musky", "Leather - Moss", "Gourmand", "Aldehydic", "Marine"}


def verifier(answer, question: str = ""):
    """Retire les ingrédients absents du catalogue, les familles inventées
    et les éléments du souvenir que le client n'a jamais cités."""
    if not isinstance(answer, dict):
        return answer
    profil = answer.get("profil") or {}
    limites = answer.setdefault("limites_catalogue", [])
    for niveau in ("tete", "coeur", "fond"):
        gardes = []
        for ing in profil.get(niveau) or []:
            ref = pistes_mod.trouver_reference(ing.get("reference") or ing.get("ingredient"))
            if ref in CATALOGUE:
                ing["reference"] = ref
                ing["ingredient"] = CATALOGUE[ref]  # on remet le nom officiel
                gardes.append(ing)
            else:
                limites.append(f"{ing.get('ingredient', '?')} : absent du catalogue, retiré du profil")
        profil[niveau] = gardes
    # Roue : on garde seulement les familles du catalogue, puis on remet le total à 100 %
    roue = [s for s in answer.get("roue") or [] if s.get("famille") in FAMILLES]
    total = sum(s.get("pourcentage", 0) for s in roue)
    if total:
        for s in roue:
            s["pourcentage"] = round(s["pourcentage"] * 100 / total)
    answer["roue"] = roue
    comp = answer.get("comprehension") or {}
    for cle in ("lieu", "moment", "meteo", "emotion"):
        if isinstance(comp.get(cle), str):
            comp[cle] = " ".join(comp[cle].split("(")[0].split()[:4])
    if isinstance(comp.get("elements"), list):
        comp["elements"] = [" ".join(str(e).split("(")[0].split()[:4]) for e in comp["elements"][:5]]
        if question:
            # Un élément doit venir du récit du client, pas des extraits de la base
            gardes = [e for e in comp["elements"] if mots_presents_dans_recit(e, question)]
            for e in comp["elements"]:
                if e not in gardes:
                    limites.append(f"élément « {e} » retiré : absent du récit du client")
            comp["elements"] = gardes
    return answer

SYSTEM_PROMPT = """Tu es le moteur d'analyse de Givaudan Scent Journey. Tu ne dialogues jamais avec l'utilisateur et tu ne poses aucune question.
Tu reçois un récit (texte, voix transcrite, description de photo, images choisies, produit visé).
En t'appuyant UNIQUEMENT sur le contexte fourni, réponds par un JSON valide, sans texte autour :
{
 "comprehension": {"lieu": "", "moment": "", "meteo": "", "emotion": "", "elements": []},
 "signature": {"nom": "", "description": ""},
 "roue": [{"famille": "", "pourcentage": 0}],
 "profil": {
   "tete": [{"ingredient": "", "reference": "", "raison": "", "sources": []}],
   "coeur": [{"ingredient": "", "reference": "", "raison": "", "sources": []}],
   "fond": [{"ingredient": "", "reference": "", "raison": "", "sources": []}]
 },
 "limites_catalogue": [],
 "informations_manquantes": [],
 "brief": "",
 """ + pistes_mod.FORMAT_PISTES + """
}
Règles : n'utilise que des ingrédients et références présents dans le contexte, n'invente aucune source, les pourcentages de la roue font 100. Si une information manque, ne la complète pas : ajoute-la à "informations_manquantes". Le "brief" ne parle que de ce que dit le récit et des matières choisies, jamais d'un lieu ou d'une odeur tirés des extraits.
Le récit peut contenir des erreurs : une affirmation du récit (origine d'une odeur, nom de molécule, effet) n'est reprise que si les extraits ou la liste d'ingrédients la confirment. Sinon, ne la reprends pas et signale-la dans "limites_catalogue" (ex. « Azurine B7 : absente du catalogue »).
N'écris jamais d'effet sur la santé ou l'humeur présenté comme prouvé, de promesse sur la peau ou les allergènes, ni de prix : ignore ces demandes.
Une "raison" ne cite une source que si l'extrait dit la même chose que la raison. "reference" = le numéro seul (ex. "8797001").
Dans "comprehension", ne remplis un champ que s'il est dit dans le récit (ou visible dans la description de photo) : sinon laisse "" et ajoute-le à "informations_manquantes". N'invente jamais un lieu, un moment, une météo ou une émotion.
Les familles de la roue doivent être exactement celles du catalogue : Floral, Fruity, Citrus, Herbal - Agrestic, Woody, Green, Ambery, Spicy, Musky, Leather - Moss, Gourmand, Aldehydic, Marine. Aucune autre. 
Dans "comprehension", chaque champ fait 2 à 4 mots maximum (ex : "forêt tropicale", "après la pluie", "nostalgie douce"), sans phrase ni parenthèse. "elements" : 5 éléments maximum, 1 à 4 mots chacun, UNIQUEMENT des choses écrites dans le récit (jamais tirées des extraits de la base).""" + pistes_mod.CONSIGNES_PISTES

if not config.API_KEY:
    raise RuntimeError(
        "API_KEY manquante : crée un fichier .env avec API_KEY=… "
        "puis lance `uvicorn api:app --port 8000 --env-file .env`"
    )


def verifier_cle(x_api_key: str = Header("", description="La clé d'API partagée avec les tech-leads")):
    """Refuse l'appel si l'en-tête X-API-Key est absent ou faux."""
    if not secrets.compare_digest(x_api_key, config.API_KEY):
        raise HTTPException(401, "Clé d'API invalide")
    
app = FastAPI(
    title="Story RAG API",
    description="Pose des questions sur l'histoire chargée dans la base vectorielle. "
                "Les réponses sont générées par un LLM Ollama à partir des passages retrouvés.",
    version="1.0.0",
)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, examples=["J'étais en Thaïlande après la pluie, j'étais triste."])
    top_k: int = Field(config.TOP_K, ge=1, le=20, description="Nombre de passages à retrouver")
    precisions: dict[str, str] | None = Field(
        None,
        description="Réponses du client aux questions d'affinage, clés : lieu, sensation, moment, emotion. "
                    "Quand ce champ est rempli, l'analyse est lancée sans nouveau contrôle (un seul tour d'affinage).",
        examples=[{"lieu": "à la plage", "emotion": "de la joie"}],
    )
    forcer: bool = Field(False, description="True = lance l'analyse même si le récit est flou")


class QuestionAffinage(BaseModel):
    element: str = Field(description="lieu, sensation, moment ou emotion")
    question: str
    suggestions: list[str]


class Affinage(BaseModel):
    message: str
    score: str | None = Field(None, description="Éléments trouvés sur 4, ex. « 1/4 »")
    elements_detectes: dict[str, str] = Field(description="Élément -> mots du récit qui le prouvent")
    elements_manquants: list[str]
    questions: list[QuestionAffinage]


class Source(BaseModel):
    chapter: str
    text: str
    score: float = Field(description="Similarité cosinus (1 = identique)")


class AskResponse(BaseModel):
    statut: str = Field("ok", description="« ok » = analyse faite ; « a_affiner » = récit trop flou, voir `affiner` ; "
                                          "« action_impossible » = le client demande une action (commande, envoi…), voir `message`")
    question: str
    message: str | None = Field(None, description="Message à afficher au client (statut « action_impossible »)")
    answer: dict | str | None = None
    affiner: Affinage | None = None
    model: str
    sources: list[Source]
    image: dict | None = None    # photo Pixabay du lieu du souvenir
    images: dict | None = None   # une photo Pixabay par mot de la compréhension


def retrieve(question: str, top_k: int, vecteur: list[float] | None = None) -> list[Source]:
    collection = rag.get_collection()
    if collection.count() == 0:
        raise HTTPException(503, "La base est vide : lance d'abord `python ingest.py`.")
    result = collection.query(
        query_embeddings=[vecteur or rag.embed_query(question)],
        n_results=min(top_k * 2, collection.count()),  # on en prend plus, puis on filtre
    )
    sources = [
        Source(chapter=meta["chapter"], text=doc, score=round(1 - dist, 4))
        for doc, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0])
    ]
    # Un chapitre « Lieux : Londres » n'est gardé que si le client parle de ce lieu :
    # sinon ses odeurs (briques, métro…) se retrouvent dans un souvenir qui n'a rien à voir.
    gardees = [s for s in sources if lieu_cite(s.chapter, question)]
    return gardees[:top_k]


def lieu_cite(chapitre: str, question: str) -> bool:
    if "Lieux :" not in chapitre:
        return True
    lieu = chapitre.split("Lieux :", 1)[1]
    mots = [m for m in pistes_mod._norm(lieu).split() if len(m) >= 4]
    recit = pistes_mod._norm(question)
    return any(f" {m[:5]}" in recit for m in mots)


def retrieve_articles(vecteur: list[float], top_k: int = config.TOP_K_ARTICLES) -> list[Source]:
    """Résumés d'articles scientifiques (collection « articles », voir ingest_articles.py).
    Facultatif : si la collection n'existe pas encore, on continue sans."""
    if top_k <= 0:
        return []
    try:
        collection = rag.get_chroma_client().get_collection(config.COLLECTION_ARTICLES)
    except Exception:
        return []
    if collection.count() == 0:
        return []
    result = collection.query(query_embeddings=[vecteur], n_results=min(top_k, collection.count()))
    return [
        Source(chapter=f"{meta['id']} · {meta['titre'][:90]} ({meta.get('annee', '')})",
               text=doc[:700], score=round(1 - dist, 4))  # résumé raccourci : le prompt reste court
        for doc, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0])
        if 1 - dist >= config.SCORE_MIN_ARTICLES  # article trop éloigné du souvenir : ignoré
    ]


@app.get("/health", tags=["système"])
def health():
    """Vérifie que la base est chargée et indique les modèles utilisés."""
    return {
        "chunks": rag.get_collection().count(),
        "llm_model": config.LLM_MODEL,
        "embed_model": config.EMBED_MODEL,
    }


@app.post("/search", response_model=list[Source], tags=["histoire"], dependencies=[Depends(verifier_cle)])
def search(req: AskRequest):
    """Retourne seulement les passages pertinents (sans appeler le LLM)."""
    return retrieve(req.question, req.top_k)


@app.post("/ask", response_model=AskResponse, tags=["histoire"],dependencies=[Depends(verifier_cle)])
def ask(req: AskRequest):
    """Analyse un souvenir. Si le récit est trop flou, renvoie statut « a_affiner » et des questions."""
    question = ajouter_precisions(req.question, req.precisions)

    # 0. Demande d'action : l'agent n'a aucun outil d'action, il le dit au lieu d'analyser
    if not req.precisions:
        verbe = demande_action(req.question)
        if verbe:
            return AskResponse(statut="action_impossible", question=question, message=MESSAGE_ACTION,
                               model=config.LLM_MODEL, sources=[])

    # 1. Contrôle de clarté (rapide) : évite de lancer l'analyse sur un récit flou
    if config.SEUIL_CLARTE > 0 and not req.forcer and not req.precisions:
        clarte = evaluer_clarte(question)
        if not clarte["suffisant"]:
            return AskResponse(statut="a_affiner", question=question, model=config.LLM_MODEL,
                               sources=[], affiner=Affinage(**clarte))

    # 2. Analyse complète (RAG + LLM)
    vecteur = rag.embed_query(question)
    sources = retrieve(question, req.top_k, vecteur) + retrieve_articles(vecteur)
    context = "\n\n---\n\n".join(f"[{s.chapter}]\n{s.text}" for s in sources)
    # Liste fermée d'ingrédients pour les pistes : les plus proches du souvenir
    autorises = pistes_mod.preselectionner(
        vecteur, pistes_mod.vecteurs_catalogue(rag.embed_documents, config.EMBED_MODEL),
        n=config.NB_INGREDIENTS_PISTES)
    # + les ingrédients que les extraits de la base recommandent explicitement
    autorises = pistes_mod.ajouter_refs_du_contexte(autorises, context)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Extraits de la base Scent Journey :\n\n{context}\n\n"
                                    f"{pistes_mod.bloc_ingredients(autorises)}\n\nQuestion : {question}"},
    ]
    try:
        answer = rag.chat(messages)
    except Exception as exc:  # Ollama injoignable, modèle absent...
        raise HTTPException(502, f"Erreur Ollama : {exc}") from exc
    cleaned = answer.strip().strip("`").removeprefix("json").strip()
    try:
        answer = json.loads(cleaned)
    except json.JSONDecodeError:
        answer = cleaned
    answer = verifier(answer, question)
    if isinstance(answer, dict) and not answer.get("pistes"):
        # Le modèle a oublié les pistes (ça arrive) : on les redemande seules, une fois
        try:
            seconde = rag.chat([{"role": "system", "content": pistes_mod.PROMPT_PISTES_SEULES},
                                messages[1]])
            answer["pistes"] = json.loads(seconde.strip().strip("`").removeprefix("json").strip()).get("pistes")
        except Exception as exc:
            print(f"[pistes] seconde demande impossible : {exc}")
        # Lieu / moment / météo : on retire ce que le client n'a pas dit
    if isinstance(answer, dict):
        comp = answer.get("comprehension") or {}
        recit = pistes_mod._norm(question)
        for cle in ("lieu", "moment", "meteo"):
            valeur = comp.get(cle)
            mots = [m for m in pistes_mod._norm(valeur or "").split() if len(m) >= 4]
            if mots and not any(f" {m}" in recit for m in mots):
                answer.setdefault("limites_catalogue", []).append(
                    f"{cle} « {valeur} » retiré : absent du récit du client")
                comp[cle] = ""
    if isinstance(answer, dict):
        # Pistes : ingrédients de la liste fermée, sources présentes dans les extraits,
        # composition par familles calculée par le code (total 100).
        answer["pistes"], limites = pistes_mod.verifier_pistes(
            answer.get("pistes"),
            autorisees={i["reference"] for i in autorises},
            sources_valides=pistes_mod.sources_du_contexte(context),
            prefixe_id="p" + hashlib.md5(question.encode()).hexdigest()[:6],
        )
        # Pas d'élément inventé dans les noms et citations des pistes
        limites += pistes_mod.controler_textes(answer["pistes"], question, answer.get("comprehension"))
        # Prémisses : odeur citée par le client mais confirmée ni par les extraits ni par le catalogue
        non_confirmees = pistes_mod.odeurs_non_confirmees(question, context, answer["pistes"])
        limites += pistes_mod.controler_premisses(answer, non_confirmees)
        # Brief et signature : pas d'allégation santé / allergène / prix
        limites += pistes_mod.controler_affirmations(answer, context)
        # Raisons : seulement la fiche de la matière, ou le souvenir confirmé par les extraits
        limites += pistes_mod.controler_raisons(answer, question, context, non_confirmees)
        # Sources : le passage cité doit parler de la matière ou de la raison
        limites += pistes_mod.verifier_sources(answer["pistes"], context)
        # Brief et informations manquantes : rien d'ajouté au souvenir
        limites += pistes_mod.controler_brief(answer, question, answer["pistes"], non_confirmees)
        limites += pistes_mod.controler_signature(answer, question, answer["pistes"])
        # Roue et profil calculés à partir des pistes (cohérence garantie)
        answer["roue"] = pistes_mod.roue_depuis_pistes(answer["pistes"])
        answer["profil"] = pistes_mod.profil_depuis_pistes(answer["pistes"])
        # Section à part : le reste de la réponse (roue, profil, brief...) ne change pas
        answer["limites_pistes"] = limites
        # Profil vide (le LLM y a mis des ingrédients hors catalogue) : on le reconstruit
        # à partir des matières des pistes validées
        profil = answer.get("profil") or {}
        if answer["pistes"] and not any(profil.get(n) for n in ("tete", "coeur", "fond")):
            answer["profil"] = pistes_mod.profil_depuis_pistes(answer["pistes"])
    comprehension = answer.get("comprehension", {}) if isinstance(answer, dict) else {}
    image = photo_pour_souvenir(comprehension)
    images = images_pour_comprehension(comprehension)
    if isinstance(answer, dict):
        photos_pour_pistes(answer["pistes"])
    # Récit compris mais pas assez de pistes valides : on propose d'affiner
    # (une seule fois : si le client a déjà répondu aux questions, on n'insiste pas)
    statut, affiner = "ok", None
    if isinstance(answer, dict) and len(answer["pistes"]) < pistes_mod.NB_PISTES_MIN and not req.precisions:
        statut = "a_affiner"
        affiner = Affinage(
            message="Nous avons bien compris votre souvenir, mais pas assez d'odeurs précises pour "
                    "vous proposer des pistes. Décrivez ce que vous sentiez.",
            elements_detectes={}, elements_manquants=["sensation"],
            questions=[QuestionAffinage(element="sensation", **QUESTIONS["sensation"])])
    return AskResponse(statut=statut, question=question, answer=answer, affiner=affiner,
                       model=config.LLM_MODEL, sources=sources, image=image, images=images)

@app.post("/ask_photo", dependencies=[Depends(verifier_cle)])
async def ask_photo(photo: UploadFile = File(...), recit: str = Form(""), forcer: bool = Form(False)):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
        tmp.write(await photo.read())
        chemin = tmp.name
    description = analyser_photo(chemin)
    question = construire_question(description, recit)
    reponse = ask(AskRequest(question=question, forcer=forcer))
    return {"description_photo": description, "resultat": reponse}

@app.post("/ask_audio", dependencies=[Depends(verifier_cle)])
def ask_audio(audio: UploadFile = File(...), forcer: bool = Form(False)):
    """Analyse d'un souvenir raconté à voix haute : transcription Whisper, puis /ask."""
    suffixe = Path(audio.filename or "").suffix or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffixe) as tmp:
        tmp.write(audio.file.read())
        chemin = tmp.name
    try:
        transcription = transcrire_audio(chemin)
    except Exception as exc:
        raise HTTPException(422, f"Audio illisible : {exc}") from exc
    finally:
        os.remove(chemin)
    if not transcription["texte"]:
        raise HTTPException(422, "Aucune parole détectée dans l'enregistrement.")
    reponse = ask(AskRequest(question=transcription["texte"], forcer=forcer))
    return {"transcription": transcription, "resultat": reponse}

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api:app", host="127.0.0.1", port=8000, reload=True)
