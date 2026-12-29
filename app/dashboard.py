"""Dashboard web (Flask) para gestionar feeds RSS y destinos de Telegram (supergrupo + hilos)."""
import hmac
import logging
import secrets
import time
from functools import wraps
from threading import Lock

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from . import config, db, rss

logger = logging.getLogger("dashboard")

app = Flask(__name__)
app.config["SECRET_KEY"] = config.SECRET_KEY
app.config["SESSION_COOKIE_NAME"] = "socnotify_session"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = config.SESSION_COOKIE_SECURE
app.config["PERMANENT_SESSION_LIFETIME"] = 8 * 3600  # 8 horas


# ----------------------------------------------------------------- Seguridad
def _eq(a, b) -> bool:
    return hmac.compare_digest(str(a), str(b))


def get_csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_hex(16)
        session["_csrf"] = token
    return token


_throttle_lock = Lock()
_failed = {}


def _allowed(ip: str) -> bool:
    with _throttle_lock:
        rec = _failed.get(ip)
        if rec and rec["count"] >= 5 and (time.time() - rec["first"]) < 300:
            return False
        return True


def _record_failure(ip: str):
    with _throttle_lock:
        rec = _failed.get(ip)
        if not rec or (time.time() - rec["first"]) >= 300:
            _failed[ip] = {"count": 1, "first": time.time()}
        else:
            rec["count"] += 1


def _reset_failures(ip: str):
    with _throttle_lock:
        _failed.pop(ip, None)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def csrf_protect(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        token = request.form.get("_csrf", "")
        if not token or not _eq(token, session.get("_csrf", "")):
            abort(400, "CSRF token inválido")
        return view(*args, **kwargs)

    return wrapped


@app.context_processor
def _inject():
    return {"csrf_token": get_csrf_token}


@app.template_filter("dt")
def _dt_filter(ts):
    if not ts:
        return "—"
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(ts))


# ------------------------------------------------------------------ Rutas
@app.route("/healthz")
def healthz():
    return "ok", 200


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ip = request.remote_addr or "?"
        if not _allowed(ip):
            flash("Demasiados intentos fallidos. Espera unos minutos.", "error")
            return render_template("login.html"), 429

        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if (
            config.DASHBOARD_PASSWORD
            and _eq(username, config.DASHBOARD_USERNAME)
            and _eq(password, config.DASHBOARD_PASSWORD)
        ):
            session.clear()
            session["logged_in"] = True
            session.permanent = True
            _reset_failures(ip)
            next_url = request.args.get("next") or url_for("index")
            if not next_url.startswith("/"):
                next_url = url_for("index")
            return redirect(next_url)

        _record_failure(ip)
        flash("Usuario o contraseña incorrectos.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    feeds = db.list_feeds()
    destinations = db.list_destinations()
    return render_template(
        "index.html", feeds=feeds, destinations=destinations, interval=config.RSS_CHECK_INTERVAL
    )


# ------------------------------------------------------------------ Feeds
@app.route("/feeds/add", methods=["POST"])
@login_required
@csrf_protect
def feed_add():
    url = request.form.get("url", "")
    name = request.form.get("name", "")
    try:
        db.add_feed(url, name)
        flash("Feed agregado. La primera revisión no envía avisos, solo toma los existentes.", "success")
    except Exception as exc:
        flash(f"No se pudo agregar: {exc}", "error")
    return redirect(url_for("index"))


@app.route("/feeds/<int:feed_id>/edit", methods=["GET", "POST"])
@login_required
def feed_edit(feed_id):
    feed = db.get_feed(feed_id)
    if not feed:
        abort(404)

    if request.method == "POST":
        token = request.form.get("_csrf", "")
        if not token or not _eq(token, session.get("_csrf", "")):
            abort(400, "CSRF token inválido")
        try:
            db.update_feed(feed_id, request.form.get("url", ""), request.form.get("name", ""))
            flash("Feed actualizado.", "success")
        except Exception as exc:
            flash(f"No se pudo actualizar: {exc}", "error")
        return redirect(url_for("index"))

    return render_template("feed_edit.html", feed=feed)


@app.route("/feeds/<int:feed_id>/toggle", methods=["POST"])
@login_required
@csrf_protect
def feed_toggle(feed_id):
    feed = db.get_feed(feed_id)
    if feed:
        db.set_feed_enabled(feed_id, not feed["enabled"])
    return redirect(url_for("index"))


@app.route("/feeds/<int:feed_id>/delete", methods=["POST"])
@login_required
@csrf_protect
def feed_delete(feed_id):
    db.delete_feed(feed_id)
    flash("Feed eliminado.", "success")
    return redirect(url_for("index"))


# ------------------------------------------------------------- Destinos
@app.route("/destinations/add", methods=["POST"])
@login_required
@csrf_protect
def destination_add():
    chat_id = request.form.get("chat_id", "")
    thread_id = request.form.get("thread_id", "")
    try:
        db.add_destination(chat_id, thread_id or None)
        flash("Destino agregado.", "success")
    except Exception as exc:
        flash(f"No se pudo agregar: {exc}", "error")
    return redirect(url_for("index"))


@app.route("/destinations/<int:did_id>/toggle", methods=["POST"])
@login_required
@csrf_protect
def destination_toggle(did_id):
    dest = db.get_destination(did_id)
    if dest:
        db.set_destination_enabled(did_id, not dest["enabled"])
    return redirect(url_for("index"))


@app.route("/destinations/<int:did_id>/delete", methods=["POST"])
@login_required
@csrf_protect
def destination_delete(did_id):
    db.delete_destination(did_id)
    flash("Destino eliminado.", "success")
    return redirect(url_for("index"))


# ----------------------------------------------------------------- Prueba
@app.route("/test", methods=["POST"])
@login_required
@csrf_protect
def send_test():
    sent, errors = rss.send_test_message()
    if errors:
        detail = " | ".join(errors[:3])
        if len(errors) > 3:
            detail += " ..."
        flash(f"Prueba con errores: {sent} enviados, {len(errors)} fallaron ({detail}).", "error")
    elif sent == 0:
        flash("No hay destinos habilitados para probar.", "error")
    else:
        flash(f"Mensaje de prueba enviado a {sent} destino(s).", "success")
    return redirect(url_for("index"))


# ----------------------------------------------------------------- Revisión
@app.route("/check", methods=["POST"])
@login_required
@csrf_protect
def check_now():
    sent = rss.check_all_feeds()
    if sent:
        flash(f"Revisión lista. Se enviaron {sent} avisos nuevos.", "success")
    else:
        flash("Revisión lista, sin avisos nuevos.", "success")
    return redirect(url_for("index"))
