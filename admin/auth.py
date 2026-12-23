"""Вхід в адмінку та перевірка прав."""

import hashlib
import time
from collections import defaultdict, deque
from functools import wraps

from flask import flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db

from . import admin_bp

SESSION_HOURS = 8                      # після цього треба ввійти знову
MAX_FAILED, FAILED_WINDOW = 10, 15 * 60
FAILED_LOGINS = defaultdict(deque)     # невдалі спроби за IP-адресою
# Хеш для неіснуючих адрес: відповідь триває однаково довго, і за часом не вгадати, чи є такий адмін
DUMMY_HASH = generate_password_hash("setpoint")


def password_mark(password_hash):
    """Відбиток пароля для сесії. Пароль змінили, відбиток інший, і старі входи закриваються."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:32]


def current_admin():
    """Адмін із сесії або None. Роль щоразу читається з бази: забрали роль, і доступ зник одразу."""
    admin_id = session.get("admin_id")
    if not admin_id or session.get("admin_since", 0) < time.time() - SESSION_HOURS * 3600:
        return None
    row = get_db().execute(
        "SELECT id, name, email, password_hash FROM users WHERE id = ? AND role = 'admin'", (admin_id,)
    ).fetchone()
    if row is None or session.get("admin_mark") != password_mark(row["password_hash"]):
        return None
    return row


def admin_required(view):
    """Пускає на сторінку лише адміна, решту відправляє на /admin/login."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        g.admin = current_admin()
        if g.admin is None:
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)
    return wrapper


def too_many_attempts(ip):
    attempts = FAILED_LOGINS[ip]
    while attempts and attempts[0] < time.time() - FAILED_WINDOW:
        attempts.popleft()
    return len(attempts) >= MAX_FAILED


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if current_admin():
            return redirect(url_for("admin.product_list"))
        return render_template("admin/login.html", email="")

    ip = request.remote_addr or "?"
    email = request.form.get("email", "").strip().lower()[:120]
    if too_many_attempts(ip):
        flash("Забагато спроб входу. Спробуйте за 15 хвилин.", "error")
        return render_template("admin/login.html", email=email), 429

    row = get_db().execute("SELECT id, password_hash, role FROM users WHERE email = ?", (email,)).fetchone()
    password_ok = check_password_hash(row["password_hash"] if row else DUMMY_HASH,
                                      request.form.get("password", ""))
    # Покупець із правильним паролем бачить ту саму помилку: не підказуємо, хто тут адмін
    if row is None or not password_ok or row["role"] != "admin":
        FAILED_LOGINS[ip].append(time.time())
        flash("Невірний e-mail або пароль", "error")
        return render_template("admin/login.html", email=email), 401

    FAILED_LOGINS.pop(ip, None)
    session.pop("csrf", None)          # після входу видаємо новий ключ форм
    session["admin_id"] = row["id"]
    session["admin_since"] = time.time()
    session["admin_mark"] = password_mark(row["password_hash"])
    return redirect(url_for("admin.product_list"))


@admin_bp.post("/logout")
@admin_required
def logout():
    for key in ("admin_id", "admin_since", "admin_mark", "csrf"):
        session.pop(key, None)
    return redirect(url_for("admin.login"))
