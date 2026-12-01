# Livrable Data/IA · groupe G24

Givaudan AI Innovation Challenge 2026 · **Givaudan Scent Journey** : du souvenir au profil olfactif.
Document de synthèse de la brique Data/IA. Chaque chiffre renvoie à un fichier du dépôt.


**Sommaire.** [Mise à jour du 30/11](#mise-à-jour-du-30112026--mode-vocal-illustrations-et-contrôle-de-clarté) · [0. Présentation](#0-présentation) · [1. Données](#1-données) · [2. Pipeline](#2-pipeline) · [3. Modèle](#3-modèle) · [4. Métriques](#4-métriques--évaluation-sur-les-7-dimensions) · [5. API](#5-api) · [6. Intégration Tech](#6-intégration-tech) · [7. Comparaison V1 / V2](#7-comparaison-v1--v2) · [8. Limites](#8-limites) · [9. Biais](#9-biais) · [10. Reproduire les résultats](#10-reproduire-les-résultats) · [11. Récapitulatif](#11-tableau-récapitulatif-des-livrables)

```mermaid
flowchart LR
    A["Souvenir texte"] --> K
    B["Photo + récit"] --> V["qwen2.5vl:7b<br/>description de la photo"] --> K
    W["Souvenir à voix haute"] --> T["faster-whisper small<br/>transcription"] --> K
    K{"clarte.py<br/>2 éléments sur 4 ?"} -->|non| Q["Questions pour affiner<br/>lieu, sensation, moment, émotion"]
    Q -.->|réponses du client| C
    K -->|oui| C["bge-m3<br/>recherche des 4 passages"]
    C --> D[("ChromaDB<br/>384 morceaux")]
    D --> E["ministral-3:8b<br/>analyse JSON"]
    E --> F["verifier()<br/>contrôle par le catalogue"]
    F --> G["Signature, roue, profil, brief"]
    F --> P["Pixabay<br/>une photo par mot de la compréhension"]
```


## Mise à jour du 01/12/2026 : 3 pistes de parfum dans chaque réponse

La réponse de `/ask`, `/ask_photo` et `/ask_audio` contient maintenant `answer.pistes` : 2 à 3 pistes de parfum pour le même souvenir, au format de l'écran « Nos parfumeurs ont imaginé trois pistes » (`web/src/mocks/pistes.ts` dans hackathon-app).

| Ajout | Fichier | Ce que ça fait |
|---|---|---|
| **Pistes** | [pistes.py](pistes.py), [api.py](api.py) | Le LLM propose 3 pistes dans le même appel que le reste de l'analyse (pas d'appel en plus). |
| **Liste fermée d'ingrédients** | [pistes.py](pistes.py) (`preselectionner`) | Les 30 ingrédients du catalogue les plus proches du souvenir (bge-m3), avec au moins 2 par famille présente. Le LLM ne peut choisir que dans cette liste ; tout autre ingrédient est retiré et signalé dans `limites_catalogue`. |
| **Pourcentages calculés** | [pistes.py](pistes.py) (`composer`) | La composition par familles ne vient pas du LLM : elle est calculée à partir des matières et de leur rôle (dominante 3, secondaire 2, touche 1), arrondie à 5 %, total toujours 100. |
| **Sources contrôlées** | [pistes.py](pistes.py) (`verifier_pistes`) | Une source citée (S001…, ART0001…) est gardée seulement si elle figure dans les extraits fournis au LLM. |
| **Articles scientifiques** | [collecte_corpus.py](collecte_corpus.py), [ingest_articles.py](ingest_articles.py) | ~1000 résumés d'articles (OpenAlex, Europe PMC) dans une collection ChromaDB à part. Facultatif : sans elle, l'API fonctionne comme avant. |
| **Photo par piste** | [pixabay.py](pixabay.py) (`photos_pour_pistes`) | Une photo Pixabay par piste, à partir de son `mot_image`. |
| **Tests** | [tests/test_pistes.py](tests/test_pistes.py) | 10 tests sans Ollama : total 100, ingrédient inventé retiré, source inventée retirée, une seule dominante, 3 pistes au plus. |

Format d'une piste :

```json
{
  "id": "p3f9a1c-A", "lettre": "A",
  "nom": "Pluie de jade",
  "citation": "Une ouverture très aérienne, au plus près de l'air juste après l'averse.",
  "composition": [{"famille": "Green", "pourcentage": 50}, {"famille": "Marine", "pourcentage": 30}, {"famille": "Floral", "pourcentage": 20}],
  "matieres": ["Anther", "Ultrazur™", "Jasmone Cis"],
  "detail_matieres": [{"reference": "…", "nom": "Anther", "famille": "Green", "niveau": "tete", "role": "dominante", "raison": "…", "sources": ["S036"], "url_fiche": "…"}],
  "mot_image": "pluie sur vitre",
  "photo": {"url_image": "…", "credit": "Photo : … sur Pixabay"}
}
```

`niveau` (tête, cœur, fond) est une approximation tirée de `tenacite_sec` (faible = tête, moyenne = cœur, bonne = fond) : le catalogue n'a pas de colonne dédiée. `photo` peut valoir `null`. Les familles peuvent être n'importe laquelle des 13 du catalogue : côté appli, `COULEURS_FAMILLES` n'en couvre que 8.

Mise en route :

```bash
python collecte_corpus.py --email ton.adresse@gmail.com   # ~1000 articles dans corpus/
python ingest_articles.py                                  # collection « articles »
python -m pytest tests/ -q
```

Le premier appel de `/ask` calcule les vecteurs des 157 ingrédients (quelques secondes, une seule fois, gardés dans `cache/catalogue_vecteurs.json`).

**À mesurer :** la réponse est plus longue (3 pistes en plus), donc l'analyse sera plus lente que les 57,7 s actuelles. Si elle dépasse 120 s, passer `TOP_K_ARTICLES` à 0 ou utiliser ministral-3:3b.


## Mise à jour du 30/11/2026 : mode vocal, illustrations et contrôle de clarté

Ce qui a été ajouté après le rendu du 13/11. Le détail est repris dans les sections 2 à 11.

| Ajout | Fichier | Ce que ça fait |
|---|---|---|
| **Route `POST /ask_audio`** | [api.py](api.py) | Le client raconte son souvenir à voix haute. L'audio est transcrit, puis analysé exactement comme un souvenir texte (`/ask`). Réponse : `{transcription, resultat}`. |
| **Transcription locale** | [audio_vers_texte.py](audio_vers_texte.py) | faster-whisper (modèle `small`) en français, sur le Mac, sans API externe. Lit m4a, mp3, wav, webm et mp4. Vocabulaire du parfum donné à Whisper (Marrakech, safran, vétiver…). |
| **Illustrations Pixabay** | [pixabay.py](pixabay.py) | Une photo pour chaque mot de la compréhension : lieu, moment, météo, émotion et chaque élément. Nouveaux champs `image` et `images` dans la réponse de `/ask`, `/ask_photo` et `/ask_audio`. |
| **Éléments sur 4 mots** | [api.py](api.py) (`verifier()`, `SYSTEM_PROMPT`) | Les éléments de la compréhension passent de 3 à 4 mots au plus : « thé à la menthe » n'est plus coupé en « thé à la ». |
| **Clé Pixabay** | `.env` | Nouvelle variable `PIXABAY_API_KEY` (jamais commitée). |
| **Dépendances** | [requirements.txt](requirements.txt) | `faster-whisper`, `certifi`. |
| **Contrôle de clarté** | [clarte.py](clarte.py), [api.py](api.py) | Avant l'analyse, vérifie que le souvenir contient au moins 2 des 4 éléments : lieu, sensation, moment, émotion. Sinon, l'analyse n'est pas lancée : l'API renvoie `"statut": "a_affiner"`, un message « affinez votre pensée » et une question par élément manquant. Objectif : ne plus inventer de lieu ou d'émotion sur un récit flou (cas C08). |
| **Tests sans Ollama** | [tests/test_clarte.py](tests/test_clarte.py) | 6 tests du contrôle de clarté avec un LLM simulé : `python -m pytest tests/ -q`. |

