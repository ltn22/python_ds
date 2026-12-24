"""
qcm_client.py — Client léger pour la validation des QCM et exercices numériques sur outils.plido.net.

- L'étudiant entre son login une seule fois dans la Section 1 via `login_widget()`
  (enregistré localement dans `.qcm_login`, ignoré par git).
- `qcm("s06_q01")` récupère l'énoncé et les options depuis le serveur et valide la réponse côté serveur.
- `check("s06_c01", valeur)` envoie la valeur calculée au serveur qui la valide sans exposer la réponse attendue.
- `check(nom, valeur, attendu, tol=...)` reste supporté pour les tableaux NumPy dynamiques et remonte le résultat.
"""

import html
import json
import os
import random
import urllib.error
import urllib.request

import ipywidgets as w
from IPython.display import display

SERVER_URL = os.environ.get("QCM_SERVER_URL", "http://outils.plido.net/qcm").rstrip("/")
LOGIN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".qcm_login")

_RELANCES_HUMOUR = [
    "Le compresseur du frigo a plus de constance que cette réponse.",
    "Pas grave, même le capteur Linky se trompe parfois (façon de parler).",
    "Presque ! Enfin... pas vraiment, mais l'intention y était.",
    "Retente ta chance, la maison ne t'en voudra pas.",
]


def get_login():
    """Retourne le login enregistré localement, ou None s'il n'est pas encore défini."""
    if os.path.exists(LOGIN_FILE):
        with open(LOGIN_FILE, "r", encoding="utf-8") as f:
            val = f.read().strip()
            if len(val) >= 2:
                return val
    return None


def set_login(login):
    """Enregistre le login localement et le déclare sur le serveur."""
    login = str(login).strip().lower()
    if len(login) < 2:
        raise ValueError("Le login doit contenir au moins 2 caractères.")
    with open(LOGIN_FILE, "w", encoding="utf-8") as f:
        f.write(login)
    try:
        return _post_json("/api/login", {"login": login})
    except Exception:
        return {"login": login}


def _post_json(endpoint, payload, timeout=8):
    req = urllib.request.Request(
        SERVER_URL + endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json(endpoint, timeout=8):
    with urllib.request.urlopen(SERVER_URL + endpoint, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _to_json_value(v):
    """Convertit proprement les scalaires NumPy / tuples en types JSON natifs."""
    if v is Ellipsis:
        return None
    if hasattr(v, "item") and callable(v.item):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, tuple):
        return [_to_json_value(x) for x in v]
    if isinstance(v, list):
        return [_to_json_value(x) for x in v]
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    return str(v)


def login_widget():
    """Affiche le formulaire de login étudiant (à appeler au début de la Section 1)."""
    actuel = get_login() or ""
    champ = w.Text(
        value=actuel,
        placeholder="ex. prenom.nom ou pnom",
        description="👤 Login :",
        layout=w.Layout(width="340px"),
    )
    bouton = w.Button(description="Enregistrer", button_style="primary", icon="check")
    sortie = w.Output()

    def _afficher_statut(res, login_val):
        sortie.clear_output()
        with sortie:
            if "total_solved" in res:
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
                    f"✅ Connecté en tant que <b>{res['login']}</b> — Progression : "
                    f"<b>{res['total_solved']}/{res['total_questions']}</b> QCM · "
                    f"<b>{res.get('checks_solved', 0)}/{res.get('checks_total', 0)}</b> exercices validés.</div>"
                ))
            else:
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                    f"⚠️ Login <b>{login_val}</b> enregistré localement (serveur momentanément injoignable).</div>"
                ))

    def on_click(_):
        val = champ.value.strip().lower()
        if len(val) < 2:
            sortie.clear_output()
            with sortie:
                display(w.HTML(
                    "<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    "❌ Entre un login d'au moins 2 caractères (lettres, chiffres, point ou tiret).</div>"
                ))
            return
        res = set_login(val)
        _afficher_statut(res, val)

    bouton.on_click(on_click)
    display(w.VBox([
        w.HTML("<b>🔐 Identification étudiant</b> — ton login sert à enregistrer ta progression sur tous les notebooks (Sections 1 à 14)."),
        w.HBox([champ, bouton]),
        sortie,
    ]))
    if actuel:
        try:
            _afficher_statut(_get_json(f"/api/progress/{actuel}"), actuel)
        except Exception:
            _afficher_statut({}, actuel)


