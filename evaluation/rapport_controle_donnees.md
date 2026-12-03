# Rapport de contrôle des données : 2026-12-02

Modèle : `ministral-3:8b` · cache généré le 2026-12-01

## Erreurs détectées

- Catalogue : 0 erreur(s) sur 157 ingrédients
- Corpus : 0 erreur(s) sur 1000 articles
- Réponses : 6 réponse(s) à revoir sur 16
- Faux rejets : 30 ingrédient(s) existant(s) rejeté(s) à tort par le moteur

## Indicateurs des pistes

| Indicateur | Valeur |
|---|---|
| souvenirs_testes | 16 |
| reponses_valides_% | 62.5 |
| souvenirs_sans_piste_% | 18.8 |
| pistes_produites | 39 |
| pistes_conformes_% | 100.0 |
| matieres_avec_source_% | 48.6 |
| catalogue_utilise_% | 42.7 |
| familles_dominantes_distinctes | 11 |
| ingredients_rejetes | 30 |
| faux_rejets | 30 |
| faux_rejets_% | 100.0 |
| faux_rejets_corriges_depuis | 18 |
| faux_rejets_encore_presents | 12 |

## Indicateurs du corpus

| Indicateur | Valeur |
|---|---|
| nb_articles | 1000 |
| acces_libre_% | 74.2 |
| avec_doi_% | 96.4 |
| annee_mediane | 2020.0 |
| depuis_2015_% | 70.4 |
| par_source | {'openalex': 757, 'europepmc': 243} |

## Performance

| Mesure | n | Médiane (s) | p90 (s) | Max (s) | Sous 120 s |
|---|---|---|---|---|---|
| /ask | 22 | 57.7 | 62.7 | 176.6 | 95.5 % |
| /ask_photo | 7 | 93.9 | 162.2 | 162.2 | 85.7 % |
| avec pistes (tester_pistes.sh) | 2 | 129.0 | 133 | 133 | 0.0 % |

## Réponses à revoir

- La cuisine de ma grand-mère le dimanche matin, une brioche qui sort du four, du  → 0 piste(s) au lieu de 2 à 3
- Une balade en forêt en octobre après une averse, les feuilles mortes, la mousse, → plusieurs pistes ont la même dominante : Herbal - Agrestic
- Un temple à Kyoto au printemps, les cerisiers en fleurs, l'encens qui brûle douc → 0 piste(s) au lieu de 2 à 3
- Une plage à Tahiti, le monoï sur la peau, les fleurs de tiaré, l'eau turquoise e → brief absent
- Une crique en Grèce l'après-midi, un figuier au-dessus de nous, les feuilles cha → 0 piste(s) au lieu de 2 à 3
- Un jardin anglais en juin, des roses partout, l'herbe fraîchement coupée, une po → plusieurs pistes ont la même dominante : Green

Tests : 17/17 réussis.