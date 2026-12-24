"""
qcm_client.py — Lightweight client for validating quizzes and numerical exercises on outils.plido.net.

- The student enters their login only once in Section 1 via `login_widget()`
  (saved locally in `.qcm_login`, ignored by git).
- `qcm("s06_q01")` fetches the question and options from the server and validates the answer on the server side.
- `check("s06_c01", value)` sends the computed value to the server, which validates it without exposing the expected answer.
- `check(name, value, expected, tol=...)` is still supported for dynamic NumPy arrays and reports the result.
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
LANG = "en"  # language of the quizzes and messages requested from the server
LOGIN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".qcm_login")

_HUMOROUS_NUDGES = [
    "The fridge compressor is more consistent than that answer.",
    "No worries, even the Linky sensor gets it wrong sometimes (so to speak).",
    "Almost! Well... not really, but the intention was there.",
    "Try again, the house won't hold it against you.",
]


def get_login():
    """Returns the locally saved login, or None if it is not set yet."""
    if os.path.exists(LOGIN_FILE):
        with open(LOGIN_FILE, "r", encoding="utf-8") as f:
            val = f.read().strip()
            if len(val) >= 2:
                return val
    return None


def set_login(login):
    """Saves the login locally and registers it on the server."""
    login = str(login).strip().lower()
    if len(login) < 2:
        raise ValueError("The login must contain at least 2 characters.")
    with open(LOGIN_FILE, "w", encoding="utf-8") as f:
        f.write(login)
    try:
        return _post_json("/api/login", {"login": login})
    except Exception:
        return {"login": login}


def _post_json(endpoint, payload, timeout=8):
    req = urllib.request.Request(
        SERVER_URL + endpoint,
        data=json.dumps({**payload, "lang": LANG}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json(endpoint, timeout=8):
    with urllib.request.urlopen(SERVER_URL + endpoint, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _to_json_value(v):
    """Cleanly converts NumPy scalars / tuples into native JSON types."""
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
    """Displays the student login form (to be called at the start of Section 1)."""
    current = get_login() or ""
    field = w.Text(
        value=current,
        placeholder="e.g. firstname.lastname",
        description="👤 Login:",
        layout=w.Layout(width="340px"),
    )
    button = w.Button(description="Save", button_style="primary", icon="check")
    output = w.Output()

    def _show_status(res, login_val):
        output.clear_output()
        with output:
            if "total_solved" in res:
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
                    f"✅ Logged in as <b>{res['login']}</b> — Progress: "
                    f"<b>{res['total_solved']}/{res['total_questions']}</b> quizzes · "
                    f"<b>{res.get('checks_solved', 0)}/{res.get('checks_total', 0)}</b> exercises validated.</div>"
                ))
            else:
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                    f"⚠️ Login <b>{login_val}</b> saved locally (server temporarily unreachable).</div>"
                ))

    def on_click(_):
        val = field.value.strip().lower()
        if len(val) < 2:
            output.clear_output()
            with output:
                display(w.HTML(
                    "<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    "❌ Enter a login of at least 2 characters (letters, digits, dot or hyphen).</div>"
                ))
            return
        res = set_login(val)
        _show_status(res, val)

    button.on_click(on_click)
    display(w.VBox([
        w.HTML("<b>🔐 Student identification</b> — your login is used to record your progress across all the notebooks (Sections 1 to 14)."),
        w.HBox([field, button]),
        output,
    ]))
    if current:
        try:
            _show_status(_get_json(f"/api/progress/{current}"), current)
        except Exception:
            _show_status({}, current)


def qcm(question_id, question=None, options=None):
    """
    Displays an interactive quiz fetched and graded on the server side (outils.plido.net).
    Recommended usage: qcm("s06_q01") — question, options and answer are 100% server-side.
    """
    if question is None or options is None:
        try:
            qdata = _get_json(f"/api/qcm/{question_id}?lang={LANG}")
            question = qdata["question"]
            options = qdata["options"]
        except Exception as e:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                f"❌ Unable to load quiz <code>{question_id}</code> from {SERVER_URL}: {e}</div>"
            ))
            return

    current_choice = {"idx": None}
    checkboxes = []
    option_rows = []
    lock = {"active": False}

    def _make_handler(i):
        def _on_change(change):
            if lock["active"]:
                return
            lock["active"] = True
            try:
                if change["new"]:
                    current_choice["idx"] = i
                    for j, cb in enumerate(checkboxes):
                        if j != i and cb.value:
                            cb.value = False
                elif current_choice["idx"] == i:
                    current_choice["idx"] = None
            finally:
                lock["active"] = False
        return _on_change

    for i, opt in enumerate(options):
        cb = w.Checkbox(
            value=False,
            indent=False,
            layout=w.Layout(width="26px", min_width="26px", margin="2px 4px 2px 0px"),
        )
        cb.observe(_make_handler(i), names="value")
        checkboxes.append(cb)
        lbl = w.HTML(
            f"<div style='line-height:1.4;padding-top:2px'>{opt}</div>",
            layout=w.Layout(flex="1 1 auto"),
        )
        option_rows.append(w.HBox([cb, lbl], layout=w.Layout(align_items="flex-start", width="100%")))

    submit_btn = w.Button(
        description="Submit my answer",
        button_style="info",
        icon="paper-plane",
        layout=w.Layout(width="210px", margin="8px 0 0 0"),
    )
    output = w.Output()
    title = w.HTML(f"<b>❓ [{question_id}] {question}</b>")

    def on_submit(_):
        output.clear_output()
        with output:
            login = get_login()
            if not login:
                display(w.HTML(
                    "<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                    "⚠️ <b>Login missing!</b> First enter your login in Section 1 (or run <code>login_widget()</code>).</div>"
                ))
                return
            if current_choice["idx"] is None:
                display(w.HTML(
                    "<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                    "⚠️ First select an answer before submitting.</div>"
                ))
                return
            choice = current_choice["idx"]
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
                    f"❌ Server error ({e.code}): {msg}</div>"
                ))
                return
            except Exception as e:
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    f"❌ Unable to reach the server ({SERVER_URL}): {e}</div>"
                ))
                return

            sec_done = res.get("section_done", res["section_solved"])
            sec_all = res.get("section_all", res["section_total"])
            score_txt = (
                f"<div style='margin-top:6px;font-size:0.88em;opacity:0.85'>"
                f"📊 Section {res['section'].upper()}: <b>{sec_done}/{sec_all}</b> "
                f"(attempt no. {res['attempts']})</div>"
            )
            if res.get("ok"):
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
                    f"✅ <b>Correct!</b> {res.get('explication', '')}{score_txt}</div>"
                ))
            else:
                nudge = random.choice(_HUMOROUS_NUDGES)
                display(w.HTML(
                    f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                    f"❌ <b>Not quite.</b> {nudge}<br>"
                    f"<i>Hint: try again or re-read the section just above.</i>{score_txt}</div>"
                ))

    submit_btn.on_click(on_submit)
    display(w.VBox([title, *option_rows, submit_btn, output], layout=w.Layout(width="100%")))


def check(name_or_id, value, expected=None, tol=1e-6):
    """
    Checks a numerical / code result:
    - Server mode (recommended, 2 arguments): check("s06_c01", value)
      -> the expected value is stored only on outils.plido.net.
    - Local mode (3+ arguments, e.g. NumPy arrays): check(name, value, expected, tol=...)
      -> checks locally and reports the result to the server if a login is active.
    """
    # Server mode: only 2 arguments (expected is None)
    if expected is None:
        login = get_login()
        if not login:
            display(w.HTML(
                "<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                "⚠️ <b>Login missing!</b> First enter your login in Section 1 (or run <code>login_widget()</code>).</div>"
            ))
            return
        if value is Ellipsis:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#fff3cd;color:#856404'>"
                f"⏳ First complete the variable for <code>{name_or_id}</code> (it is still <code>...</code>).</div>"
            ))
            return
        try:
            res = _post_json("/api/check", {
                "login": login,
                "check_id": name_or_id,
                "value": _to_json_value(value),
            })
        except Exception as e:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                f"❌ Server error while checking <code>{name_or_id}</code>: {e}</div>"
            ))
            return

        name = res.get("nom", name_or_id)
        sec = res.get("section", "").upper()
        sec_done = res.get("section_done", res.get("checks_solved", 0))
        sec_all = res.get("section_all", res.get("checks_total", 0))
        if res.get("ok"):
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
                f"✅ <b>{name}</b> correct: <code>{value}</code> "
                f"<span style='font-size:0.85em;opacity:0.85'>(Section {sec}: <b>{sec_done}/{sec_all}</b>)</span></div>"
            ))
        else:
            display(w.HTML(
                f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
                f"❌ <b>{name}</b> incorrect. Your value: <code>{value}</code> — check your computation and try again!</div>"
            ))
        return

    # Local mode (NumPy arrays or dynamic expressions)
    try:
        import numpy as np
        if isinstance(expected, np.ndarray) and isinstance(value, np.ndarray):
            ok = (value.shape == expected.shape) and bool(np.allclose(value, expected, atol=tol))
        elif isinstance(expected, (int, float)) and not isinstance(expected, bool) and isinstance(value, (int, float)) and not isinstance(value, bool):
            ok = abs(value - expected) <= tol
        else:
            ok = value == expected
    except Exception:
        ok = False

    # Silent report to the server if logged in
    login = get_login()
    if login:
        try:
            _post_json("/api/check_report", {"login": login, "nom": str(name_or_id), "ok": bool(ok)}, timeout=3)
        except Exception:
            pass

    val_s = html.escape(str(value))
    att_s = html.escape(str(expected))
    if ok:
        display(w.HTML(
            f"<div style='padding:8px;border-radius:6px;background:#d4edda;color:#155724'>"
            f"✅ <b>{html.escape(str(name_or_id))}</b> correct: <code>{val_s}</code></div>"
        ))
    else:
        display(w.HTML(
            f"<div style='padding:8px;border-radius:6px;background:#f8d7da;color:#721c24'>"
            f"❌ <b>{html.escape(str(name_or_id))}</b> incorrect. Your value: <code>{val_s}</code> — expected close to <code>{att_s}</code>.</div>"
        ))


def my_progress():
    """Displays the overall and per-section progress of the logged-in student."""
    login = get_login()
    if not login:
        print("⚠️ No login saved. Run login_widget() first.")
        return
    res = _get_json(f"/api/progress/{login}")
    q_pct = res["total_solved"] / max(1, res["total_questions"]) * 100.0
    c_pct = res.get("checks_solved", 0) / max(1, res.get("checks_total", 1)) * 100.0
    rows = [
        f"<div style='padding:10px;border-radius:8px;background:#eef5ff;border:1px solid #b6d4fe;color:#084298'>"
        f"<b>📊 Progress of {res['login']}</b> — "
        f"Quizzes: <b>{res['total_solved']}/{res['total_questions']}</b> ({q_pct:.0f} %) · "
        f"Exercises: <b>{res.get('checks_solved', 0)}/{res.get('checks_total', 0)}</b> ({c_pct:.0f} %) · "
        f"First-try quizzes: <b>{res['first_try_rate']:.0f} %</b></div><br>"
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
    rows.append("<table style='border-collapse:collapse'><tr>" + "".join(cells) + "</tr></table>")
    display(w.HTML("".join(rows)))


# Alias kept for compatibility with the French notebooks
ma_progression = my_progress
