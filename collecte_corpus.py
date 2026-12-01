#!/usr/bin/env python3
"""
Collecte d'un corpus d'environ 1000 articles scientifiques sur les parfums,
les accords olfactifs, la perception des odeurs et la mémoire olfactive.

Sources (APIs académiques ouvertes, gratuites, sans clé) :
  - OpenAlex   : https://api.openalex.org
  - Europe PMC : https://www.ebi.ac.uk/europepmc/webservices/rest

Sorties (dans le dossier ./corpus/) :
  - articles.jsonl : un article par ligne (pour le RAG / embeddings)
  - articles.csv   : même contenu, lisible dans Excel
  - corpus.db      : base SQLite avec recherche plein texte (FTS5)

Uniquement la bibliothèque standard Python (aucune installation requise).
Usage :  python3 collecte_corpus.py --email ton.email@ecole.fr --cible 1000
"""

import argparse
import csv
import html
import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# 1. Thèmes de recherche : chaque thème couvre un besoin de l'appli
# ---------------------------------------------------------------------------
THEMES = {
    # Souvenir -> odeur
    "memoire_olfactive": [
        "odor-evoked autobiographical memory",
        "olfactory memory emotion",
        "Proust effect odor memory",
    ],
    "emotion_odeur": [
        "odor emotion valence arousal",
        "fragrance mood wellbeing",
        "odor hedonic perception",
    ],
    # Odeur -> descripteurs -> molécules
    "descripteurs_odeur": [
        "odor descriptors semantic space",
        "odor character prediction molecular structure",
        "principal odor map machine learning olfaction",
        "structure odor relationship QSAR",
    ],
    # Comment les ingrédients se combinent
    "melanges_accords": [
        "odor mixture perception blending",
        "perceptual interaction odorant mixtures",
        "fragrance accord perception",
        "configural perception odor mixtures",
        "odor masking suppression mixtures",
    ],
    # Formulation, volatilité, pyramide tête / cœur / fond
    "formulation_parfum": [
        "perfume formulation",
        "fragrance top middle base notes evaporation",
        "perfume volatility diffusion headspace",
        "fragrance release kinetics",
        "perfumery design odor value",
    ],
    # Familles olfactives utilisées dans les pistes
    "famille_vert_pluie": [
        "petrichor geosmin odor",
        "green leaf volatiles odor",
        "marine ozonic fragrance calone",
    ],
    "famille_florale": [
        "jasmine volatile compounds aroma",
        "white flowers scent composition",
        "frangipani plumeria floral volatiles",
        "rose essential oil odor",
    ],
    "famille_boisee_musc": [
        "woody odorants sandalwood vetiver",
        "musk odorants perception",
        "cedarwood essential oil odor",
    ],
    # Perception humaine, seuils, intensité
    "seuils_intensite": [
        "odor detection threshold",
        "perceived odor intensity concentration",
        "olfactory sensitivity individual differences",
    ],
    # Évaluation sensorielle et préférences consommateurs
    "evaluation_sensorielle": [
        "sensory evaluation fragrance panel",
        "consumer fragrance preference",
        "fragrance liking culture",
    ],
    # Liens transmodaux (utile pour les images / couleurs des cartes)
    "transmodal": [
        "crossmodal correspondences odor color",
        "odor visual association",
    ],
    # Sécurité et réglementation
    "securite_ifra": [
        "fragrance allergens contact dermatitis",
        "fragrance ingredient safety assessment",
    ],
}

# Un article doit contenir au moins un de ces mots pour être gardé
MOTS_PERTINENCE = re.compile(
    r"\b(odou?r\w*|olfact\w*|fragran\w*|perfum\w*|scent\w*|aroma\w*|smell\w*|"
    r"odorant\w*|volatile\w*)\b",
    re.IGNORECASE,
)

# Mots forts : parfum, odeur, olfaction (pas « aroma » seul, trop utilisé en agroalimentaire)
MOTS_FORTS = re.compile(r"\b(odou?r\w*|olfact\w*|fragran\w*|perfum\w*|scent\w*|smell\w*)", re.IGNORECASE)
MOTS_PARFUM = re.compile(r"\b(fragran\w*|perfum\w*|cologne|eau de)", re.IGNORECASE)

# Sujets hors cible quand ils sont dans le titre : animaux, agriculture, génétique...
TITRE_EXCLU = re.compile(
    r"\b(drosophila|mosquito\w*|insect\w*|mice|mouse|rats?|zebrafish|fish|larva\w*|"
    r"bacteri\w*|microb\w*|genom\w*|gene|cultivar\w*|crop\w*|grain\w*|livestock|"
    r"pig\w*|cattle|poultry|wastewater|sewage|landfill|manure|repellent\w*)\b",
    re.IGNORECASE)
# Alimentaire : exclu sauf si l'article parle aussi de parfum
TITRE_ALIMENTAIRE = re.compile(
    r"\b(wine\w*|beer\w*|tea|coffee|oils?|meat|cheese|milk|dairy|juice|fruit\w*|"
    r"food\w*|flavou?r\w*|cooking|cooked|baked|roast\w*|rice|honey|chocolate|cocoa)\b",
    re.IGNORECASE)