def qcm(question_id, question=None, options=None):
    """
    Affiche un QCM interactif récupéré et corrigé côté serveur (outils.plido.net).
    Usage recommandé : qcm("s06_q01") — énoncé, options et réponse sont 100 % côté serveur.
    """
    if question is None or options is None:
        try:
            qdata = _get_json(f"/api/qcm/{question_id}")
            question = qdata["question"]
            options = qdata["options"]
        except Exception as e:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                f"❌ Impossible de charger le QCM <code>{question_id}</code> depuis {SERVER_URL} : {e}</div>"
            ))
            return

    choix_courant = {"idx": None}
    cases = []
    lignes_options = []
    verrou = {"actif": False}

    def _make_handler(i):
        def _on_change(change):
            if verrou["actif"]:
                return
            verrou["actif"] = True
            try:
                if change["new"]:
                    choix_courant["idx"] = i
                    for j, cb in enumerate(cases):
                        if j != i and cb.value:
                            cb.value = False
                elif choix_courant["idx"] == i:
                    choix_courant["idx"] = None
            finally:
                verrou["actif"] = False
        return _on_change

    for i, opt in enumerate(options):
        cb = w.Checkbox(
            value=False,
            indent=False,
            layout=w.Layout(width="26px", min_width="26px", margin="2px 4px 2px 0px"),
        )
        cb.observe(_make_handler(i), names="value")
        cases.append(cb)
        lbl = w.HTML(
            f"<div style='line-height:1.4;padding-top:2px'>{opt}</div>",
            layout=w.Layout(flex="1 1 auto"),
        )
        lignes_options.append(w.HBox([cb, lbl], layout=w.Layout(align_items="flex-start", width="100%")))

    valider = w.Button(
        description="Valider ma réponse",
        button_style="info",
        icon="paper-plane",
        layout=w.Layout(width="210px", margin="8px 0 0 0"),
    )
    sortie = w.Output()
    titre = w.HTML(f"<b>❓ [{question_id}] {question}</b>")

    def on_submit(_):
        sortie.clear_output()
        with sortie:
            login = get_login()
            if not login:
                display(w.HTML(
                    "<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                    "⚠️ <b>Login manquant !</b> Entre d'abord ton login dans la Section 1 (ou exécute <code>login_widget()</code>).</div>"
                ))
                return
            if choix_courant["idx"] is None:
                display(w.HTML(
                    "<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                    "⚠️ Sélectionne d'abord une réponse avant de valider.</div>"
                ))
                return
            choice = choix_courant["idx"]
            try:
                res = _post_json("/api/submit", {
                    "login": login,
                    "question_id": question_id,
                    "choice": choice,
                })
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", errors="replace")
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    f"❌ Erreur serveur ({e.code}) : {msg}</div>"
                ))
                return
            except Exception as e:
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    f"❌ Impossible de joindre le serveur ({SERVER_URL}) : {e}</div>"
                ))
                return

            sec_done = res.get("section_done", res["section_solved"])
            sec_all = res.get("section_all", res["section_total"])
            score_txt = (
                f"<div style='margin-top:6px;font-size:0.88em;opacity:0.85'>"
                f"📊 Section {res['section'].upper()} : <b>{sec_done}/{sec_all}</b> "
                f"(essai n°{res['attempts']})</div>"
            )
            if res.get("ok"):
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
                    f"✅ <b>Correct !</b> {res.get('explication', '')}{score_txt}</div>"
                ))
            else:
                humour = random.choice(_RELANCES_HUMOUR)
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    f"❌ <b>Pas tout à fait.</b> {humour}<br>"
                    f"<i>Indice : réessaie ou relis la section juste au-dessus.</i>{score_txt}</div>"
                ))

    valider.on_click(on_submit)
    display(w.VBox([titre, *lignes_options, valider, sortie], layout=w.Layout(width="100%")))


