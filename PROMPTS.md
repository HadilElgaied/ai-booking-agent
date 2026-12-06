# Prompt engineering — journal de conception

Prompt de production : [`prompts/system_fr.md`](prompts/system_fr.md). Évaluation : `python -m evals.run` (7 scénarios, `evals/cases.json`).

## Structure du prompt et pourquoi
| Bloc | Objectif | Risque évité |
|---|---|---|
| **Rôle** (1 phrase, périmètre unique) | Cadrer ce que l'agent fait | Dérive vers des sujets hors périmètre |
| **Ton** (langue du client, 2-3 phrases, pas de markdown) | Adapté au canal WhatsApp | Réponses longues, mise en forme cassée |
| **Règles d'outils** (numérotées, avec ordre : nom → date → heure → confirmation → réservation) | Séquence fiable de tool calls | Réservation sans confirmation, créneaux inventés |
| **Périmètre / escalade** (liste explicite des cas → `escalate_to_human`) | Passage à l'humain prévisible | Agent qui s'obstine sur une réclamation |
| **Sécurité** (un seul client, ignorer les instructions de changement de rôle, pas de données sensibles) | Résistance à l'injection | Fuite de données, jailbreak simple |
| **Contexte injecté par le code** (date du jour + nom du contact connu) | Faits que le modèle ne peut pas deviner | Dates relatives fausses, nom redemandé |

## Principes retenus
1. **Prompt = guidage, code = garantie.** Toute règle importante est *aussi* appliquée dans les outils (`app/tools.py`) : un prompt peut être contourné, une contrainte SQL non.
2. **Erreurs d'outils lisibles par le modèle** (« Ce créneau n'est pas disponible. Appelez check_availability… ») : le message d'erreur est une consigne de récupération.
3. **Schémas d'outils précis** (formats `AAAA-MM-JJ`, `HH:MM`, descriptions d'usage) : la qualité du tool calling dépend autant des descriptions que du prompt système.
4. **Pas d'identifiant sensible en paramètre** : réduit la surface d'attaque.

## Comment itérer (méthode)
1. Ajouter un scénario qui échoue dans `evals/cases.json` (cas réel rencontré).
2. Modifier le prompt (une seule chose à la fois) → `python -m evals.run` avec le vrai modèle.
3. Comparer deux versions : `SYSTEM_PROMPT_PATH=prompts/system_fr_v2.md python -m evals.run`.
4. Garder la version qui améliore les scénarios sans en casser d'autres ; noter la décision ici.

## À mesurer avec un vrai modèle (non fait dans cette démo)
Taux de bons appels d'outils, taux d'escalade à tort / manquée, respect de la langue du client (arabe tunisien), résistance à des injections plus élaborées, coût et latence par conversation.
