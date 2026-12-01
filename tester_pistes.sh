#!/bin/bash
# Teste les pistes de parfum de bout en bout, en une seule commande.
# Usage (dans rag-g24, avec le .venv activé) :   bash tester_pistes.sh
# Le script : vérifie le code, libère le port 8000, lance l'API,
# envoie un souvenir de test, affiche les pistes, puis arrête l'API.

PORT=8000
cd "$(dirname "$0")"

echo "=== 1. Vérification du code ==="
if [ "$(grep -c pistes api.py)" -lt 5 ] || [ ! -f pistes.py ]; then
  echo "ERREUR : api.py n'est pas la nouvelle version (ou pistes.py manque)."
  echo "Remplace api.py, config.py et pixabay.py par les fichiers envoyés dans le chat."
  exit 1
fi
if [ ! -f .env ]; then
  echo "ERREUR : fichier .env introuvable dans $(pwd)"; exit 1
fi
set -a; source .env; set +a
if [ -z "$API_KEY" ]; then echo "ERREUR : API_KEY absente du fichier .env"; exit 1; fi
echo "OK"

echo "=== 2. Libération du port $PORT ==="
PIDS=$(lsof -ti :$PORT)
if [ -n "$PIDS" ]; then
  echo "Arrêt des processus qui occupent le port : $PIDS"
  kill -9 $PIDS 2>/dev/null
  sleep 2
fi
if [ -n "$(lsof -ti :$PORT)" ]; then
  echo "ERREUR : le port $PORT est encore occupé. Ferme l'API dans VS Code ou dans tes autres terminaux, puis relance."
  exit 1
fi
echo "OK"

echo "=== 3. Démarrage de l'API (journal dans api.log) ==="
python -m uvicorn api:app --port $PORT --env-file .env > api.log 2>&1 &
API_PID=$!
for i in $(seq 1 60); do
  if curl -s http://localhost:$PORT/health > /dev/null; then break; fi
  if ! kill -0 $API_PID 2>/dev/null; then
    echo "ERREUR : l'API s'est arrêtée au démarrage. Fin du journal :"; tail -20 api.log; exit 1
  fi
  sleep 1
done
curl -s http://localhost:$PORT/health; echo

echo "=== 4. Envoi du souvenir de test (1 à 2 minutes) ==="
DEBUT=$(date +%s)
CODE=$(curl -s -o reponse.json -w "%{http_code}" --max-time 300 \
  -X POST http://localhost:$PORT/ask \
  -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
  -d '{"question": "La fraîcheur après une averse d été, sur la terrasse en bois de mes grands-parents. Je me sentais apaisée.", "forcer": true}')
echo "Code HTTP : $CODE   Durée : $(( $(date +%s) - DEBUT )) s"

echo "=== 5. Résultat ==="
python - <<'EOF'
import json
try:
    r = json.load(open("reponse.json"))
except Exception:
    print("Réponse illisible :", open("reponse.json").read()[:500]); raise SystemExit
a = r.get("answer")
if not isinstance(a, dict):
    texte = str(a)
    print(f"Le modèle n'a pas renvoyé un JSON complet ({len(texte)} caractères).")
    print("Fin de sa réponse :", texte[-400:]); raise SystemExit
print("Signature   :", (a.get("signature") or {}).get("nom"))
print("Roue        :", ", ".join(f"{r['famille']} {r['pourcentage']} %" for r in a.get("roue") or []))
for niv in ("tete", "coeur", "fond"):
    print(f"Profil {niv:5} :", ", ".join(i.get("ingredient", "?") for i in (a.get("profil") or {}).get(niv) or []))
print("Brief       :", (a.get("brief") or "")[:200])
print("\n--- Section pistes ---")
for p in a.get("pistes", []):
    print(f"\nPiste {p['lettre']} : {p['nom']}")
    print("  Citation    :", p["citation"])
    print("  Composition :", ", ".join(f"{c['famille']} {c['pourcentage']} %" for c in p["composition"]))
    for m in p["detail_matieres"]:
        print(f"  - {m['nom']} ({m['famille']}, {m['role']}, {m['niveau']}) sources : {m['sources']}")
print("\nLimites catalogue :", a.get("limites_catalogue"))
print("Limites pistes    :", a.get("limites_pistes"))
articles = [s["chapter"] for s in r.get("sources", []) if s["chapter"].startswith("ART")]
print("Articles utilisés :", articles or "aucun")
EOF

echo
echo "=== Erreurs éventuelles dans le journal de l'API ==="
grep -A 15 -E "Traceback|ERROR" api.log | tail -25 || true

kill $API_PID 2>/dev/null
echo "API arrêtée. Pour la relancer normalement : python -m uvicorn api:app --port $PORT --env-file .env"