def check(nom_ou_id, valeur, attendu=None, tol=1e-6):
    """
    Vérifie un résultat numérique / de code :
    - Mode serveur (recommandé, 2 arguments) : check("s06_c01", valeur)
      -> la valeur attendue est stockée uniquement sur outils.plido.net.
    - Mode local (3+ arguments, ex. tableaux NumPy) : check(nom, valeur, attendu, tol=...)
      -> vérifie localement et remonte le résultat au serveur si un login est actif.
    """
    # Mode serveur : 2 arguments seulement (attendu is None)
    if attendu is None:
        login = get_login()
        if not login:
            display(w.HTML(
                "<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                "⚠️ <b>Login manquant !</b> Entre d'abord ton login dans la Section 1 (ou exécute <code>login_widget()</code>).</div>"
            ))
            return
        if valeur is Ellipsis:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                f"⏳ Complète d'abord la variable pour <code>{nom_ou_id}</code> (elle vaut encore <code>...</code>).</div>"
            ))
            return
        try:
            res = _post_json("/api/check", {
                "login": login,
                "check_id": nom_ou_id,
                "value": _to_json_value(valeur),
            })
        except Exception as e:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                f"❌ Erreur serveur lors de la vérification de <code>{nom_ou_id}</code> : {e}</div>"
            ))
            return

        nom = res.get("nom", nom_ou_id)
        sec = res.get("section", "").upper()
        sec_done = res.get("section_done", res.get("checks_solved", 0))
        sec_all = res.get("section_all", res.get("checks_total", 0))
        if res.get("ok"):
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
                f"✅ <b>{nom}</b> correct : <code>{valeur}</code> "
                f"<span style='font-size:0.85em;opacity:0.85'>(Section {sec} : <b>{sec_done}/{sec_all}</b>)</span></div>"
            ))
        else:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                f"❌ <b>{nom}</b> incorrect. Ta valeur : <code>{valeur}</code> — vérifie ton calcul et réessaie !</div>"
            ))
        return

    # Mode local (tableaux NumPy ou expressions dynamiques)
    try:
        import numpy as np
        if isinstance(attendu, np.ndarray) and isinstance(valeur, np.ndarray):
            ok = (valeur.shape == attendu.shape) and bool(np.allclose(valeur, attendu, atol=tol))
        elif isinstance(attendu, (int, float)) and not isinstance(attendu, bool) and isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
            ok = abs(valeur - attendu) <= tol
        else:
            ok = valeur == attendu
    except Exception:
        ok = False

    # Remontée silencieuse au serveur si connecté
    login = get_login()
    if login:
        try:
            _post_json("/api/check_report", {"login": login, "nom": str(nom_ou_id), "ok": bool(ok)}, timeout=3)
        except Exception:
            pass

    val_s = html.escape(str(valeur))
    att_s = html.escape(str(attendu))
    if ok:
        display(w.HTML(
            f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
            f"✅ <b>{html.escape(str(nom_ou_id))}</b> correct : <code>{val_s}</code></div>"
        ))
    else:
        display(w.HTML(
            f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
            f"❌ <b>{html.escape(str(nom_ou_id))}</b> incorrect. Ta valeur : <code>{val_s}</code> — attendu proche de <code>{att_s}</code>.</div>"
        ))


def ma_progression():
    """Affiche la progression globale et par section de l'étudiant connecté."""
    login = get_login()
    if not login:
        print("⚠️ Aucun login enregistré. Exécute login_widget() d'abord.")
        return
    res = _get_json(f"/api/progress/{login}")
    q_pct = res["total_solved"] / max(1, res["total_questions"]) * 100.0
    c_pct = res.get("checks_solved", 0) / max(1, res.get("checks_total", 1)) * 100.0
    lignes = [
        f"<div style='padding:10px;border-radius:8px;background:#eef5ff;border:1px solid #b6d4fe;color:#084298'>"
        f"<b>📊 Progression de {res['login']}</b> — "
        f"QCM : <b>{res['total_solved']}/{res['total_questions']}</b> ({q_pct:.0f} %) · "
        f"Exercices : <b>{res.get('checks_solved', 0)}/{res.get('checks_total', 0)}</b> ({c_pct:.0f} %) · "
        f"1er essai QCM : <b>{res['first_try_rate']:.0f} %</b></div><br>"
    ]
    cells = []
    for sec, info in sorted(res["by_section"].items()):
        tot = info["total"] + info.get("checks_total", 0)
        sol = info["solved"] + info.get("checks_solved", 0)
        bg = "#d4edda" if sol == tot and tot > 0 else ("#fff3cd" if sol > 0 else "#f8f9fa")
        cells.append(
            f"<td style='padding:4px 8px;border:1px solid #ccc;background:{bg};text-align:center'>"
            f"<b>{sec.upper()}</b><br>Q:{info['solved']}/{info['total']}<br>C:{info.get('checks_solved',0)}/{info.get('checks_total',0)}</td>"
        )
    lignes.append("<table style='border-collapse:collapse'><tr>" + "".join(cells) + "</tr></table>")
    display(w.HTML("".join(lignes)))
