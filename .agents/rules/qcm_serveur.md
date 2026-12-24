---
trigger: always_on
---

# Règle QCM & Checks côté serveur (`outils.plido.net`)

Pour toute création ou modification de notebook dans `python_ds` :
1. **Ne jamais mettre** `correct=`, `explication=`, ni de valeur attendue constante de `check()` dans les notebooks publics.
2. Importer `from qcm_client import qcm, check, login_widget, ma_progression` et utiliser :
   - `qcm("sXX_qYY")` pour les QCM,
   - `check("sXX_cYY", valeur)` pour les vérifications numériques/constantes.
3. Ajouter les énoncés et réponses correspondantes dans le dépôt privé `../python_ds_qcm_server` (`qcm_bank.json` / `checks_bank.json`), puis déployer par `scp` sur `outils.plido.net:~/qcm-server/` et relancer `server.py` (auto-relancé par `systemd`).