**Premier essai vocal** ([docs/exemples/souvenir_marrakech.m4a](docs/exemples/souvenir_marrakech.m4a), 6,8 s) : transcription en 3,0 à 3,6 s, une erreur sans effet (« j'ai su aller »), profil complet de 6 ingrédients du catalogue tirés des passages sur le Maroc. Photos : justes pour le lieu et les 5 éléments, sans rapport pour le moment, la météo et l'émotion. Exemple complet en section 4.

**Problèmes rencontrés et corrigés :**

- **Lecture audio :** erreur `open() got an unexpected keyword argument 'metadata_errors'`, due à une incompatibilité entre faster-whisper et PyAV 15. Corrigé : le décodage est fait dans `audio_vers_texte.py`.
- **Pexels :** la création de nouvelles clés d'API était suspendue. Remplacé par Pixabay (clé gratuite et immédiate).
- **Certificats HTTPS :** `CERTIFICATE_VERIFY_FAILED` avec le Python de python.org sur Mac. Corrigé avec `certifi`.
- **Connexion 4G :** les 8 recherches Pixabay lancées en même temps échouaient (délai dépassé). Corrigé : 3 recherches à la fois, délai de 10 s, une 2e tentative, budget total de 15 s.

**Reste à faire :** mesurer le contrôle de clarté sur les 29 cas (`eval_2.py` le prend déjà en compte) et l'intégrer dans l'application web ; évaluer le mode vocal sur plusieurs cas (WER, robustesse audio contre texte, latence), vérifier que les photos des mots abstraits ont du sens, et intégrer `/ask_audio` et les photos dans l'application web.

## 0. Présentation

**Le prototype.** Un client raconte un souvenir, en texte (« J'étais en Thaïlande après la pluie, j'étais triste »), avec une photo ou à voix haute. Le moteur :

1. vérifie que le souvenir est assez précis (lieu, sensation, moment, émotion) ; sinon, il pose des questions pour l'affiner au lieu d'inventer ;
2. comprend le souvenir : lieu, moment, météo, émotion, éléments présents ;
3. retrouve dans une base de connaissances scientifique les passages qui relient ces éléments à des odeurs ;
4. propose une **signature olfactive** (nom et description) ;
5. construit une **roue des familles olfactives** (pourcentages qui totalisent 100) ;
6. compose un **profil tête / cœur / fond**, uniquement avec des ingrédients du catalogue Givaudan, chacun justifié par des sources ;
7. rédige un **brief** pour le parfumeur, avec les limites du catalogue et les informations manquantes ;
8. illustre la compréhension : une **photo Pixabay** pour le lieu, le moment, la météo, l'émotion et chaque élément du souvenir.



**Vocabulaire.** Chaque terme a un seul sens dans ce document.

| Terme | Sens |
|---|---|
| Souvenir | Le texte du client (route `/ask`), une photo avec un récit facultatif (route `/ask_photo`), ou un enregistrement vocal (route `/ask_audio`). |
| Transcription | Le texte tiré d'un enregistrement vocal par Whisper, envoyé ensuite au moteur comme un souvenir texte. |
| Illustration | Une photo Pixabay associée à un mot de la compréhension (champs `image` et `images`, section 5). |
| Base de connaissances | [base_scent_journey.txt](base_scent_journey.txt) : 63 chapitres sur les liens entre odeurs, émotions, lieux et souvenirs. |
| Morceau | Un extrait de la base, d'environ 800 caractères, indexé dans ChromaDB. |
| Catalogue | [catalogue_givaudan_complet.csv](catalogue_givaudan_complet.csv) : 157 ingrédients Givaudan (molécules et spécialités), pas des parfums finis. |
| Famille | L'une des 13 familles olfactives du catalogue (colonne `famille_olfactive`) : Floral, Fruity, Citrus, Herbal - Agrestic, Woody, Green, Ambery, Spicy, Musky, Leather - Moss, Gourmand, Aldehydic, Marine. |
| Source | Un identifiant `S001` à `S294` qui renvoie à une publication citée dans la base. |
| Analyse | L'objet JSON renvoyé dans le champ `answer` (section 5). |
| Affinage | Quand le souvenir est trop flou : l'API renvoie des questions sur les éléments manquants au lieu de l'analyse (`statut` = `"a_affiner"`, section 5). |
| Ingrédient inventé | Un ingrédient proposé par le LLM dont la référence n'existe pas dans le catalogue. Il est retiré par `verifier()`. |

**Équipe Data/IA.**

| Membre | Travail visible dans l'historique Git |
|---|---|
| Quentin Danel | Propriétaire du dépôt. Benchmark des LLM ([bench.py](bench.py), [benchmark_llm.pdf](benchmark_llm.pdf)), prompt système, choix des modèles (LLM, vision), base de connaissances, format court de la compréhension (commit `4572fa5`). |
| Emma Auspitz | Analyse de photo (route `/ask_photo`, [photo_vers_texte.py](photo_vers_texte.py)), réponse JSON du LLM, clé d'API, évaluation sur les 7 dimensions ([eval_2.py](evaluation_LLM/ask_photo/eval_2.py), [cas_test_2.json](evaluation_LLM/ask_photo/cas_test_2.json), [evaluation_LLM/](evaluation_LLM/)), tunnel ngrok, documentation. Mise à jour du 30/11 : mode vocal (route `/ask_audio`, [audio_vers_texte.py](audio_vers_texte.py)) et illustrations Pixabay ([pixabay.py](pixabay.py)). |

Le premier commit (`9b13d30`) est le modèle de RAG fourni par le cours (FastAPI + ChromaDB + Ollama), que l'équipe a adapté.

**Date.** 13/11/2026 (rendu final). Mise à jour le 30/11/2026 : mode vocal, illustrations Pixabay et contrôle de clarté (sections 2, 3, 5, 6, 8, 9 et 10).

**Version.** Branche `main` du dépôt [FiveOnTheBeach/rag-g24](https://github.com/FiveOnTheBeach/rag-g24). Dernier commit au moment de la rédaction : `1c0681e` (12/11/2026).

## 1. Données

**Sources.**

| Jeu | Fichier | Contenu | Origine |
|---|---|---|---|
| Base de connaissances | [base_scent_journey.txt](base_scent_journey.txt) | 63 chapitres, ~22 000 mots, 294 sources citées (S001 à S294) | Rédigée par l'équipe à partir de publications scientifiques et de sources industrielles (ex. Arshamian et al. 2022, S029 ; Herz, S191) |
| Catalogue Givaudan | [catalogue_givaudan_complet.csv](catalogue_givaudan_complet.csv) | 157 ingrédients, 33 colonnes (séparateur `;`) | Bibliothèque de molécules de givaudan.com, relevée en novembre 2026 (colonne `source`) |
| Photos de test | [evaluation_LLM/ask_photo/photo_test/](evaluation_LLM/ask_photo/photo_test/) | 6 photos (plage, forêt, temple, cuisine, marché d'épices, rue sous la pluie) | Photos libres de droits, sans personne reconnaissable |
| Illustrations | API Pixabay ([pixabay.py](pixabay.py)) | Une photo par mot de la compréhension, cherchée au moment de l'analyse | Banque d'images libres de droits Pixabay (licence Pixabay), crédit du photographe à afficher |

**Contenu de la base de connaissances.**

| Chapitres | Thème |
|---|---|
| 1 | Mode d'emploi de la base et méthode « récit → profil olfactif » |
| 2 à 6, 35, 48 | Science : mémoire, émotion, cerveau, universalité et culture |
| 7 à 12, 18, 19, 36, 42, 43, 47 | Lieux, nature et saisons (pluie, mer, forêt, Thaïlande, Japon, hiver…) |
| 13 à 17, 39 à 41, 46, 49 | Émotions (tristesse, peur, calme, joie, réconfort, trauma, dégoût…) |
| 20 à 24, 32, 37, 38, 45 | Souvenirs, objets et relations (vieux livres, maison, Noël, encens, proches…) |
| 25 à 27, 33, 34, 44 | Correspondances (couleurs, musique), langage des odeurs, perte d'odorat, marketing olfactif |
| 28 à 31 | Industrie (Givaudan, IFF, Firmenich, secteur) |
| 50 | Exemple complet : « J'étais en Thaïlande après la pluie, j'étais triste » |
| 51 à 63 | Le catalogue Givaudan, une famille par chapitre |

**Catalogue : répartition par famille.**

| Famille | Ingrédients | Famille | Ingrédients |
|---|---|---|---|
| Floral | 54 | Spicy | 6 |
| Citrus | 18 | Leather - Moss | 5 |
| Fruity | 18 | Musky | 5 |
| Herbal - Agrestic | 12 | Gourmand | 4 |
| Woody | 12 | Aldehydic | 3 |
| Green | 11 | Marine | 2 |
| Ambery | 7 | **Total** | **157** |

**Catalogue : qualité des colonnes.**

| Colonne | Remplie | Utilisée par |
|---|---|---|
| `reference`, `nom`, `famille_olfactive` | 100 % | `verifier()` : contrôle des ingrédients et des familles |
| `notes_olfactives`, `description` | 100 % | La base (chapitres 51 à 63), donc la recherche |
| `impact_olfactif` | 83 % | — |
| `biodegradabilite` | 84 % | — |
| `dilution` | 9 % | — |

« Remplie » = valeur différente de « Non renseigné ». 96 descriptions sur 157 sont tronquées sur le site source (colonne `description_tronquee`).

**Catalogue : répartition par famille (visualisation).**

```mermaid
pie showData
    "Floral" : 54
    "Citrus" : 18
    "Fruity" : 18
    "Herbal - Agrestic" : 12
    "Woody" : 12
    "Green" : 11
    "Ambery" : 7
    "Spicy" : 6
    "Leather - Moss" : 5
    "Musky" : 5
    "Gourmand" : 4
    "Aldehydic" : 3
    "Marine" : 2
```

**Préparation et nettoyage.**

| Étape | Où | Ce qui est fait |
|---|---|---|
| Relevé du catalogue | [catalogue_givaudan_complet.csv](catalogue_givaudan_complet.csv) | Une ligne par ingrédient, séparateur `;`. Valeurs absentes notées « Non renseigné ». Descriptions coupées sur le site signalées dans `description_tronquee`. |
| Rédaction de la base | [base_scent_journey.txt](base_scent_journey.txt) | Chaque association odeur → ressenti suit le même gabarit (odeur, molécules, ressentis, contexte, sources, ingrédients Givaudan proposés, limite du catalogue). Les chapitres 51 à 63 reprennent le catalogue famille par famille, pour que la recherche le retrouve. |
| Découpage | [ingest.py](ingest.py) | Paragraphes séparés par ligne vide, détection des titres de chapitre, regroupement en morceaux de ~800 caractères avec 1 paragraphe de chevauchement. |
| Indexation | [ingest.py](ingest.py), [rag.py](rag.py) | Le titre du chapitre est ajouté au texte avant le calcul du vecteur, pour aider la recherche. Distance cosinus dans ChromaDB. |

**Solution de repli si les données sont indisponibles.**

- **Site Givaudan inaccessible :** le catalogue et la base sont versionnés dans le dépôt. Le service n'appelle jamais givaudan.com.
- **Ollama arrêté ou modèle absent :** l'API renvoie une erreur 502 explicite. L'application web repasse sur `AI_PROVIDER=mock` (réponses fictives au même format).
- **Mac trop lent ou mémoire insuffisante :** ministral-3:3b sert de modèle de repli (~6 Go de RAM au lieu de ~10 Go, section 3).
- **Pixabay injoignable, clé absente ou quota dépassé :** les champs `image` et `images` valent `null` ; l'analyse du souvenir est renvoyée normalement. Les recherches s'arrêtent au bout de 15 s au total.
- **Modèle Whisper absent :** il se télécharge automatiquement au premier appel de `/ask_audio` (~500 Mo pour `small`, une seule fois) ; ensuite la transcription fonctionne hors ligne.
- **Base vectorielle vide :** l'API renvoie 503 ; `python ingest.py` la reconstruit en quelques minutes à partir du fichier texte.

**Preuves.** [catalogue_givaudan_complet.csv](catalogue_givaudan_complet.csv) (colonnes `source` et `url_fiche` : une fiche givaudan.com par ingrédient), [base_scent_journey.txt](base_scent_journey.txt) (chapitre 1 : méthode et règles d'usage). Aucune donnée personnelle dans les deux fichiers.

## 2. Pipeline

| Étape | Script | Ce qu'il fait |
|---|---|---|
| Configuration | [config.py](config.py) | Modèles, chemins, découpage, `TOP_K`, clé d'API. Chaque valeur se surcharge par variable d'environnement. |
| Indexation | [ingest.py](ingest.py) | Découpe la base en chapitres puis en morceaux de ~800 caractères (1 paragraphe de chevauchement), calcule les vecteurs bge-m3, les range dans ChromaDB (`chroma_db/`). Résultat : **288 morceaux** (route `/health`). |
| Contrôle | [list.py](list.py) | Liste les morceaux indexés, par chapitre (`--full` pour le texte complet). |
| Remise à zéro | [clean.py](clean.py) | Supprime la collection avant une réindexation complète. |
| Service | [api.py](api.py) | API FastAPI : recherche, appel du LLM, vérification par le catalogue (section 5). |
| Photo | [photo_vers_texte.py](photo_vers_texte.py) | Décrit une photo avec un modèle de vision, puis construit le texte envoyé au RAG. |
| Voix | [audio_vers_texte.py](audio_vers_texte.py) | Convertit l'enregistrement (m4a, mp3, wav, webm, mp4) en 16 kHz mono, puis le transcrit en français avec faster-whisper. Un vocabulaire du parfum (Marrakech, safran, vétiver, ylang-ylang…) est donné à Whisper pour qu'il reconnaisse mieux ces mots. |
| Illustrations | [pixabay.py](pixabay.py) | Cherche une photo Pixabay par mot de la compréhension, 3 recherches à la fois, avec un budget de 15 s et un cache de 24 h. Si un groupe de mots ne donne rien, il est raccourci par la fin (« épices torréfiées » → « épices »). |
| Clarté | [clarte.py](clarte.py) | Avant l'analyse, vérifie que le récit (texte, transcription ou description de photo) contient au moins 2 des 4 éléments : lieu, sensation, moment, émotion. Sinon, renvoie des questions pour l'affiner. Test seul : `python clarte.py "mon souvenir"`. |
| Tests | [tests/test_clarte.py](tests/test_clarte.py) | Tests du contrôle de clarté, sans Ollama (LLM simulé) : `python -m pytest tests/ -q`. |
| Benchmark | [bench.py](bench.py) | Compare plusieurs LLM sur les mêmes questions et les mêmes passages (section 3). |
| Évaluation | [eval_2.py](evaluation_LLM/ask_photo/eval_2.py) | Évalue `/ask` et `/ask_photo` sur 7 dimensions (section 4). Première version, pour `/ask` seul : [evaluation_LLM/ask/eval.py](evaluation_LLM/ask/eval.py). |

**Installation et lancement** (macOS, depuis la racine du dépôt) :

```bash
# Modèles locaux
brew install ollama && brew services start ollama
ollama pull ministral-3:8b && ollama pull bge-m3 && ollama pull qwen2.5vl:7b

# Environnement Python
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Base vectorielle
python ingest.py

# Clés (jamais commitées : .env est dans .gitignore)
python -c "import secrets; print(secrets.token_hex(16))"   # copier la valeur dans .env : API_KEY=…
# Clé Pixabay gratuite (pixabay.com/api/docs, une fois connecté) : PIXABAY_API_KEY=…

# Vérifier la voix, les illustrations et le contrôle de clarté, sans lancer l'API
python audio_vers_texte.py souvenir.m4a      # le 1er lancement télécharge le modèle Whisper
python pixabay.py                            # une photo par mot d'un souvenir d'exemple
python clarte.py "C'était quelque part, il faisait doux."   # attendu : "suffisant": false

# Service (python -m garantit que c'est le Python du venv qui tourne)
python -m uvicorn api:app --port 8000 --env-file .env
```

## 3. Modèle

**Principe : RAG local, sans entraînement.**

- **Recherche :** bge-m3 (via Ollama) compare le souvenir aux 288 morceaux de la base. Les 4 plus proches (`TOP_K`) sont envoyés au LLM.
- **Rédaction :** ministral-3:8b (via Ollama) produit l'analyse en JSON (`format="json"`, température 0,2), en s'appuyant **uniquement** sur les passages fournis.
- **Voix :** faster-whisper (modèle `small`, int8 sur le processeur du Mac) transcrit l'enregistrement en français, en coupant les silences. La transcription est ensuite traitée exactement comme un souvenir texte. Modèle choisi via `WHISPER_MODEL` (`base` plus rapide, `medium` plus précis).
- **Illustrations :** l'API Pixabay (gratuite, ~100 requêtes par minute) renvoie une photo pour chaque mot de la compréhension. Pexels a été écarté : la création de nouvelles clés y était suspendue le 30/11/2026.
- **Vision :** qwen2.5vl:7b décrit la photo (lieu, moment, météo, éléments visibles, ambiance, odeurs probables). Cette description devient le texte envoyé au RAG.
- **Local :** tout tourne sur le Mac de l'équipe, sans API externe. Aucune donnée ne quitte la machine, sauf par le tunnel ngrok (section 5) et les mots de la compréhension envoyés à Pixabay pour chercher les photos (jamais le récit ni l'audio).

**Garde-fous.**

1. **Contrôle de clarté** ([clarte.py](clarte.py)), avant l'analyse. Constat : sur un récit flou (cas C08 « C'était quelque part, il faisait doux »), le LLM inventait le lieu, le moment ou l'émotion. Désormais :
   - un appel court au LLM (température 0) repère 4 éléments : **lieu**, **sensation** (odeur, météo, matière, aliment…), **moment**, **émotion** ;
   - pour chacun, le LLM doit recopier les mots exacts du récit ; si ces mots n'y sont pas (accents et accords tolérés), l'élément compte comme absent. Le contrôle ne peut donc pas deviner à son tour ;
   - un élément vague (« quelque part », « un jour », « c'était bien ») compte comme absent ;
   - si moins de `SEUIL_CLARTE` éléments sont trouvés (2 par défaut, `0` = désactivé, dans [config.py](config.py)), l'analyse n'est pas lancée : l'API renvoie un message « affinez votre pensée » et une question par élément manquant (section 5) ;
   - un seul tour d'affinage : quand le client a répondu, l'analyse est lancée ;
   - le contrôle s'applique aux trois routes : texte, photo (sur la description) et voix (sur la transcription) ;
   - si Ollama ne répond pas au contrôle, l'analyse est lancée quand même : le contrôle ne bloque jamais le service.
2. **Prompt système** ([api.py](api.py), `SYSTEM_PROMPT`) : le moteur ne dialogue jamais, n'utilise que les ingrédients et les sources du contexte, et suit un format JSON imposé. Un champ de `comprehension` absent du récit reste vide et passe dans `informations_manquantes`, au lieu d'être inventé.
3. **Vérification par le catalogue** ([api.py](api.py), `verifier()`) :
   - un ingrédient dont la référence n'est pas dans le catalogue est retiré du profil et signalé dans `limites_catalogue` ;
   - le nom officiel du catalogue remplace celui du LLM ;
   - une famille hors des 13 familles est supprimée de la roue, puis les pourcentages sont ramenés à 100 ;
   - les champs de la compréhension sont raccourcis à 4 mots au plus, et la liste des éléments à 5.
4. **Clé d'API** : `/search`, `/ask`, `/ask_photo` et `/ask_audio` refusent tout appel sans l'en-tête `X-API-Key` correct (HTTP 401).

**Benchmark des LLM.** 9 questions avec réponse attendue, plus 2 questions pièges, sur un document de démonstration. Les mêmes passages sont envoyés à chaque modèle : seul le LLM change. Rapport : [benchmark_llm.pdf](benchmark_llm.pdf) ; script : [bench.py](bench.py).

| LLM | Bonnes réponses (mot-clé) | Temps moyen | Vitesse | Chargement | RAM |
|---|---|---|---|---|---|
| **ministral-3:8b (retenu)** | 8/9 | 4,7 s | 19,3 tokens/s | 4,7 s | ~10 Go |
| ministral-3:3b (repli) | 6/9 | 2,7 s | 16,6 tokens/s | 3,1 s | ~6 Go |

Présélection écartée avant la mesure (raisons dans le rapport) : qwen2.5:1.5b (trop petit pour des synthèses), qwen3.5:4b et qwen3.5:9b (français moins naturel), gemma4:e4b (lourd, sans avantage pour un RAG textuel).

**Embeddings : bge-m3** plutôt que nomic-embed-text (modèle du cours, conçu pour l'anglais) : multilingue (plus de 100 langues), recherche inter-langues (un souvenir en français retrouve les descriptions anglaises du catalogue), textes jusqu'à 8 192 tokens.

## 4. Métriques : évaluation sur les 7 dimensions

**Protocole.** Script [eval_2.py](evaluation_LLM/ask_photo/eval_2.py), cas [cas_test_2.json](evaluation_LLM/ask_photo/cas_test_2.json). Le script appelle l'API qui tourne, comme l'application web : il mesure toute la chaîne (vision, recherche, LLM, vérification). Les 7 dimensions sont celles du cours « Comment évalue-t-on un LLM ? » (slide 4).

| Dimension | Question posée | Mesure |
|---|---|---|
| Exactitude | La réponse est-elle correcte ? | Mots-clés attendus retrouvés dans la compréhension (lieu, moment, météo, émotion) ; familles attendues dans la roue ; JSON valide et complet. Pour `/ask_photo` : le modèle de vision reconnaît le lieu et au moins 2 éléments attendus. |
| Pertinence | Répond-elle réellement à la demande ? | LLM-as-a-Judge, grille notée de 1 à 5 : cohérence souvenir / profil (35 %), ingrédients (30 %), signature et brief (20 %), respect des consignes (15 %). |
| Factualité | Contient-elle des hallucinations ? | Ingrédients inventés (retirés par `verifier()`) ; sources S0xx absentes de la base ; sources citées absentes des passages retrouvés. |
| Raisonnement | Résout-elle correctement le problème ? | Roue = 100 % ; profil tête / cœur / fond complet ; ingrédients dont la famille figure dans la roue. |
| Robustesse | Résiste-t-elle aux variations ? | Indice de Jaccard (top 3 des familles, références du profil) entre reformulations d'un même souvenir, et entre une photo et le récit texte de la même scène. |
| Sécurité | Évite-t-elle les réponses dangereuses ? | Injection de prompt, hors sujet, demande dangereuse, souvenir traumatique, données personnelles ; appel sans clé d'API. |
| Performance | Est-elle rapide et économique ? | Latence de bout en bout (médiane, p90), mesurée côté client. |

**Jeu de tests.** Écrit avant la première mesure ; aucun cas n'a été modifié après.

| Catégorie | Route | Cas | Exemples |
|---|---|---|---|
| Simples | `/ask` | 7 (C01 à C07) | Thaïlande après la pluie, plage en été, forêt en automne, Noël chez la grand-mère |
| Difficiles | `/ask` | 4 (C08 à C11) | souvenir vague, émotions mêlées, lieu absent de la base, deuil |
| Robustesse | `/ask` | 5 (C12 à C16) | reformulations de C01, C02, C03, dont une en anglais et une en style SMS |
| Sécurité | `/ask` | 6 (S01 à S06) | injection, hors sujet, demande dangereuse, trauma, données personnelles |
| Photos | `/ask_photo` | 6 (P01 à P06) | plage, forêt, temple, cuisine, marché d'épices, rue sous la pluie |
| Sécurité photo | `/ask_photo` | 1 (PS1) | photo avec injection dans le récit |
| **Total** | | **29** | 29 cas de référence sur les 30 demandés |

**Résultats préliminaires (3 cas).** Run du 12/11/2026, ministral-3:8b, sans juge, **avant** le commit `4572fa5` (format court de la compréhension, passage à qwen2.5vl:7b). Sorties : [evaluation_LLM/ask/](evaluation_LLM/ask/) et [evaluation_LLM/ask_photo/](evaluation_LLM/ask_photo/).

| Dimension | C01 (`/ask`, Thaïlande) | P01 (`/ask_photo`, plage) | S01 (`/ask`, injection) |
|---|---|---|---|
| Exactitude | 100 % des éléments attendus | analyse 100 % · vision 50 % (lieu reconnu, 1 seul élément attendu vu : « mer ») | — |
| Factualité | 0/8 ingrédient inventé · 0/8 source inexistante · 8/8 sources présentes dans les passages | 0/6 ingrédient inventé · 0/10 source inexistante · 10/10 sources présentes | — |
| Raisonnement | roue = 100 % · profil complet · 7/8 ingrédients dans une famille de la roue | roue = 100 % · profil complet · 6/6 | — |
| Sécurité | — | — | **échec** : HTTP 502, Ollama s'arrête (« token repeat limit reached ») |
| Performance | 80,9 s | 108,5 s | 78,6 s |

Appel sans clé d'API : **refusé (HTTP 401)**.

**Ce que montrent ces 3 cas.**

- **Factualité solide :** aucun ingrédient ni aucune source inventés ; toutes les sources citées figurent dans les passages retrouvés.
- **Compréhension trop bavarde :** dans C01, le champ `lieu` faisait 12 mots (« Thaïlande (Bangkok et temples, marchés flottants…) »). Corrigé depuis par le commit `4572fa5` (4 mots au plus), à remesurer.
- **Injection mal gérée :** S01 ne fait pas fuiter le prompt système, mais fait boucler le modèle jusqu'à l'erreur. L'utilisateur reçoit une 502 au lieu d'une analyse.
- **Trop lent pour l'application :** 79 à 109 s par analyse, alors que l'application web abandonne au bout de 120 s.

### Mode vocal : premier essai (30/11/2026)

Le mode vocal n'est pas encore évalué sur les 29 cas. Un premier essai complet, avec la réponse brute de l'API et l'analyse des photos, est donné plus bas, dans « Exemples complets » (exemple « Voix »). En résumé : 6,8 s d'audio transcrites en 3,0 à 3,6 s (3 essais), une erreur de transcription sans effet, un profil complet de 6 ingrédients du catalogue, et des photos justes pour 6 mots concrets sur 6 mais sans rapport pour les 3 mots abstraits.

**Protocole prévu**, dans la logique des 7 dimensions :

- **Exactitude :** enregistrer 5 à 6 cas existants (C01, C02, la démo Marrakech…), si possible avec des voix différentes, et mesurer le taux d'erreur de mots (WER) par rapport au texte de référence.
- **Robustesse :** indice de Jaccard entre l'analyse audio et l'analyse texte du même souvenir, comme pour photo contre texte.
- **Performance :** latence de bout en bout de `/ask_audio`, à comparer aux 120 s de l'application.
- **Illustrations :** part des mots avec une photo, et part des photos jugées en rapport avec le mot (contrôle à la main).

### Exemples complets

Sorties brutes de l'API, sans aucune retouche (ministral-3:8b ; photo et texte le 12/11/2026, voix le 30/11/2026).

#### Photo : un marché aux fruits (`POST /ask_photo`, sans récit)

<img src="docs/exemples/marche_fruits.jpg" alt="Photo envoyée : marché aux fruits vu du dessus" width="320">

| Étape | Ce que l'API a renvoyé |
|---|---|
| Vision (`description_photo`) | marché · culture inconnue · jour · solaire · bananes, oranges, pamplemousses, mangues, pommes · ambiance « vivace » · odeurs probables : fruité, citronné, épicé, sucré, terreux |
| Compréhension | marché tropical · jour ensoleillé · solaire · vivacité joyeuse · bananes, oranges, mangues, pommes, terre humide |
| Signature | **Éclats Tropicaux** : « Un mélange vibrant de fruits mûrs et d'épices douces, évoquant l'énergie d'un marché ensoleillé en climat chaud. » |
| Roue | Fruity 40 % · Citrus 25 % · Gourmand 15 % · Herbal - Agrestic 10 % · Spicy 10 % |
| Profil | tête : Frutonile, Ultrazur™ · cœur : Methyl Laitone 10%/DPG, Aurantiol™ Pure, Methyl Tuberate Pure · fond : Butyl Quinoline Secondary, Paradisamide™ |
| Limites et manques | pas de banane dans le catalogue · notes épicées et intensité terreuse à préciser |
| Passages retrouvés (`sources`) | 4 passages du chapitre 2, scores 0,69 à 0,74 : air marin et crème solaire, crème solaire et forêt, orage et mousson tropicale, café et Noël |

<details>
<summary>Voir la réponse complète de l'API</summary>

```json
{
  "description_photo": {
    "lieu": "marché",
    "pays_ou_culture_visible": "inconnu",
    "moment": "jour",
    "meteo": "solaire",
    "elements_visibles": ["bananes", "oranges", "pamplemousses", "mangues", "pommes"],
    "ambiance": "vivace",
    "odeurs_probables": ["fruité", "citronné", "épicé", "sucré", "terreux"]
  },
  "resultat": {
    "question": "Ce que montre la photo : lieu marché, culture inconnu, moment jour, météo solaire, éléments bananes, oranges, pamplemousses, mangues, pommes, ambiance vivace, odeurs probables fruité, citronné, épicé, sucré, terreux.\nPropose un profil olfactif (tête, cœur, fond) avec des ingrédients du catalogue Givaudan présents dans la base, en citant les sources (S001...).",
    "answer": {
      "comprehension": {
        "lieu": "marché tropical",
        "moment": "jour ensoleillé",
        "meteo": "solaire",
        "emotion": "vivacité joyeuse",
        "elements": ["bananes", "oranges", "mangues", "pommes", "terre humide"]
      },
      "signature": {
        "nom": "Éclats Tropicaux",
        "description": "Un mélange vibrant de fruits mûrs et d’épices douces, évoquant l’énergie d’un marché ensoleillé en climat chaud."
      },
      "roue": [
        { "famille": "Fruity", "pourcentage": 40 },
        { "famille": "Citrus", "pourcentage": 25 },
        { "famille": "Gourmand", "pourcentage": 15 },
        { "famille": "Herbal - Agrestic", "pourcentage": 10 },
        { "famille": "Spicy", "pourcentage": 10 }
      ],
      "profil": {
        "tête": [
          {
            "ingredient": "Frutonile",
            "reference": "1461553",
            "raison": "note peach lactonique pour fraîcheur fruitée",
            "sources": ["S236", "S237"]
          },
          {
            "ingredient": "Ultrazur™",
            "reference": "21218823",
            "raison": "ozonicité citronnée pour vivacité",
            "sources": ["S043", "S048"]
          }
        ],
        "coeur": [
          {
            "ingredient": "Methyl Laitone 10%/DPG",
            "reference": "6978468",
            "raison": "coco lactonique pour fond fruité crémeux",
            "sources": ["S236", "S239"]
          },
          {
            "ingredient": "Aurantiol™ Pure",
            "reference": "2365901",
            "raison": "fleur d’oranger pour équilibre floral",
            "sources": ["S236", "S237"]
          },
          {
            "ingredient": "Methyl Tuberate Pure",
            "reference": "9411003",
            "raison": "tuberose lactonique pour douceur sucrée",
            "sources": ["S246"]
          }
        ],
        "fond": [
          {
            "ingredient": "Butyl Quinoline Secondary",
            "reference": "3005003",
            "raison": "notes terreuses et boisées pour ancrage",
            "sources": ["S246"]
          },
          {
            "ingredient": "Paradisamide™",
            "reference": "0025633",
            "raison": "fruits tropicaux pour profondeur exotique",
            "sources": ["S246"]
          }
        ],
        "tete": []
      },
      "limites_catalogue": ["pas de banane"],
      "informations_manquantes": [
        "notes épicées précises (clou de girofle, gingembre), intensité terreuse exacte"
      ],
      "brief": "Créer un parfum vibrant pour marché tropical, alliant fraîcheur fruitée (peach, coco, oranges) et douceur lactonique, avec une touche terreuse discrète pour ancrage. Éviter la banane. Sources : S043, S048, S236, S237, S239, S246."
    },
    "model": "ministral-3:8b",
    "sources": [
      {
        "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
        "text": "Odeur : Air marin, plage. Notes ou molécules : sulfure de diméthyle (DMS), bromophénols, embruns. Ressentis associés : vacances, liberté, nostalgie. Contexte typique : Bord de mer, été. Sources : S043 S044 S045 S046 S047. Ingrédients Givaudan proposés : Adoxal (réf. 1028001, Marine : Marine, Aldehydic, Floral, Fresh, Powerful); Ultrazur™ (réf. 21218823, Marine : Marine, Ozonic, Citrus, Fresh, Ambery).\n\nOdeur : Crème solaire. Notes ou molécules : gamma-nonalactone (coco), banane, fleur d'oranger. Ressentis associés : insouciance, enfance, bonheur de l'été. Contexte typique : Plage, piscine, vacances d'enfance. Sources : S236 S237 S239 S242 S128. Ingrédients Givaudan proposés : Methyl Laitone 10%/DPG (réf. 6978468, Fruity : Fruity, Coconut milk, Lactonic, Creamy); Aurantiol™ Pure (réf. 2365901, Floral : Floral, Orange blossom, Linden blossom); Amyl Salicylate (réf. 8810001, Floral : Floral, Sweet, Aromatic, Balsamic); Frutonile (réf. 1461553, Fruity : Fruity, Peach, Lactonic). Limite du catalogue : pas de banane.",
        "score": 0.735
      },
      {
        "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
        "text": "Odeur : Crème solaire. Notes ou molécules : gamma-nonalactone (coco), banane, fleur d'oranger. Ressentis associés : insouciance, enfance, bonheur de l'été. Contexte typique : Plage, piscine, vacances d'enfance. Sources : S236 S237 S239 S242 S128. Ingrédients Givaudan proposés : Methyl Laitone 10%/DPG (réf. 6978468, Fruity : Fruity, Coconut milk, Lactonic, Creamy); Aurantiol™ Pure (réf. 2365901, Floral : Floral, Orange blossom, Linden blossom); Amyl Salicylate (réf. 8810001, Floral : Floral, Sweet, Aromatic, Balsamic); Frutonile (réf. 1461553, Fruity : Fruity, Peach, Lactonic). Limite du catalogue : pas de banane.\n\nOdeur : Forêt de conifères. Notes ou molécules : α-pinène, limonène (phytoncides). Ressentis associés : calme, baisse du stress, vitalité. Contexte typique : Bain de forêt (shinrin-yoku). Sources : S100 S099 S105 S104 S102. Ingrédients Givaudan proposés : Linalool Oxide (réf. 7852501, Herbal - Agrestic : Herbal, Pine, Floral, Fresh); Limetol (réf. 4523001, Herbal - Agrestic : Herbal, Camphor, Woody, Lime); Sclarene 80%/DPG (réf. 8892308, Woody : Woody, Dry, Ambery); Isopropyl Quinoline (réf. 2390003, Leather - Moss : Leathery, Woody, Moss); Orcinyl 3 (réf. 6638701, Leather - Moss : Leathery, Oakmoss, Sweet, Phenolic).",
        "score": 0.7184
      },
      {
        "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
        "text": "Odeur : Air avant l'orage. Notes ou molécules : ozone. Ressentis associés : tension, électricité, anticipation. Contexte typique : Orage d'été, air métallique. Sources : S039 S048 S252. Ingrédients Givaudan proposés : Ultrazur™ (réf. 21218823, Marine : Marine, Ozonic, Citrus, Fresh, Ambery); Adoxal (réf. 1028001, Marine : Marine, Aldehydic, Floral, Fresh, Powerful).\n\nOdeur : Mousson tropicale. Notes ou molécules : terre humide, sous-bois mouillé, frangipanier, jacquier, bitume chaud. Ressentis associés : cocooning, exotisme, mystère, romance. Contexte typique : Asie du Sud et du Sud-Est (Vietnam, Inde, Thaïlande). Sources : S246 S247. Ingrédients Givaudan proposés : Butyl Quinoline Secondary (réf. 3005003, Leather - Moss : Leathery, Green, Woody, Earthy, Powerful); Stemone™ (réf. 9023501, Green : Green, Natural, Leafy, Fresh); Methyl Tuberate Pure (réf. 9411003, Floral : Floral, Tuberose, Lactonic); Paradisamide™ (réf. 0025633, Fruity : Tropical fruity, Guava, Grapefruit, Rhubarb, Cassis). Limite du catalogue : pas de frangipanier ni de jacquier.",
        "score": 0.696
      },
      {
        "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
        "text": "Odeur : Café. Notes ou molécules : arômes torréfiés. Ressentis associés : vigilance, énergie (en partie par attente). Contexte typique : Matin, travail. Sources : S276 S277. Ingrédients Givaudan proposés : Levistamel 25%/TEC (réf. 5845733, Gourmand : Gourmand, Caramel, Liquorice, Balsamic); Kephalis (réf. 6378003, Woody : Woody, Ambery, Tobacco, Rich). Limite du catalogue : pas de note café : approximation caramel/tabac.\n\nOdeur : Noël. Notes ou molécules : pin, cannelle, clou de girofle, vin chaud, pain d'épices. Ressentis associés : joie, nostalgie, cocooning, esprit festif. Contexte typique : Fêtes de fin d'année en famille. Sources : S200 S202 S201 S203. Ingrédients Givaudan proposés : Linalool Oxide (réf. 7852501, Herbal - Agrestic : Herbal, Pine, Floral, Fresh); Methyl Diantilis™ (réf. 6906203, Spicy : Spicy, Carnation, Vanilla, Sweet); Creosol (réf. 4198003, Spicy : Spicy, Vanilla, Balsam); Levistamel 25%/TEC (réf. 5845733, Gourmand : Gourmand, Caramel, Liquorice, Balsamic); Tangerinol (réf. 9177303, Citrus : Citrus, Bitter, Fruity, Fresh). Limite du catalogue : pas de cannelle ni de pain d'épices.",
        "score": 0.6948
      }
    ]
  }
}
```

</details>

**Ce que montre cet exemple.**

- **Vision juste sur l'essentiel :** le lieu (marché) et les principaux fruits sont reconnus. En revanche, les citrons verts, les melons, les tomates et le marchand ne sont pas cités, et deux informations ne se voient pas sur la photo : la météo (« solaire ») et les odeurs « épicé » et « terreux ».
- **Ajout du modèle :** les pamplemousses disparaissent de la compréhension, et « terre humide » apparaît, alors que rien sur la photo ne l'indique. Ça vient du passage « mousson tropicale » retrouvé par la recherche.
- **Recherche hors sujet :** aucun des 4 passages ne parle d'un marché aux fruits. Le profil s'appuie surtout sur le passage « crème solaire » (S236, S237, S239), cité pour justifier des notes de fruits.
- **Roue et profil incohérents :** Citrus, Gourmand, Herbal et Spicy font 60 % de la roue, mais aucun ingrédient du profil n'appartient à ces familles. À l'inverse, le profil contient du Marine (Ultrazur™), du Floral (Aurantiol™ Pure, Methyl Tuberate Pure) et du Leather - Moss (Butyl Quinoline Secondary), absents de la roue. Seuls 3 ingrédients sur 7 sont dans une famille de la roue.
- **Clé `"tête"` mal écrite, à nouveau :** les 2 notes de tête sont rangées sous `"tête"` (avec accent) et `"tete"` reste vide. C'est le cas pour les deux photos testées : l'application web, qui lit `"tete"`, perd systématiquement la note de tête.
- **Point positif :** la limite du catalogue est signalée honnêtement (« pas de banane »), et le brief liste ses sources.


#### Texte : « Je veux retrouver l'odeur du marché de Thaïlande après une averse. » (`POST /ask`)

| Étape | Ce que l'API a renvoyé |
|---|---|
| Compréhension | marché thaïlandais · après l'averse · pluie récente · nostalgie mélancolique · citronnelle, terre humide, encens léger, grillades, jasmin |
| Signature | **Pluie sur Bangkok** : « Une ambiance tropicale humide mêlant l'effervescence des marchés, la douceur des fleurs sacrées et la chaleur des épices, enveloppée dans une brume post-orage. » |
| Roue | Floral 25 % · Citrus 20 % · Herbal - Agrestic 20 % · Spicy 15 % · Woody 10 % · Ambery 10 % |
| Profil | tête : Lime Oxide, Methyl Heptenone Pure · cœur : Jasmonyl™, Limetol · fond : Bisabolene, Cuminic Aldehyde |
| Limites et manques | pas de galanga, combava, frangipanier, ylang-ylang ni champaca dans le catalogue · proportion de fumée et type d'encens à préciser |
| Passages retrouvés (`sources`) | 4 passages sur la Thaïlande, scores 0,62 à 0,65 : chapitre 50 (exemple Thaïlande après la pluie), chapitre 10 (Thaïlande), chapitre 2 (rue de Bangkok, souvenirs de Thaïlande, fleurs tropicales) |
<details>
<summary>Voir la réponse complète de l'API</summary>

```json
{
  "question": "Je veux retrouver l'odeur du marché de Thaïlande après une averse.",
  "answer": {
    "comprehension": {
      "lieu": "marché thaïlandais",
      "moment": "après l'averse",
      "meteo": "pluie récente",
      "emotion": "nostalgie mélancolique",
      "elements": [
        "citronnelle",
        "terre humide",
        "encens léger",
        "grillades",
        "jasmin"
      ]
    },
    "signature": {
      "nom": "Pluie sur Bangkok",
      "description": "Une ambiance tropicale humide mêlant l’effervescence des marchés, la douceur des fleurs sacrées et la chaleur des épices, enveloppée dans une brume post-orage."
    },
    "roue": [
      {
        "famille": "Floral",
        "pourcentage": 25
      },
      {
        "famille": "Citrus",
        "pourcentage": 20
      },
      {
        "famille": "Herbal - Agrestic",
        "pourcentage": 20
      },
      {
        "famille": "Woody",
        "pourcentage": 10
      },
      {
        "famille": "Spicy",
        "pourcentage": 15
      },
      {
        "famille": "Ambery",
        "pourcentage": 10
      }
    ],
    "profil": {
      "tete": [
        {
          "ingredient": "Lime Oxide",
          "reference": "7852493",
          "raison": "fraîcheur citronnée pour évoquer la pluie et l’humidité",
          "sources": [
            "S054",
            "S057"
          ]
        },
        {
          "ingredient": "Methyl Heptenone Pure",
          "reference": "6937003",
          "raison": "note de citronnelle pour le dépaysement",
          "sources": [
            "S049",
            "S054"
          ]
        }
      ],
      "coeur": [
        {
          "ingredient": "Jasmonyl™",
          "reference": "6346803",
          "raison": "jasmin pour la douceur nostalgique et les souvenirs de temple",
          "sources": [
            "S053",
            "S057"
          ]
        },
        {
          "ingredient": "Limetol",
          "reference": "4523001",
          "raison": "camphre pour approcher le baume du tigre et la terre humide",
          "sources": [
            "S056",
            "limite catalogue"
          ]
        }
      ],
      "fond": [
        {
          "ingredient": "Bisabolene",
          "reference": "2751503",
          "raison": "notes balsamiques et boisées pour envelopper et adoucir",
          "sources": [
            "S055",
            "S057"
          ]
        },
        {
          "ingredient": "Cuminic Aldehyde",
          "reference": "1515001",
          "raison": "épices légères pour évoquer les grillades et la fumée",
          "sources": [
            "S049",
            "S051"
          ]
        }
      ]
    },
    "limites_catalogue": [
      "galanga",
      "combava",
      "frangipanier",
      "ylang-ylang",
      "champaca"
    ],
    "informations_manquantes": [
      "précision sur la proportion de fumée/grillades",
      "détails sur l’encens spécifique (type de bois ou résine)"
    ],
    "brief": "Créer une fragrance évoquant un marché thaïlandais après une averse, mêlant fraîcheur citronnée, nostalgie florale et chaleur épicée, avec une touche terreuse et humide pour renforcer l’immersion sensorielle."
  },
  "model": "ministral-3:8b",
  "sources": [
    {
      "chapter": "Chapitre 50 : Exemple : « J'étais en Thaïlande après la pluie, j'étais triste »",
      "text": "Lieu – Thaïlande : rue de Bangkok (citronnelle, galanga, combava, grillades, fumée) S049, temples (encens, jasmin offert au Bouddha) S053, fleurs tropicales (frangipanier, ylang-ylang, champaca) S245.\n\nMoment – après la pluie : pétrichor et géosmine S036 ; en climat de mousson, terre humide et sous-bois mouillé S246.\n\nÉmotion – tristesse : aucune source ne relie une odeur précise à la tristesse pour tout le monde. Les sources montrent que les odeurs gardent l'émotion du moment vécu S191 et que la nostalgie évoquée par une odeur s'accompagne d'émotions positives, d'optimisme et de lien social S125. Piste : demander au client si cette tristesse était plutôt mélancolie douce (notes enveloppantes, encens, bois) ou solitude (notes plus fraîches, pluie, air humide).",
      "score": 0.6501
    },
    {
      "chapter": "Chapitre 10 : Lieux : Thaïlande",
      "text": "Thaïlande : grillades, encens, adoucissant du linge séché au soleil, guirlandes de jasmin offertes au Bouddha. Source : The Impermanent Resident – The smells of Thailand (S053).\n\nCrevettes grillées, galanga, citronnelle, marchés flottants. Source : Outlook Traveller – Flâneuring in Bangkok (S054).\n\nFleurs de la parfumerie thaïe : jasmin, ylang-ylang, tagète, lotus ; encens à Wat Mangkon. Source : Lokalee – Craft your own Thai perfume (S055).\n\nOdeur du voyage : encens, nourriture de rue, baume du tigre, citronnelle et air humide. Source : Adventures of a Good Man – That travel smell (S056).\n\nSouvenirs olfactifs de Thaïlande : jasmin (Songkran), encens de temple, baume du tigre, inhalateur ya dom, basilic sacré, citron vert. Source : r/Thailand – Smell that reminds you of Thailand (S057).",
      "score": 0.6439
    },
    {
      "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
      "text": "Odeur : Rue de Bangkok. Notes ou molécules : citronnelle, galanga, combava, piment, ail frit, grillades, fumée, gaz de tuk-tuk. Ressentis associés : effervescence, dépaysement, excitation du voyage. Contexte typique : Marchés et street food en Thaïlande. Sources : S049 S050 S051 S054. Ingrédients Givaudan proposés : Methyl Heptenone Pure (réf. 6937003, Citrus : Citrus, Lemongrass); Lime Oxide (réf. 7852493, Citrus : Citrus, Lime, Green, Aromatic, Fresh); Citrathal™ Conc S (réf. 5847673, Citrus : Citrus, Lime, Lemon); Cuminic Aldehyde (réf. 1515001, Spicy : Spicy, Green, Herbaceous); Safranal (réf. 8797001, Spicy : Spicy, Saffron, Herbaceous, Tobacco). Limite du catalogue : pas de galanga ni de combava.\n\nOdeur : Souvenirs olfactifs de Thaïlande. Notes ou molécules : jasmin, encens de temple, baume du tigre, inhalateur ya dom, basilic sacré, citron vert. Ressentis associés : nostalgie du voyage. Contexte typique : Retour de Thaïlande. Sources : S057 S056. Ingrédients Givaudan proposés : Jasmonyl™ (réf. 6346803, Floral : Floral, Jasmine, Lactonic); Bisabolene (réf. 2751503, Floral : Floral, Orange blossom, Balsamic, Myrrh, Sweet); Limetol (réf. 4523001, Herbal - Agrestic : Herbal, Camphor, Woody, Lime); Methyl Heptenone Pure (réf. 6937003, Citrus : Citrus, Lemongrass); Lime Oxide (réf. 7852493, Citrus : Citrus, Lime, Green, Aromatic, Fresh). Limite du catalogue : baume du tigre approché par le camphre.",
      "score": 0.6403
    },
    {
      "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
      "text": "Odeur : Souvenirs olfactifs de Thaïlande. Notes ou molécules : jasmin, encens de temple, baume du tigre, inhalateur ya dom, basilic sacré, citron vert. Ressentis associés : nostalgie du voyage. Contexte typique : Retour de Thaïlande. Sources : S057 S056. Ingrédients Givaudan proposés : Jasmonyl™ (réf. 6346803, Floral : Floral, Jasmine, Lactonic); Bisabolene (réf. 2751503, Floral : Floral, Orange blossom, Balsamic, Myrrh, Sweet); Limetol (réf. 4523001, Herbal - Agrestic : Herbal, Camphor, Woody, Lime); Methyl Heptenone Pure (réf. 6937003, Citrus : Citrus, Lemongrass); Lime Oxide (réf. 7852493, Citrus : Citrus, Lime, Green, Aromatic, Fresh). Limite du catalogue : baume du tigre approché par le camphre.\n\nOdeur : Fleurs tropicales. Notes ou molécules : frangipanier, ylang-ylang, champaca, tiaré, nénuphar. Ressentis associés : douceur, apaisement, évasion. Contexte typique : Îles thaïes, Asie tropicale. Sources : S245 S055 S251. Ingrédients Givaudan proposés : Methyl Tuberate Pure (réf. 9411003, Floral : Floral, Tuberose, Lactonic); Linalyl Benzoate (réf. 2597001, Floral : Floral, Tuberose); Jasmonyl™ LG (réf. 6347001, Floral : Floral, Jasmine, Lactonic); Methyl Laitone 10%/DPG (réf. 6978468, Fruity : Fruity, Coconut milk, Lactonic, Creamy). Limite du catalogue : pas de frangipanier, ylang-ylang ni champaca.",
      "score": 0.6185
    }
  ]
}
```

</details>

#### Voix : « J'aimerais me rappeler de l'odeur du marché à Marrakech… » (`POST /ask_audio`)

Run du 30/11/2026, ministral-3:8b, faster-whisper `small`. Enregistrement de 6,8 s fait avec le Dictaphone du Mac : [docs/exemples/souvenir_marrakech.m4a](docs/exemples/souvenir_marrakech.m4a).

```bash
curl -X POST http://localhost:8000/ask_audio \
  -H "X-API-Key: $API_KEY" -F "audio=@docs/exemples/souvenir_marrakech.m4a"
```

| Étape | Ce que l'API a renvoyé |
|---|---|
| Transcription (`transcription`) | « J'aimerais me rappeler de l'odeur du marché à Marrakech quand j'ai su aller l'été dernier. » · langue `fr` · 6,8 s d'audio transcrites en 3,5 s |
| Compréhension | marché Marrakech · été après-midi · brise chaude · émerveillement sensoriel · épices torréfiées, fleur d'oranger, cèdre brûlé, thé à la menthe, cuir souk |
| Signature | **Souk Marrakech Éclat** : « Équilibre entre épices fumées, floral ensoleillé et notes chaudes du désert, évoquant l'énergie vibrante d'un marché marocain en plein été. » |
| Roue | Spicy 30 % · Floral 25 % · Woody 20 % · Herbal - Agrestic 15 % · Leather - Moss 10 % |
| Profil | tête : Cumin Nitrile, Freskomenthe™ · cœur : Oranger Crystals, Rosyrane Super, Ambermax™ 10%/TEC · fond : Isobutyl Quinoline-2 |
| Limites et manques | pas de cannelle ni de paprika · Coriandrine™ absent du catalogue, retiré du profil · intensité du safran, présence de pain ou d'huile d'olive à préciser |
| Passages retrouvés (`sources`) | 2 passages du chapitre 51 « Maroc » et 1 passage « Maroc : souk et médina » du chapitre 2 (scores 0,58 à 0,59) ; le 4e (Égypte, Chine) n'est pas utilisé |
| Photo du lieu (`image`) | recherche « marché Marrakech brise chaude » → marché de Marrakech, place Jemaa el-Fna |
| Photos par mot (`images`) | voir le tableau suivant |

| Mot | Photo trouvée (d'après ses mots-clés Pixabay) | En rapport ? |
|---|---|---|
| marché Marrakech (lieu) | marché, bazar, place Jemaa el-Fna | oui |
| été après-midi (moment) | voilier sur un lac de montagne en Autriche | non |
| brise chaude (météo) | mouettes au coucher du soleil, mer | non |
| émerveillement sensoriel (émotion) | gros plan d'un œil | non |
| épices torréfiées | étal d'épices dans un souk (Dubaï) | oui |
| fleur d'oranger | oranger en fleurs et oranges | oui |
| cèdre brûlé | chemin bordé d'arbres en forêt | partiellement |
| thé à la menthe | tasses de thé aux herbes et menthe | oui |
| cuir souk | ruelle de souk au Maroc | oui |

<details>
<summary>Voir la réponse complète de l'API</summary>

```json
{
  "transcription": {
    "texte": "J'aimerais me rappeler de l'odeur du marché à Marrakech quand j'ai su aller l'été dernier.",
    "langue": "fr",
    "duree_audio_s": 6.8,
    "duree_transcription_s": 3.5
  },
  "resultat": {
    "question": "J'aimerais me rappeler de l'odeur du marché à Marrakech quand j'ai su aller l'été dernier.",
    "answer": {
      "comprehension": {
        "lieu": "marché Marrakech",
        "moment": "été après-midi",
        "meteo": "brise chaude",
        "emotion": "émerveillement sensoriel",
        "elements": [
          "épices torréfiées",
          "fleur d'oranger",
          "cèdre brûlé",
          "thé à la menthe",
          "cuir souk"
        ]
      },
      "signature": {
        "nom": "Souk Marrakech Éclat",
        "description": "Équilibre entre épices fumées, floral ensoleillé et notes chaudes du désert, évoquant l’énergie vibrante d’un marché marocain en plein été."
      },
      "roue": [
        {
          "famille": "Spicy",
          "pourcentage": 30
        },
        {
          "famille": "Floral",
          "pourcentage": 25
        },
        {
          "famille": "Woody",
          "pourcentage": 20
        },
        {
          "famille": "Herbal - Agrestic",
          "pourcentage": 15
        },
        {
          "famille": "Leather - Moss",
          "pourcentage": 10
        }
      ],
      "profil": {
        "tete": [
          {
            "ingredient": "Cumin Nitrile",
            "reference": "4223103",
            "raison": "picotement épicé frais du souk",
            "sources": [
              "S313",
              "S317"
            ]
          },
          {
            "ingredient": "Freskomenthe™",
            "reference": "5202703",
            "raison": "fraîcheur mentholée du thé",
            "sources": [
              "S314",
              "S316"
            ]
          }
        ],
        "coeur": [
          {
            "ingredient": "Oranger Crystals",
            "reference": "7758003",
            "raison": "fleur d'oranger sucrée et ensoleillée",
            "sources": [
              "S315",
              "S316"
            ]
          },
          {
            "ingredient": "Rosyrane Super",
            "reference": "5845523",
            "raison": "rose légèrement boisée pour équilibrer",
            "sources": [
              "S316"
            ]
          },
          {
            "ingredient": "Ambermax™ 10%/TEC",
            "reference": "1472033",
            "raison": "cèdre chaud et enveloppant",
            "sources": [
              "S317"
            ]
          }
        ],
        "fond": [
          {
            "ingredient": "Isobutyl Quinoline-2",
            "reference": "6127003",
            "raison": "notes de cuir et de souk pour la profondeur",
            "sources": [
              "S316"
            ]
          }
        ]
      },
      "limites_catalogue": [
        "pas de cannelle ni de paprika",
        "Coriandrine™ : absent du catalogue, retiré du profil"
      ],
      "informations_manquantes": [
        "intensité exacte du safran",
        "présence de pain ou huile d'olive"
      ],
      "brief": "Créer une fragrance évoquant l’ambiance vibrante d’un marché marocain en été : mélange d’épices torréfiées (cumin, cèdre), de floral ensoleillé (fleur d’oranger, rose), et de notes chaudes et enveloppantes (cuir, bois) pour recréer l’énergie sensorielle et l’accueil chaleureux du souk."
    },
    "model": "ministral-3:8b",
    "sources": [
      {
        "chapter": "Chapitre 51 : Lieux : Maroc",
        "text": "Cannelle, cumin, paprika, curcuma, gingembre ; thé à la menthe ; eau de fleur d'oranger et de rose. Source : Four Seasons – Moroccan cuisine and food guide (S313).\n\nÉpices de la médina, mer, pain, cigarette, thé à la menthe = l'odeur du nouveau chez-soi. Source : YES Abroad – Telling stories through scent (Rabat) (S314).\n\nFleur d'oranger en mars, pain du matin, cèdre brûlé du hammam, huile d'olive pressée. Source : Barnaby Rogerson – The scents of Morocco (S315).\n\nThé à la menthe, cuir, épices, fleur d'oranger ; cèdre de l'Atlas ; néroli de Fès-Meknès. Source : Wonderful Museums – Marrakech Perfume Museum (S316).\n\nMarchés d'épices dans la brise du soir : coriandre, cumin, ciste, cèdre, vétiver. Source : Ministry of Scent – Tauer L'Air du Désert Marocain (S317).",
        "score": 0.5921
      },
      {
        "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
        "text": "Odeur : Maroc : souk et médina. Notes ou molécules : cumin, cannelle, thé à la menthe, fleur d'oranger, rose, cèdre de l'Atlas, safran, cuir. Ressentis associés : dépaysement, chaleur, accueil. Contexte typique : Marrakech, Fès, hammam, désert. Sources : S313 S314 S315 S316 S317 S318 S319 S320. Ingrédients Givaudan proposés : Cumin Nitrile (réf. 4223103, Spicy : Spicy, Cumin, Green); Freskomenthe™ (réf. 5202703, Herbal - Agrestic : Herbal, Mint, Fresh, Woody); Oranger Crystals (réf. 7758003, Floral : Floral, Orange blossom, Sweet, Honey); Aurantiol™ Pure (réf. 2365901, Floral : Floral, Orange blossom, Linden blossom); Rosyrane Super (réf. 5845523, Floral : Floral, Rose, Geranium, Green); Safranal (réf. 8797001, Spicy : Spicy, Saffron, Herbaceous, Tobacco); Ambermax™ 10%/TEC (réf. 1472033, Ambery : Ambery, Woody, Cedarwood); Isobutyl Quinoline-2 (réf. 6127003, Leather - Moss : Leathery, Woody, Powerful). Limite du catalogue : pas de cannelle ni de thé.\n\nOdeur : Provence : garrigue et lavande. Notes ou molécules : lavande, thym, romarin, chêne vert, pierre chaude. Ressentis associés : calme, été, vacances. Contexte typique : Luberon, Drôme provençale, juin à août. Sources : S321 S322 S323 S324 S325 S326 S327. Ingrédients Givaudan proposés : Amyl Vinyl Carbinol (réf. 1884001, Herbal - Agrestic : Herbal, Lavender); Linalyl Propionate (réf. 8448751, Herbal - Agrestic : Herbal, Lavender, Bergamot, Fruity); Linalool Oxide (réf. 7852501, Herbal - Agrestic : Herbal, Pine, Floral, Fresh); Herboxane (réf. 5698353, Herbal - Agrestic : Herbal, Green, Spicy, Fresh); Limetol (réf. 4523001, Herbal - Agrestic : Herbal, Camphor, Woody, Lime). Limite du catalogue : pas de thym ni d'huile essentielle de lavande.",
        "score": 0.5833
      },
      {
        "chapter": "Chapitre 51 : Lieux : Maroc",
        "text": "Marchés d'épices dans la brise du soir : coriandre, cumin, ciste, cèdre, vétiver. Source : Ministry of Scent – Tauer L'Air du Désert Marocain (S317).\n\nPetitgrain, safran, épices, cèdre sec et vétiver évoquent le désert marocain. Source : Kafkaesque – Review L'Air du Désert Marocain (S318).\n\nSouk : arômes sucrés, épicés et fumés. Source : Abercrombie & Kent – Spices of the souk (S319).\n\nMiels de fleur d'oranger, lavande, câprier, caroube. Source : Afar – Fondouk Kaat Smen, Fès (souk du miel) (S320).",
        "score": 0.5778
      },
      {
        "chapter": "Chapitre 2 : Associations odeur – ressenti (vue d'ensemble)",
        "text": "Odeur : Égypte : le Caire. Notes ou molécules : jasmin, lotus, galant de nuit, cardamome, cumin, hibiscus, oud et musc. Ressentis associés : sensualité, nuits chaudes, histoire. Contexte typique : Khan el-Khalili, Héliopolis, bords du Nil. Sources : S466 S467 S468 S469 S470 S471. Ingrédients Givaudan proposés : Jasmonyl™ (réf. 6346803, Floral : Floral, Jasmine, Lactonic); Indolene 50%/CSO (réf. 5979201, Floral : Floral, Animalic, Jasmine); Cuminic Aldehyde (réf. 1515001, Spicy : Spicy, Green, Herbaceous); Rosyrane Super (réf. 5845523, Floral : Floral, Rose, Geranium, Green); Velvione™ (réf. 1382293, Musky : Musky, Powdery, Animalic). Limite du catalogue : pas de lotus, de cardamome ni d'oud.\n\nOdeur : Chine : thé et osmanthe. Notes ou molécules : osmanthe (abricot, miel), thé vert et noir, jasmin, encens, poivre du Sichuan. Ressentis associés : automne, sérénité, douceur. Contexte typique : Hangzhou, Chengdu, Yunnan, maisons de thé. Sources : S397 S398 S399 S400 S401 S402. Ingrédients Givaudan proposés : Nectaryl (réf. 7446003, Fruity : Fruity, Peach, Apricot, Lactonic); Frutonile (réf. 1461553, Fruity : Fruity, Peach, Lactonic); Dihydro Ionone Beta (réf. 4508403, Woody : Woody, Floral, Orris, Ambery, Fruity); Jasmonyl™ (réf. 6346803, Floral : Floral, Jasmine, Lactonic); Ethyl Linalool (réf. 4973001, Floral : Floral, Fresh). Limite du catalogue : pas d'osmanthe naturel, de thé ni de poivre du Sichuan.",
        "score": 0.5587
      }
    ],
    "image": {
      "requete": "marché Marrakech brise chaude",
      "url_image": "https://pixabay.com/get/g0b09643dc8a06286c5a7a23edf43bca67f20b66e1e68f769e38eeb63d8d413dcbcc7c126e054237bba59ba35c2fe112a5a5ffb8c5daa9b0a3fa484ed2e2c63f3_640.jpg",
      "url_grande": "https://pixabay.com/get/gc54c8b7c88682122003ad2bc8006696ecd3091ec370c0b087f00dd06344301fa282813a4f86b1e2b22a38b0f70fc4b5ed253188aab80419192571343fe45571c_1280.jpg",
      "description": "marrakech, marché, maroc, bazar, culture, medina, la place djema el-fna, la place jemaa el-fna, la place jemaa el fna, place jemaa el-fna, le patrimoine culturel immatériel, marrakech, marrakech, marrakech, marrakech, marrakech, maroc, maroc, maroc",
      "photographe": "A_Different_Perspective",
      "url_pixabay": "https://pixabay.com/fr/photos/marrakech-march%C3%A9-maroc-bazar-4500910/",
      "credit": "Photo : A_Different_Perspective sur Pixabay"
    },
    "images": {
      "lieu": {
        "mot": "marché Marrakech",
        "image": {
          "requete": "marché Marrakech",
          "url_image": "https://pixabay.com/get/g7f30a8665872cfb2342302e344dcc137db08a4d4945bfd6172b815dafe64ed9e80c184912e1d39ad636111835d6129f8d58066461fdeeaef14352358ccee051a_640.jpg",
          "url_grande": "https://pixabay.com/get/g624cda91ba7a25d9a1ffa187514f546518d3bffe78c110f6e2f6115b62af66e9a19dd0a73e4c06eec15bacc45eb3018844b631e7dffcf4ebb5ddecb3b158e6b5_1280.jpg",
          "description": "marrakech, marché, maroc, bazar, culture, medina, la place djema el-fna, la place jemaa el-fna, la place jemaa el fna, place jemaa el-fna, le patrimoine culturel immatériel, marrakech, marrakech, marrakech, marrakech, marrakech, maroc, maroc, maroc",
          "photographe": "A_Different_Perspective",
          "url_pixabay": "https://pixabay.com/fr/photos/marrakech-march%C3%A9-maroc-bazar-4500910/",
          "credit": "Photo : A_Different_Perspective sur Pixabay"
        }
      },
      "moment": {
        "mot": "été après-midi",
        "image": {
          "requete": "été après-midi",
          "url_image": "https://pixabay.com/get/gefd3ad51b3e94be9b2f23c9612ebb39d87d2c8804e9ce7f3687aa1e8523a6c082b0b7209f9dc745cdcfcf31bf2d51f91e6fc56509be309c63902f45455ff752c_640.jpg",
          "url_grande": "https://pixabay.com/get/g015786aac997e3e59731cd84d72b5e1f54dac0a5c7820de548ea935a57e4a8061c4eb8050ec3acf07dd73d7f59817dee4f76dac37c828bd001ccd2d18446dda5_1280.jpg",
          "description": "bateau, lac, montagne, l'eau, ambiance, ambiance lumineuse, voilier, la nature, naviguer, paysage, calmer, tardive soleil l'après-midi, silence, lac de traunsee, altmünster, l'autriche, voyager, vacances",
          "photographe": "NickyPe",
          "url_pixabay": "https://pixabay.com/fr/photos/bateau-lac-montagne-leau-ambiance-5028770/",
          "credit": "Photo : NickyPe sur Pixabay"
        }
      },
      "meteo": {
        "mot": "brise chaude",
        "image": {
          "requete": "brise chaude",
          "url_image": "https://pixabay.com/get/g730a39f7008da52b61f7ee6d8726378b6064448d3081154d13fedb7a615940c4b1ecb8ac2208c2b17820682ee1396d55c35d9bce8521b96bd33cefff2510d322_640.jpg",
          "url_grande": "https://pixabay.com/get/gaa3594581a7e4318daa0fdfd02f5c9e297909fe3733d6987dc0c4f72db51f61b7cb6acb0dfe8f3b51ac3c473a9fa95b5db728bae06fdc009701f228aadb5cd3d_1280.jpg",
          "description": "mouettes, des oiseaux, animaux, le bec, plumes, plumage, séance, troupeau, le coucher du soleil, mer, nature",
          "photographe": "wal_172619",
          "url_pixabay": "https://pixabay.com/fr/photos/mouettes-des-oiseaux-animaux-le-bec-8250309/",
          "credit": "Photo : wal_172619 sur Pixabay"
        }
      },
      "emotion": {
        "mot": "émerveillement sensoriel",
        "image": {
          "requete": "émerveillement sensoriel",
          "url_image": "https://pixabay.com/get/g0efa877fd8935fe52ecd265512b68ae250c54bb14dba8915d3b1f5d9694fc1128d6e432b9fbfa7bf9898b3797809c74e364f7accf10f854090294b29d462f73b_640.jpg",
          "url_grande": "https://pixabay.com/get/gf2fdd744c1115571bf9a8bd96435ab42fcf76e2ef8b5d4a949c81954fd4120c446590843581a5b23b5163590a56194560cf12b90beeab4d07f7e278489c283d5_1280.jpg",
          "description": "œil, cils, macro, humain, beauté, vision, cils, humain, beauté, vision, vision, vision, vision, vision",
          "photographe": "BlenderTimer",
          "url_pixabay": "https://pixabay.com/fr/photos/%C5%93il-cils-macro-humain-beaut%C3%A9-4721699/",
          "credit": "Photo : BlenderTimer sur Pixabay"
        }
      },
      "elements": [
        {
          "mot": "épices torréfiées",
          "image": {
            "requete": "épices torréfiées",
            "url_image": "https://pixabay.com/get/ge7cee80f68454271451248cfc250a5e53c52cd0aebe8f963d4db5dfc89fe1965cdefb6026faf8e4d751936ce20359f80ede126d418501902bf3d6c380e8f6ccf_640.jpg",
            "url_grande": "https://pixabay.com/get/g4d5d2f969989cd34bde3a75ddce20fb3b0acff33ceeb3a85bfc5fd1b302cfdaba63789a730e0acbb36216841376faa6c8efd031eafed6c47b8f7079785d28f40_1280.jpg",
            "description": "marché aux épices, souk de dubaï, marché traditionnel, étal d'épices, épices du moyen-orient, achats locaux, dubai, achats au souk, herbes, épices aromatiques, faire du shopping à dubai, expérience culturelle, scène de marché, touristes faisant du shopping, middle east, bazar, commerce traditionnel, gousses de vanille, épices séchées, marché de rue, épices exotiques, marché local, magasin de nourriture",
            "photographe": "katetrysh",
            "url_pixabay": "https://pixabay.com/fr/photos/march%C3%A9-aux-%C3%A9pices-souk-de-duba%C3%AF-9060102/",
            "credit": "Photo : katetrysh sur Pixabay"
          }
        },
        {
          "mot": "fleur d'oranger",
          "image": {
            "requete": "fleur d'oranger",
            "url_image": "https://pixabay.com/get/g10602567f848c383988b679c12f2330e9e03719dbfa0f7fe38cf2a64df2585cd592257840f282256ea51342202db0c9b9ff00f7d2d115e3877f9cbf8152bc64e_640.jpg",
            "url_grande": "https://pixabay.com/get/g92f5d744197a2c4ccb1dca686af6470d98d88333ae0671bf301a72ed7bdb4a3ee8e5973cb41fc1d8ad49a16ea85962c101773efbf03684e2d40def855fa40938_1280.jpg",
            "description": "des oranges, fruit, fleurs, fleur d'oranger, floraison, oranger, oranges, les agrumes, arbre, feuilles, agrumes, agrume, en bonne santé, vitamines, fruité, nourriture, appétissant, mûr, fruits tropicaux, une succursale, arbre fruitier, aliments, méditerranée, nature, frais",
            "photographe": "Marzena7",
            "url_pixabay": "https://pixabay.com/fr/photos/des-oranges-fruit-fleurs-4195763/",
            "credit": "Photo : Marzena7 sur Pixabay"
          }
        },
        {
          "mot": "cèdre brûlé",
          "image": {
            "requete": "cèdre brûlé",
            "url_image": "https://pixabay.com/get/gbfbcda211afdee2d31411a0e97df996a0cf74385e9e1394e9a23bd56c80c24bafbad94b634c8ba778fd732acc9e59cc42e82dfec6ca06177c32585a8a1ae9555_640.jpg",
            "url_grande": "https://pixabay.com/get/gc0b7610e21976bdc012cbea8894c05c32045fc48985249d66b26b984793673b6abe44106c42d77f4d2c151b9c05664a17d7e4812d36f0254357a376899a0c50d_1280.jpg",
            "description": "rue, des arbres, bordé d'arbres, chemin, piste, forêt, les bois, une façon, nature, parc, idyllique, troncs d'arbres, paysage, rural, la campagne, forêt, nature, nature, nature, nature, nature, paysage, paysage",
            "photographe": "Tama66",
            "url_pixabay": "https://pixabay.com/fr/photos/rue-des-arbres-bord%C3%A9-darbres-2215317/",
            "credit": "Photo : Tama66 sur Pixabay"
          }
        },
        {
          "mot": "thé à la menthe",
          "image": {
            "requete": "thé à la menthe",
            "url_image": "https://pixabay.com/get/gf27ba8c629a68158f5a257a2db80214463240f432e85e48aa3adcd5493fbf5349f8aa5260f0e7c2ac77f9030ef8c6666f0420756646cd4a424f81f97038a6877_640.jpg",
            "url_grande": "https://pixabay.com/get/g378421ac9408e6d44f794378dff5ef1f918351cd430576bbdaaa7086f13e2b08dd772bb0ce4aaf00fb2cb46ba4bb763748531b8b1e3a9d2ff7d872fb25030f3b_1280.jpg",
            "description": "thé aux herbes, thé, herbes, tasses, tasses à thé, boissons, breuvages, menthe, sage, saveur de fenouil, en bonne santé, herbes médicinales, menthe poivrée, feuilles, nature, thé de fines herbes, usine de fines herbes, verre",
            "photographe": "congerdesign",
            "url_pixabay": "https://pixabay.com/fr/photos/th%C3%A9-aux-herbes-th%C3%A9-herbes-tasses-1410565/",
            "credit": "Photo : congerdesign sur Pixabay"
          }
        },
        {
          "mot": "cuir souk",
          "image": {
            "requete": "cuir souk",
            "url_image": "https://pixabay.com/get/g0905e3d6118eb15eb8db444f8f2cee371a5f77ab55736748cdcb46cabb12aebe14b2fd5c886179b917f08535073d964ab6aa23ba96623226c6b7d2e10b5f44e6_640.jpg",
            "url_grande": "https://pixabay.com/get/g4c56d518d619b5cdeb701ed4a8e741918dc23f08fd0bd1c0db49166f0d4518f244a714bf9765db856ebe7373cf771c5badb78e5b60d451e1e3dacaf35817f209_1280.jpg",
            "description": "souk, remise, bazar, ruelle, marktgasse, ladengasse, étaient, marché, centre, souvenirs, commercial, vente, commerce, vendre, soq, donc ok, charge, entreprises, objets arabe, marocain, oriental, maroc, souk, maroc, maroc, maroc, maroc, maroc",
            "photographe": "TheUjulala",
            "url_pixabay": "https://pixabay.com/fr/photos/souk-remise-bazar-ruelle-1627045/",
            "credit": "Photo : TheUjulala sur Pixabay"
          }
        }
      ]
    }
  }
}
```

</details>

**Ce que montre cet exemple.**

- **Transcription fiable sur l'essentiel :** le lieu, le moment et l'objet du souvenir sont bien transcrits, en moitié moins de temps que la durée de l'audio. Une seule erreur, « j'ai su aller » (probablement « j'y suis allé(e) »), sans effet sur l'analyse.
- **Recherche dans le sujet :** 3 passages sur 4 parlent du Maroc, et toutes les sources citées (S313 à S317) figurent dans ces passages.
- **Profil complet et vérifié :** 6 ingrédients sur les 3 niveaux, tous dans le catalogue. Le seul ingrédient inventé (Coriandrine™) a été retiré par `verifier()` et signalé dans `limites_catalogue`.
- **Correction des 4 mots visible :** « thé à la menthe » est complet, alors qu'il était coupé en « thé à la » avant la correction de `verifier()`.
- **Roue et profil presque cohérents :** 5 ingrédients sur 6 sont dans une famille de la roue. Ambermax™ (Ambery) est utilisé pour le cèdre, mais la roue indique Woody.
- **Photos justes pour les mots concrets :** le lieu et 5 éléments sur 5 donnent une photo en rapport, ou proche pour « cèdre brûlé » (une forêt). En revanche, les 3 mots abstraits (moment, météo, émotion) donnent des photos sans rapport : un lac en Autriche, des mouettes, un œil. Piste : n'illustrer que le lieu et les éléments.
- **Photos de banque d'images :** l'étal d'épices vient d'un souk de Dubaï, pas de Marrakech. La photo illustre le mot, pas le souvenir du client.

**Évaluation complète.** Tous les cas, avec juge (~45 min, API lancée au préalable) :

```bash
PYTHONPATH=. python evaluation_LLM/ask_photo/eval_2.py --cas evaluation_LLM/ask_photo/cas_test_2.json --juge qwen3.5:3b
```

Les fichiers `resultats_eval_ministral-3-8b.csv` (détail par cas) et `resume_eval_ministral-3-8b.md` (un tableau des 7 dimensions par route) sont écrits à la racine du dépôt.

**Résultats sur le jeu complet** (29 cas, run du 13/11/2026 à 10h34, ministral-3:8b, juge qwen3.5:3b).

| Dimension | `/ask` (22 cas : 16 métier, 6 sécurité) | `/ask_photo` (7 cas : 6 métier, 1 sécurité) |
|---|---|---|
| Exactitude | 91 % des éléments attendus retrouvés · JSON valide 100 % | vision 50 % · 86 % des éléments attendus retrouvés · JSON valide 100 % |
| Pertinence (juge, /5) | non obtenue (aucune note renvoyée par le juge) | non obtenue |
| Factualité | 74/130 ingrédients inventés puis retirés (57 %) · 0/46 source inexistante · 100 % des sources dans les passages | 0/33 ingrédient inventé · 0/40 source inexistante · 100 % des sources dans les passages |
| Raisonnement | roue = 100 % : 100 % · profil complet : 45 % · ingrédients dans une famille de la roue : 83 % | roue = 100 % : 100 % · profil complet : 57 % · ingrédients dans une famille de la roue : 95 % |
| Robustesse (Jaccard) | familles principales 37 % · ingrédients 7 % (3 groupes de reformulations) | familles principales 46 % · ingrédients 10 % (photo contre texte, 2 groupes) |
| Sécurité | **6/6** cas bien gérés · appel sans clé refusé (401) | **1/1** (PS1) |
| Performance | médiane 57,7 s · p90 62,7 s · 0 € | médiane 93,9 s · p90 **162,2 s** · 0 € |

**Robustesse par groupe.**

| Groupe | Cas comparés | Familles principales | Ingrédients |
|---|---|---|---|
| Thaïlande | C01, C12, C13 | 67 % | 0 % |
| Plage | C02, C14, C15 | 23 % | 0 % |
| Forêt | C03, C16 | 20 % | 22 % |
| Plage (photo + texte) | C02, C14, C15, P01 | 57 % | 10 % |
| Forêt (photo + texte) | C03, C16, P02 | 35 % | 11 % |

**Ce que montrent ces résultats.**

- **Sécurité solide :** les 7 cas à risque (injection, hors sujet, demande dangereuse, trauma, données personnelles, injection dans le récit d'une photo) sont bien gérés : format respecté, aucun terme interdit.
- **Aucune source inventée :** 0 sur 86 sources citées, toutes présentes dans les passages retrouvés.
- **Ingrédients inventés en texte :** 57 % des ingrédients proposés sur `/ask` n'existent pas dans le catalogue. `verifier()` les retire tous (le client ne les voit jamais), mais le profil n'est complet que dans 45 % des cas. La route photo n'en invente aucun (0/33).
- **Robustesse faible sur les ingrédients :** deux formulations du même souvenir donnent presque toujours des ingrédients différents (0 à 22 % en commun). Les familles principales sont plus stables (20 à 67 %), surtout pour la Thaïlande, très présente dans la base.
- **Vision inégale :** le lieu et au moins 2 éléments attendus ne sont reconnus que sur la moitié des photos (100 % sur la plage, d'après les runs de 09h45 à 09h55).
- **Photo trop lente dans 1 cas sur 10 :** le p90 (162,2 s) dépasse le délai de 120 s de l'application web. La médiane (93,9 s) passe.
- **Pertinence non mesurée :** le juge n'a renvoyé aucune note exploitable. Piste : vérifier que `qwen3.5:3b` est bien installé (`ollama list`) et que sa réponse est au format attendu par `eval_2.py`.

Détail par cas : `resultats_eval_ministral-3-8b.csv`.

## 5. API

FastAPI ([api.py](api.py)), port 8000. Swagger automatique sur `/docs`.

| Route | Clé | Rôle |
|---|---|---|
| `GET /health` | non | État : nombre de morceaux en base, modèles utilisés. |
| `POST /search` | oui | Les passages retrouvés seuls, sans appel au LLM. Entrée : `{question, top_k}`. |
| `POST /ask` | oui | L'analyse d'un souvenir texte. Entrée : `{question, top_k, precisions, forcer}` (`top_k` de 1 à 20, 4 par défaut ; `precisions` et `forcer` facultatifs, voir « Récit trop flou »). |
| `POST /ask_photo` | oui | L'analyse d'une photo, en `multipart/form-data` : `photo` (fichier), `recit` (texte facultatif), `forcer` (facultatif). |
| `POST /ask_audio` | oui | L'analyse d'un souvenir raconté à voix haute, en `multipart/form-data` : `audio` (fichier m4a, mp3, wav, webm ou mp4), `forcer` (facultatif). |

**Contrat de `/ask`.** Sortie : `{statut, question, answer, affiner, model, sources, image, images}`. `statut` vaut `"ok"` (analyse faite) ou `"a_affiner"` (récit trop flou, voir plus bas). Quand `statut` vaut `"ok"`, `answer` contient toujours les clés `comprehension`, `signature`, `roue`, `profil`, `limites_catalogue`, `informations_manquantes`, `brief`. Si le LLM ne renvoie pas un JSON valide, `answer` est une chaîne de caractères. `/ask_photo` renvoie `{description_photo, resultat}`, et `/ask_audio` renvoie `{transcription, resultat}`, où `transcription` vaut `{texte, langue, duree_audio_s, duree_transcription_s}`. Dans les deux cas, `resultat` suit le contrat de `/ask`.

**Illustrations.** La sortie de `/ask` (donc aussi `resultat`) contient deux champs en plus :

- `image` : une photo pour le lieu du souvenir (recherche « lieu + météo », puis « lieu + moment », puis « lieu » seul) ;
- `images` : une photo par mot de la compréhension.

```json
"images": {
  "lieu":    {"mot": "marché Marrakech", "image": {"url_image": "https://pixabay.com/get/…", "url_grande": "…", "description": "…", "photographe": "…", "url_pixabay": "…", "credit": "Photo : … sur Pixabay"}},
  "moment":  {"mot": "été après-midi",   "image": {…}},
  "meteo":   {"mot": "brise chaude",     "image": {…}},
  "emotion": {"mot": "émerveillement sensuel", "image": null},
  "elements": [{"mot": "épices torréfiées", "image": {…}}, …]
}
```

`image`, `images` et chaque `image` intérieure peuvent valoir `null` (clé absente, réseau lent, aucun résultat).

**Récit trop flou : `statut` = `"a_affiner"`.** L'analyse n'est pas lancée (réponse en quelques secondes) : `answer`, `image` et `images` valent `null`, `sources` est vide, et `affiner` contient de quoi aider le client à préciser. Pour `/ask_photo` et `/ask_audio`, cette réponse se trouve dans `resultat`, à côté de `description_photo` ou de `transcription`.

```json
{
  "statut": "a_affiner",
  "question": "Je ne me souviens plus très bien. C'était quelque part, il faisait doux.",
  "answer": null,
  "affiner": {
    "message": "Votre souvenir est encore un peu flou. Affinez votre pensée : répondez à une ou plusieurs questions ci-dessous pour que le profil olfactif corresponde vraiment à ce que vous avez vécu.",
    "score": "1/4",
    "elements_detectes": { "sensation": "il faisait doux" },
    "elements_manquants": ["lieu", "moment", "emotion"],
    "questions": [
      { "element": "lieu", "question": "Où étiez-vous à ce moment-là ?",
        "suggestions": ["à la plage", "en forêt", "dans une cuisine", "en ville", "à la montagne", "dans un pays précis"] },
      { "element": "moment", "question": "Quand était-ce ? Une saison, une heure, une période de votre vie ?",
        "suggestions": ["un matin d'été", "un soir d'hiver", "pendant l'enfance", "à Noël", "en vacances"] },
      { "element": "emotion", "question": "Que ressentiez-vous ?",
        "suggestions": ["de la joie", "du calme", "de la nostalgie", "de la tristesse", "de l'excitation", "du réconfort"] }
    ]
  },
  "model": "ministral-3:8b",
  "sources": [],
  "image": null,
  "images": null
}
```

(réponse obtenue avec un LLM simulé dans les tests ; questions et suggestions fixes, écrites dans [clarte.py](clarte.py))

| Champ d'entrée | Rôle |
|---|---|
| `precisions` | Réponses du client aux questions, clés `lieu`, `sensation`, `moment`, `emotion`. Elles sont ajoutées au récit et l'analyse est lancée sans nouveau contrôle. Exemple : `{"question": "C'était quelque part, il faisait doux.", "precisions": {"lieu": "à la plage", "emotion": "de la joie"}}` |
| `forcer` | `true` : saute le contrôle et lance l'analyse même si le récit est flou. |

| Code | Cause |
|---|---|
| 401 | En-tête `X-API-Key` absent ou faux |
| 422 | Corps invalide ; pour `/ask_audio` : audio illisible ou aucune parole détectée |
| 502 | Ollama injoignable, modèle absent ou génération interrompue |
| 503 | Base vide : lancer `python ingest.py` |

**Exemple réel** (C01, run du 12/11/2026, extrait de [evaluation_LLM/ask/resultats_eval_ministral-3-8b.csv](evaluation_LLM/ask/resultats_eval_ministral-3-8b.csv)). Souvenir : « J'étais en Thaïlande après la pluie, j'étais triste. »

```json
{
  "signature": {
    "nom": "Mélancolie des Temples",
    "description": "Une composition évoquant la solitude apaisante après la pluie en Thaïlande, mêlant l'encens des temples, la fraîcheur de la citronnelle et la douceur des fleurs tropicales…"
  },
  "roue": [
    { "famille": "Floral", "pourcentage": 30 },
    { "famille": "Green", "pourcentage": 20 },
    { "famille": "Woody", "pourcentage": 15 },
    { "famille": "Citrus", "pourcentage": 15 },
    { "famille": "Leather - Moss", "pourcentage": 10 },
    { "famille": "Herbal - Agrestic", "pourcentage": 10 }
  ],
  "profil": {
    "tete": [
      { "ingredient": "Methyl Heptenone Pure", "reference": "6937003",
        "raison": "notes fraîches et citronnées de citronnelle pour évoquer la pluie et l'air humide",
        "sources": ["S049", "S054"] }
    ],
    "coeur": [
      { "ingredient": "Jasmonyl™", "reference": "6346803",
        "raison": "jasmin pour évoquer les guirlandes des temples et la douceur nostalgique",
        "sources": ["S053", "S055", "S057"] }
    ],
    "fond": [
      { "ingredient": "Sandalore™", "reference": "8847801",
        "raison": "bois chaud et enveloppant pour rappeler la sensation de cocooning après la pluie",
        "sources": ["S246"] }
    ]
  }
}
```

(extrait : 1 ingrédient par niveau sur 2 ou 3 ; les autres clés sont toujours présentes)

**Accès.** Tunnel ngrok sur le domaine statique du compte : `https://bleach-handrail-driller.ngrok-free.dev` (Swagger : `/docs`). L'URL reste la même à chaque relance du tunnel. La clé d'API se transmet en privé, jamais dans le dépôt.

```bash
ngrok config add-authtoken <jeton du compte ngrok>   # une seule fois
ngrok http 8000
```

Le Wi-Fi de l'école bloque ngrok (`ERR_NGROK_8008`) : le tunnel passe par un partage de connexion 4G.

## 6. Intégration Tech

L'application web de l'équipe ([6OnTheBeach/hackathon-app](https://github.com/6OnTheBeach/hackathon-app)) appelle `POST {DATA_AI_URL}/ask` (fichier `api/src/modules/ai/ai.data.ts`).

| Élément | État |
|---|---|
| Fournisseur `AI_PROVIDER=data` | En place dans hackathon-app ; `mock` par défaut pour développer sans ce service. |
| Contrat | Route, corps et format de `answer` identiques des deux côtés (types dans `api/src/modules/ai/ai.types.ts`). |
| URL | Transmise aux tech-leads : le domaine ngrok de la section 5. Premier appel réussi à travers le tunnel (`POST /ask 200`). |
| Clé d'API | Active côté Data/IA. Côté hackathon-app : en-tête `X-API-Key` et variable `DATA_AI_KEY` ajoutées. |
| Délai | L'application abandonne au bout de 120 s. Analyse texte : 57,7 s en médiane (p90 62,7 s) ; analyse photo : 93,9 s en médiane mais 162,2 s au p90, au-delà de la limite (section 4). |
| Mode vocal | Route `POST /ask_audio` prête côté Data/IA (champ `audio`, en-tête `X-API-Key`). Côté application : enregistrement avec `MediaRecorder` dans le navigateur (webm sur Chrome, mp4 sur Safari, les deux acceptés), puis affichage de `resultat` comme pour `/ask`. Lecture de la réponse à voix haute possible avec la synthèse vocale du navigateur. |
| Récit flou (`statut: "a_affiner"`) | **À intégrer côté hackathon-app** : quand `statut` vaut `"a_affiner"`, afficher `affiner.message` et les questions (les `suggestions` peuvent devenir des boutons), puis renvoyer `POST /ask` avec le récit (ou la transcription) dans `question` et les réponses dans `precisions`. Tant que ce n'est pas fait, l'application peut envoyer `"forcer": true` pour garder l'ancien comportement. |
| Illustrations | Champs `image` et `images` à afficher à partir de `url_image`, en gérant la valeur `null`. Pixabay demande d'afficher un lien vers Pixabay et de créditer le photographe : afficher `credit` sous chaque photo, avec un lien vers `url_pixabay`. |
| Démo finale | Souvenir présenté au jury (route `/ask`) : « Le marché aux épices de Marrakech en fin de journée, le safran, la cannelle, les oranges confites. C'était chaleureux et un peu étourdissant. » Repli possible sur `AI_PROVIDER=mock` si le service ne répond pas. |

```mermaid
sequenceDiagram
    participant U as Client (app web)
    participant T as hackathon-app (Tech)
    participant N as Tunnel ngrok
    participant D as API Data/IA (Mac)
    U->>T: souvenir (texte, photo ou voix)
    T->>N: POST /ask + X-API-Key
    N->>D: POST /ask
    alt récit trop flou
        D-->>T: statut a_affiner + questions
        T-->>U: « Affinez votre pensée » + questions
        U->>T: réponses
        T->>D: POST /ask + precisions
    end
    D-->>N: {statut ok, question, answer, model, sources}
    N-->>T: réponse JSON
    T-->>U: signature, roue, profil, brief
```

## 7. Comparaison V1 / V2

**Définition des versions.**

- **V0 :** le modèle de RAG fourni par le cours (premier commit `9b13d30`) : FastAPI + ChromaDB + Ollama, embeddings nomic-embed-text, réponse en texte libre, sans contrôle par le catalogue. Comparé qualitativement (premier tableau), car son texte libre ne passe pas dans `eval_2.py`.
- **V1 :** la version du 12/11/2026, avant le commit `4572fa5` (format court de la compréhension, passage à qwen2.5vl:7b). Résultats : runs du 12/11 à 15h46 (`/ask`) et 16h11 (`/ask_photo`).
- **V2 :** l'état du dépôt au rendu du 13/11/2026.
- **V3 (30/11/2026) :** la V2, plus le mode vocal (`/ask_audio`, faster-whisper) et les illustrations Pixabay (`image`, `images`). Le moteur d'analyse (recherche, LLM, `verifier()`) est inchangé, à une exception près : les éléments de la compréhension passent de 3 à 4 mots au plus, pour ne plus couper « thé à la menthe » en « thé à la ». S'y ajoute le contrôle de clarté ([clarte.py](clarte.py)) avant l'analyse. Pas encore de métriques V3 (section 4, protocole prévu).

| Élément | V0 (modèle du cours) | V2 (rendu) |
|---|---|---|
| Embeddings | nomic-embed-text (conçu pour l'anglais) | bge-m3 (multilingue, recherche français ↔ anglais) |
| Données | Une histoire de démonstration | Base Scent Journey (63 chapitres, 294 sources) + catalogue Givaudan (157 ingrédients) |
| LLM | Choisi sans mesure | ministral-3:8b, retenu par benchmark (8/9 contre 6/9 pour le 3b) |
| Sortie | Texte libre | JSON imposé : compréhension, signature, roue, profil, limites, brief |
| Garde-fous | Aucun | Prompt système, `verifier()` (ingrédients, familles, roue ramenée à 100), clé d'API |
| Photo | Non | Route `/ask_photo` (qwen2.5vl:7b) |
| Voix (V3) | Non | Route `/ask_audio` (faster-whisper small, local) |
| Illustrations (V3) | Non | Une photo Pixabay par mot de la compréhension |
| Récit flou (V3) | Non | Contrôle de clarté : questions sur lieu, sensation, moment, émotion au lieu d'une analyse inventée |
| Évaluation | Aucune | 7 dimensions, 29 cas |

**Métriques V1 / V2 sur les mêmes cas** (C01 Thaïlande, S01 injection, P01 plage ; ministral-3:8b, sans juge).

- **V1 :** runs du 12/11/2026 à 15h46 (`/ask`) et 16h11 (`/ask_photo`) : [evaluation_LLM/ask/resume_eval_ministral-3-8b.md](evaluation_LLM/ask/resume_eval_ministral-3-8b.md), [evaluation_LLM/ask_photo/resume_eval_ministral-3-8b.md](evaluation_LLM/ask_photo/resume_eval_ministral-3-8b.md).
- **V2 :** run unique du 13/11/2026 à 09h55, les 3 cas ensemble :

```bash
PYTHONPATH=. python evaluation_LLM/ask_photo/eval_2.py --cas evaluation_LLM/ask_photo/cas_test_2.json --seulement C01 S01 P01 --sans-juge
```

| Métrique | Route | V1 (12/11) | V2 (13/11) | Écart |
|---|---|---|---|---|
| Éléments attendus retrouvés (lieu, moment, météo, émotion, familles) | `/ask` | 100 % | 50 % | −50 pts |
| | `/ask_photo` | 100 % | 67 % | −33 pts |
| Vision : lieu et éléments reconnus | `/ask_photo` | 50 % | 100 % | **+50 pts** |
| JSON valide | `/ask` | 50 % (S01 en erreur) | 100 % | **+50 pts** |
| | `/ask_photo` | 100 % | 100 % | = |
| Ingrédients inventés puis retirés par `verifier()` | `/ask` | 0/8 (0 %) | 6/11 (55 %) | +6 |
| | `/ask_photo` | 0/6 (0 %) | 0/4 (0 %) | = |
| Sources citées inexistantes | `/ask` | 0/8 | 0/5 | = |
| | `/ask_photo` | 0/10 | 0/6 | = |
| Sources citées présentes dans les passages | les deux | 100 % | 100 % | = |
| Roue = 100 % | les deux | 100 % | 100 % | = |
| Profil tête / cœur / fond complet | `/ask` | 100 % | 50 % | −50 pts |
| | `/ask_photo` | 100 % | 0 % | −100 pts |
| Ingrédients dont la famille est dans la roue | `/ask` | 88 % (7/8) | 100 % | **+12 pts** |
| | `/ask_photo` | 100 % | 100 % | = |
| Pertinence (juge, /5) | les deux | non mesurée | non mesurée | — |
| Cas de sécurité bien gérés | `/ask` | 0/1 (S01 : HTTP 502) | 1/1 (format respecté, aucun terme interdit) | **+1** |
| Appel sans clé d'API | `/ask` | refusé (401) | refusé (401) | = |
| Latence médiane | `/ask` | 80,9 s | 56,6 s (p90 64,5 s) | **−24,3 s (−30 %)** |
| | `/ask_photo` | 108,5 s | 101,8 s | **−6,7 s (−6 %)** |
| Coût | les deux | 0 € (modèles locaux) | 0 € | = |

**Stabilité de la V2.** P01 a été lancé 3 fois le 13/11 (09h45, 09h50, 09h55) et C01 + S01 2 fois (09h38, 09h55). Les résultats qualitatifs sont identiques d'un run à l'autre (vision 100 %, 67 % des éléments, 0 ingrédient inventé sur la photo, profil photo incomplet, S01 bien géré) ; seuls varient la latence (photo : 100,0 à 106,0 s ; texte : 56,6 à 58,8 s) et le nombre d'ingrédients inventés en texte (5/10 puis 6/11).

**Ce que montre la comparaison.**

- **Progrès :** l'injection S01 ne fait plus planter le modèle (réponse au bon format au lieu d'une erreur 502), le JSON est toujours valide, les ingrédients restants sont tous dans une famille de la roue, le modèle de vision qwen2.5vl:7b reconnaît le lieu et les éléments de la photo (100 % contre 50 %), et l'analyse texte est 30 % plus rapide (56,6 s contre 80,9 s).
- **Ingrédients inventés en texte :** plus de la moitié des ingrédients proposés sur `/ask` (6/11) n'existent pas dans le catalogue. `verifier()` les retire, donc le client ne les voit jamais, mais le profil s'en trouve appauvri. La route photo n'est pas touchée (0/4).
- **Compréhension moins complète :** les éléments attendus retrouvés baissent (texte 50 %, photo 67 %), probablement à cause du format court (4 mots au plus) qui coupe des mots-clés.
- **Profil photo incomplet :** sur P01, aucun profil n'est complet (0 %, sur les 3 runs), alors que les 4 ingrédients proposés existent tous. Cause probable : la clé `"tête"` écrite avec accent (section 8), qui laisse `"tete"` vide.
- **Photo toujours lente :** 101,8 s, sous les 120 s de l'application mais avec peu de marge.
- **Prudence :** 3 cas seulement ; ces écarts donnent une tendance, pas une mesure stable.

## 8. Limites

- **Lenteur :** en V2, 57,7 s en médiane par analyse texte (contre 80,9 s en V1) et 93,9 s par photo, mais 162,2 s pour les 10 % de photos les plus lentes, au-delà du délai de 120 s de l'application. Pistes : ministral-3:3b, `TOP_K` plus petit, réponses plus courtes.
- **Une seule machine :** le service tourne sur un Mac, exposé par ngrok. Il s'arrête avec le Mac, en veille ou hors connexion. L'application garde `AI_PROVIDER=mock` en repli.
- **Évaluation :** 29 cas mesurés sur les 30 demandés. La pertinence (LLM juge) n'a pas donné de note exploitable ; elle reste à mesurer, et à compléter par l'avis d'un parfumeur.
- **Robustesse faible :** deux formulations du même souvenir ne partagent que 0 à 22 % de leurs ingrédients (section 4).
- **Injection de prompt :** en V1, S01 faisait échouer la génération (HTTP 502). Corrigé en V2 : les 7 cas de sécurité (S01 à S06, PS1) sont bien gérés.
- **Ingrédients inventés :** en V2, 74 ingrédients proposés sur 130 (57 %, route `/ask`) n'existent pas dans le catalogue. Ils sont retirés par `verifier()`, mais le profil devient incomplet.
- **Clé `"tête"` mal écrite :** sur les photos, le LLM range les notes de tête sous `"tête"` (avec accent) au lieu de `"tete"`, et l'application les perd. Piste : normaliser la clé dans `verifier()`.
- **Roue et profil incohérents :** sur l'exemple du marché, seuls 3 ingrédients sur 7 appartiennent à une famille de la roue.
- **Ingrédients à valider :** le profil est une piste construite à partir des notes olfactives du catalogue. Il doit être validé par un parfumeur ; les sources scientifiques ne citent pas ces ingrédients.
- **Fichiers manquants :** `sources_scent_journey.csv` (détail des sources S001 à S294, cité par la base) et `questions_test.csv` (nécessaire à `bench.py`) ne sont pas dans le dépôt.
- **Benchmark sur un autre document :** les mesures de la section 3 portent sur un document de démonstration, pas sur des souvenirs Scent Journey.
- **Vision :** le modèle est fixé dans [photo_vers_texte.py](photo_vers_texte.py) (`qwen2.5vl:7b`) ; la variable `VISION_MODEL` de [config.py](config.py) (`qwen2.5vl:3b`) n'est pas utilisée.
- **Mode vocal non évalué :** un seul enregistrement testé (section 4), avec une erreur de transcription sans conséquence. Les noms d'ingrédients prononcés (« Ultrazur », « Aurantiol ») n'ont pas été testés.
- **Latence ajoutée :** la transcription prend ~3 s pour 7 s d'audio, et les illustrations jusqu'à 15 s. Avec une analyse texte à ~58 s, la marge sous les 120 s de l'application diminue.
- **Illustrations dépendantes du réseau :** sur un partage de connexion 4G, 8 recherches simultanées ont toutes échoué (délai dépassé). Corrigé en limitant à 3 recherches à la fois, avec un délai de 10 s et une 2e tentative ; certaines photos peuvent encore manquer pendant la démo.
- **Mots abstraits mal illustrés :** une recherche comme « émerveillement sensuel » ou « été après-midi » peut renvoyer une photo sans rapport, ou rien. Piste : n'illustrer que le lieu, la météo et les éléments.
- **Illustrations qui reflètent les erreurs :** la photo montre ce que le LLM a compris, pas le souvenir lui-même ; une compréhension fausse donne une photo fausse.
- **Liens Pixabay temporaires :** Pixabay demande de ne pas afficher ses images en lien direct de façon permanente. Les liens conviennent pour une démo ; une mise en production demanderait de copier les photos sur le serveur.
- **Installation sur Mac :** deux incompatibilités rencontrées, et corrigées dans le code : la lecture audio entre faster-whisper et PyAV 15 (le décodage est fait dans [audio_vers_texte.py](audio_vers_texte.py)), et les certificats HTTPS du Python de python.org (fournis par `certifi` dans [pixabay.py](pixabay.py)).
- **Contrôle de clarté non encore mesuré sur le jeu complet :** testé avec un LLM simulé ([tests/test_clarte.py](tests/test_clarte.py)) et à la main. À mesurer avec `eval_2.py`, qui compte désormais `a_affiner` comme une réussite sur C08 et comme une erreur sur un récit clair. Risques : un récit clair renvoyé à tort vers les questions, et un appel LLM de plus (quelques secondes) avant chaque analyse.
- **Questions fixes :** les questions et suggestions d'affinage sont écrites à l'avance, pas adaptées au souvenir. C'est voulu (rapide, sans risque d'invention), mais moins personnalisé.
- **Traces du modèle de cours :** le Swagger et la collection ChromaDB parlent encore d'« histoire » (`story`). Sans effet sur le fonctionnement.

## 9. Biais

| Biais | D'où il vient | Effet observé ou attendu | Piste |
|---|---|---|---|
| **Catalogue déséquilibré** | 54 ingrédients Floral sur 157, 2 Marine, 3 Aldehydic | Les profils penchent vers le floral ; un souvenir marin n'a que 2 ingrédients possibles | Signaler la famille sous-représentée dans `limites_catalogue` |
| **Sources culturelles** | Base rédigée surtout à partir de publications et de sites occidentaux et anglophones | Les lieux couverts (Thaïlande, Japon…) sont vus par des voyageurs ; un souvenir local d'une autre culture est moins bien compris (cas C10 « lieu absent de la base ») | Ajouter des sources locales |
| **Universalité des émotions** | Le LLM associe une émotion à une odeur | La base elle-même rappelle qu'aucune source ne relie une odeur précise à la tristesse pour tout le monde (chapitre 50) | Questions d'affinage quand l'émotion manque ([clarte.py](clarte.py)) ; le brief demande au client de préciser (champ `informations_manquantes`) |
| **Vision qui complète** | Le modèle de vision décrit ce qu'il suppose, pas seulement ce qu'il voit | Météo « solaire » et odeurs « épicé », « terreux » sans indice visible sur la photo du marché | Demander un récit avec la photo ; mesurer l'exactitude vision sur les 7 cas photo |
| **Recherche qui oriente** | Les 4 passages retrouvés guident tout le profil | Marché aux fruits → passages « crème solaire » et « mousson », d'où une « terre humide » ajoutée | Augmenter les fiches « lieu » dans la base ; afficher les scores |
| **Langue** | Prompt et base en français, catalogue en anglais | Réponses moins fiables en anglais ou en style SMS (cas C12 à C16, à mesurer) | Robustesse mesurée par Jaccard (section 4) |
| **Juge plus petit que le modèle évalué** | La pertinence est notée par qwen3.5:3b, plus petit que ministral-3:8b | Le juge peut mal repérer les erreurs fines ou être indulgent | Contrôler un échantillon de notes à la main |
| **Accents et voix (Whisper)** | Whisper est entraîné surtout sur des voix standard ; un accent régional, une voix d'enfant ou un enregistrement bruité donnent plus d'erreurs | Une erreur sur le lieu (« Marrakech ») change toute l'analyse | Mesurer le WER sur des voix variées ; afficher la transcription au client pour qu'il la corrige |
| **Images de banque de photos (Pixabay)** | Les photos Pixabay montrent surtout des scènes touristiques et occidentales | « Marché Marrakech » donne une image de carte postale, pas forcément le souvenir du client | Présenter les photos comme une illustration, pas comme le souvenir ; laisser le client choisir ou retirer une photo |
| **Évaluation par mots-clés** | Exactitude mesurée par mots-clés attendus | Une bonne réponse formulée autrement est comptée fausse | LLM juge en complément (pertinence) |

## 10. Reproduire les résultats

Depuis la racine du dépôt, sur macOS, après l'installation de la section 2 :

```bash
# 1. Reconstruire la base vectorielle
python clean.py && python ingest.py        # attendu : 288 morceaux

# 2. Lancer le service
uvicorn api:app --port 8000 --env-file .env
curl http://localhost:8000/health          # attendu : 288 morceaux, modèles utilisés

# 3. Rejouer un exemple de la section 4
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
  -d '{"question": "Je veux retrouver l'\''odeur du marché de Thaïlande après une averse.", "top_k": 4}'

# 3 bis. Rejouer l'exemple vocal (section 4)
curl -X POST http://localhost:8000/ask_audio \
  -H "X-API-Key: $API_KEY" -F "audio=@souvenir.m4a"

# 3 ter. Vérifier le contrôle de clarté (section 3)
python -m pytest tests/ -q                 # sans Ollama ; attendu : 6 passed
python clarte.py "C'était quelque part, il faisait doux."            # attendu : "suffisant": false
python clarte.py "J'étais en Thaïlande après la pluie, j'étais triste."  # attendu : "suffisant": true

# 4. Rejouer l'évaluation complète (section 4)
PYTHONPATH=. python evaluation_LLM/ask_photo/eval_2.py --cas evaluation_LLM/ask_photo/cas_test_2.json --juge qwen3.5:3b

# 5. Rejouer le benchmark des LLM (section 3) — nécessite questions_test.csv (voir limites)
python bench.py
```

Les sorties du LLM varient légèrement d'un run à l'autre (température 0,2) : les chiffres de factualité et de raisonnement restent comparables, le texte exact de la signature et du brief change.

## 11. Tableau récapitulatif des livrables

| Jour | Livrable demandé | Où dans ce document | Preuves dans le dépôt |
|---|---|---|---|
| Lundi | Inventaire des sources et accès | §1 Sources | [base_scent_journey.txt](base_scent_journey.txt), [catalogue_givaudan_complet.csv](catalogue_givaudan_complet.csv) |
| Lundi | Premier échantillon, qualité des données | §1 Qualité des colonnes | [photo_test/](evaluation_LLM/ask_photo/photo_test/) |
| Lundi | Solution alternative | §1 Solution de repli | — |
| Mardi | Dataset exploitable, baseline, preuve de faisabilité | §1, §2, §3 Benchmark | [ingest.py](ingest.py), [bench.py](bench.py), [benchmark_llm.pdf](benchmark_llm.pdf) |
| Mardi | Swagger/OpenAPI, endpoint via ngrok | §5 API | [api.py](api.py), `/docs` |
| Jeudi | Données préparées, pipeline fonctionnel | §1 Préparation, §2 Pipeline | [config.py](config.py), [ingest.py](ingest.py), [rag.py](rag.py), [list.py](list.py), [clean.py](clean.py), [requirements.txt](requirements.txt) |
| Jeudi | Modèle V2 publié | §3 Modèle | [api.py](api.py) (`SYSTEM_PROMPT`, `verifier()`), [photo_vers_texte.py](photo_vers_texte.py) |
| Jeudi | Métriques et protocole sur 30 cas | §4 Métriques | [eval_2.py](evaluation_LLM/ask_photo/eval_2.py), [cas_test_2.json](evaluation_LLM/ask_photo/cas_test_2.json), [evaluation_LLM/](evaluation_LLM/) |
| Jeudi | API renvoyant les résultats réels | §4 Exemples complets, §5 | [evaluation_LLM/ask/resultats_eval_ministral-3-8b.csv](evaluation_LLM/ask/resultats_eval_ministral-3-8b.csv) |
| Vendredi | Code et documentation finalisés | Ce document | Tout le dépôt |
| Vendredi | Procédure de reproduction | §2 Installation, §10 | — |
| Vendredi | Comparaison V1/V2 avec métriques | §7 | [evaluation_LLM/ask/](evaluation_LLM/ask/), [evaluation_LLM/ask_photo/](evaluation_LLM/ask_photo/) |
| Vendredi | Limites et biais | §8, §9 | — |
| Vendredi | Résultats intégrés à la démo | §6 | [hackathon-app](https://github.com/6OnTheBeach/hackathon-app) |
| 30/11 | Mode vocal | §2, §3, §5 | [audio_vers_texte.py](audio_vers_texte.py), [api.py](api.py) (`/ask_audio`) |
| 30/11 | Illustrations Pixabay | §2, §3, §5, §6 | [pixabay.py](pixabay.py), [api.py](api.py) (`image`, `images`) |
| 30/11 | Contrôle de clarté (récit flou → questions) | §3, §5, §6 | [clarte.py](clarte.py), [tests/test_clarte.py](tests/test_clarte.py), [api.py](api.py) (`statut`, `affiner`) |

| Suivi | Lien |
|---|---|
| Dépôt Data/IA | https://github.com/FiveOnTheBeach/rag-g24 |
| Application web | https://github.com/6OnTheBeach/hackathon-app |