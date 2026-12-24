# CLAUDE.md — Règles du cours `python_ds`

## Validation des QCM et exercices numériques (`outils.plido.net`)

**Règle stricte : ne JAMAIS écrire les bonnes réponses de QCM ni les valeurs numériques attendues des `check()` en dur dans les notebooks de ce dépôt public.**

### 1. Dans chaque notebook (`section_XX_*.ipynb`)
- Importer le client dans la cellule d'initialisation :
  ```python
  from qcm_client import qcm, check, login_widget, ma_progression
  ```
- Le login étudiant est saisi une fois dans `section_01_numpy_foundations.ipynb` via `login_widget()` (sauvegardé dans `.qcm_login`, ignoré par git).
- **QCM** : appeler uniquement par identifiant :
  ```python
  qcm("sXX_qYY")
  ```
  *(L'énoncé, les options, la bonne réponse et l'explication sont servis et validés par `http://outils.plido.net/qcm`.)*
- **Exercices numériques (`check`)** :
  - Si la valeur attendue est une constante (nombre, booléen, chaîne, tuple/liste fixe) : appeler **`check("sXX_cYY", variable_etudiant)`** (2 arguments seulement, sans valeur attendue).
  - Uniquement pour les tableaux NumPy ou valeurs calculées dynamiquement : `check("nom", valeur, attendu, tol=...)` reste toléré (le client remonte automatiquement le résultat au serveur).

### 2. Ajouter / modifier un QCM ou un `check` (dépôt privé `../python_ds_qcm_server`)
Les réponses vivent **exclusivement** dans le dépôt privé `../python_ds_qcm_server` (`github.com:ltn22/python_ds_qcm_server.git`) :
1. Ajouter l'entrée dans `../python_ds_qcm_server/qcm_bank.json` (clé `"sXX_qYY"`) ou `../python_ds_qcm_server/checks_bank.json` (clé `"sXX_cYY"`).
2. Commiter et pousser dans `../python_ds_qcm_server`.
3. Déployer sur `outils.plido.net` :
   ```bash
   scp ../python_ds_qcm_server/qcm_bank.json ../python_ds_qcm_server/checks_bank.json outils.plido.net:~/qcm-server/
   ssh outils.plido.net "pkill -f '/home/laurent/qcm-server/server.py' || true"
   # systemd (qcm-server.service, Restart=always) relance automatiquement en 3 s
   ```
4. Ne jamais commiter `qcm_results.db*` ni `admin_key.txt` (la clé admin reste uniquement dans `~/qcm-server/admin_key.txt` sur le serveur).