def nettoyer(texte):
    """Retire le HTML (&lt;i&gt;, <sup>...) des titres et résumés."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(texte or ""))).strip()


def pertinent(titre, resume):
    """Garde les articles qui parlent vraiment d'odeurs chez l'humain ou de parfumerie."""
    if TITRE_EXCLU.search(titre):
        return False
    sans_huiles_ess = re.sub(r"essential oils?", "", titre, flags=re.IGNORECASE)  # matières de parfumerie
    if TITRE_ALIMENTAIRE.search(sans_huiles_ess) and not MOTS_PARFUM.search(f"{titre} {resume}"):
        return False
    # Un mot fort dans le titre, ou au moins 3 dans le résumé
    return bool(MOTS_FORTS.search(titre)) or len(MOTS_FORTS.findall(resume)) >= 3


UA = "Givaudan-hackathon-corpus/1.0"


# ---------------------------------------------------------------------------
# 2. Outils
# ---------------------------------------------------------------------------
def get_json(url, tentatives=3):
    for i in range(tentatives):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # réseau, quota, etc.
            print(f"    ! erreur ({e}), nouvel essai dans {2 ** i}s")
            time.sleep(2 ** i)
    return None


def normaliser_doi(doi):
    if not doi:
        return ""
    return doi.lower().replace("https://doi.org/", "").strip()


def cle_titre(titre):
    return re.sub(r"[^a-z0-9]", "", (titre or "").lower())[:120]


def abstract_openalex(index_inverse):
    """OpenAlex stocke le résumé en index inversé : on le reconstruit."""
    if not index_inverse:
        return ""
    positions = []
    for mot, pos in index_inverse.items():
        for p in pos:
            positions.append((p, mot))
    return " ".join(m for _, m in sorted(positions))


# ---------------------------------------------------------------------------
# 3. Collecte
# ---------------------------------------------------------------------------
def chercher_openalex(requete, n, email):
    params = {
        "search": requete,
        "filter": "has_abstract:true,type:article",
        "per-page": min(n, 200),
        "mailto": email,
    }
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    data = get_json(url)
    articles = []
    for w in (data or {}).get("results", []):
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        oa = w.get("open_access") or {}
        articles.append({
            "titre": w.get("title") or "",
            "resume": abstract_openalex(w.get("abstract_inverted_index")),
            "annee": w.get("publication_year"),
            "revue": src.get("display_name") or "",
            "auteurs": "; ".join(
                (a.get("author") or {}).get("display_name", "")
                for a in (w.get("authorships") or [])[:10]
            ),
            "doi": normaliser_doi(w.get("doi")),
            "citations": w.get("cited_by_count") or 0,
            "acces_libre": bool(oa.get("is_oa")),
            "url": oa.get("oa_url") or w.get("doi") or w.get("id"),
            "source_api": "openalex",
            "id_source": w.get("id"),
        })
    return articles


def chercher_europepmc(requete, n):
    params = {
        "query": f'({requete}) AND HAS_ABSTRACT:y',
        "format": "json",
        "resultType": "core",
        "pageSize": min(n, 100),
    }
    url = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
           + urllib.parse.urlencode(params))
    data = get_json(url)
    articles = []
    for r in ((data or {}).get("resultList") or {}).get("result", []):
        journal = ((r.get("journalInfo") or {}).get("journal") or {})
        pmcid = r.get("pmcid")
        articles.append({
            "titre": r.get("title") or "",
            "resume": re.sub(r"<[^>]+>", "", r.get("abstractText") or ""),
            "annee": int(r["pubYear"]) if str(r.get("pubYear", "")).isdigit() else None,
            "revue": journal.get("title") or "",
            "auteurs": r.get("authorString") or "",
            "doi": normaliser_doi(r.get("doi")),
            "citations": r.get("citedByCount") or 0,
            "acces_libre": r.get("isOpenAccess") == "Y",
            "url": (f"https://europepmc.org/article/PMC/{pmcid}" if pmcid
                    else f"https://europepmc.org/article/{r.get('source')}/{r.get('id')}"),
            "source_api": "europepmc",
            "id_source": f"{r.get('source')}:{r.get('id')}",
        })
    return articles


def collecter(cible, email):
    nb_requetes = sum(len(q) for q in THEMES.values())
    # On récupère plus que nécessaire : doublons et hors-sujet seront retirés
    # Filtre plus strict : on récupère environ 3 fois la cible avant tri
    par_requete = max(40, int(cible * 3 / nb_requetes / 2))
    print(f"{nb_requetes} requêtes, ~{par_requete} résultats par requête et par source\n")

    corpus, vus_doi, vus_titre = [], set(), set()
    stats = {"hors_sujet": 0, "doublons": 0, "resume_court": 0}

    for theme, requetes in THEMES.items():
        for req in requetes:
            print(f"[{theme}] {req}")
            lots = chercher_openalex(req, par_requete, email)
            time.sleep(0.2)
            lots += chercher_europepmc(req, par_requete)
            time.sleep(0.2)
            for a in lots:
                a["titre"], a["resume"] = nettoyer(a["titre"]), nettoyer(a["resume"])
                if len(a["resume"]) < 300:
                    stats["resume_court"] += 1
                    continue
                if not pertinent(a["titre"], a["resume"]):
                    stats["hors_sujet"] += 1
                    continue
                kt = cle_titre(a["titre"])
                if (a["doi"] and a["doi"] in vus_doi) or kt in vus_titre:
                    stats["doublons"] += 1
                    # on note le thème supplémentaire sur l'article existant
                    for b in corpus:
                        if (a["doi"] and b["doi"] == a["doi"]) or cle_titre(b["titre"]) == kt:
                            if theme not in b["themes"]:
                                b["themes"].append(theme)
                            break
                    continue
                if a["doi"]:
                    vus_doi.add(a["doi"])
                vus_titre.add(kt)
                a["themes"] = [theme]
                a["requete"] = req
                corpus.append(a)
            print(f"    -> total : {len(corpus)}")

    # S'il y a trop d'articles : on garde les plus cités dans chaque thème,
    # pour conserver un équilibre entre les thèmes.
    if len(corpus) > cible:
        par_theme = {}
        for a in corpus:
            par_theme.setdefault(a["themes"][0], []).append(a)
        quota = cible // len(par_theme)
        garde = []
        for lst in par_theme.values():
            lst.sort(key=lambda x: x["citations"], reverse=True)
            garde += lst[:quota]
        reste = sorted((a for a in corpus if a not in garde),
                       key=lambda x: x["citations"], reverse=True)
        corpus = garde + reste[: cible - len(garde)]

    for i, a in enumerate(corpus, 1):
        a["id"] = f"ART{i:04d}"
    return corpus, stats


# ---------------------------------------------------------------------------
# 4. Export
# ---------------------------------------------------------------------------
CHAMPS = ["id", "titre", "resume", "annee", "revue", "auteurs", "doi",
          "citations", "acces_libre", "url", "themes", "requete",
          "source_api", "id_source"]


def exporter(corpus, dossier):
    os.makedirs(dossier, exist_ok=True)

    with open(os.path.join(dossier, "articles.jsonl"), "w", encoding="utf-8") as f:
        for a in corpus:
            f.write(json.dumps({k: a[k] for k in CHAMPS}, ensure_ascii=False) + "\n")

    with open(os.path.join(dossier, "articles.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CHAMPS, delimiter=";")
        w.writeheader()
        for a in corpus:
            row = {k: a[k] for k in CHAMPS}
            row["themes"] = ", ".join(a["themes"])
            w.writerow(row)

    chemin_db = os.path.join(dossier, "corpus.db")
    if os.path.exists(chemin_db):
        os.remove(chemin_db)
    db = sqlite3.connect(chemin_db)
    db.execute("""CREATE TABLE articles (
        id TEXT PRIMARY KEY, titre TEXT, resume TEXT, annee INTEGER, revue TEXT,
        auteurs TEXT, doi TEXT, citations INTEGER, acces_libre INTEGER, url TEXT,
        themes TEXT, requete TEXT, source_api TEXT, id_source TEXT)""")
    db.executemany(
        f"INSERT INTO articles VALUES ({','.join('?' * len(CHAMPS))})",
        [tuple(", ".join(a[k]) if k == "themes" else a[k] for k in CHAMPS) for a in corpus],
    )
    # Recherche plein texte : SELECT * FROM recherche WHERE recherche MATCH 'jasmine'
    db.execute("CREATE VIRTUAL TABLE recherche USING fts5(id UNINDEXED, titre, resume)")
    db.execute("INSERT INTO recherche SELECT id, titre, resume FROM articles")
    db.commit()
    db.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--email", required=True,
                   help="ton email (demandé poliment par OpenAlex, accès plus rapide)")
    p.add_argument("--cible", type=int, default=1000)
    p.add_argument("--sortie", default="corpus")
    args = p.parse_args()

    corpus, stats = collecter(args.cible, args.email)
    exporter(corpus, args.sortie)

    print("\n=== Résumé ===")
    print(f"Articles gardés      : {len(corpus)}")
    print(f"Retirés (hors sujet) : {stats['hors_sujet']}")
    print(f"Retirés (doublons)   : {stats['doublons']}")
    print(f"Retirés (sans résumé): {stats['resume_court']}")
    themes = {}
    for a in corpus:
        for t in a["themes"]:
            themes[t] = themes.get(t, 0) + 1
    for t, n in sorted(themes.items(), key=lambda x: -x[1]):
        print(f"  {t:25s} {n}")
    print(f"\nFichiers écrits dans ./{args.sortie}/")


if __name__ == "__main__":
    main()
