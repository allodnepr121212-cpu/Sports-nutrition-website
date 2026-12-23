"""Адмінка SETPOINT: окремий Blueprint /admin поверх тієї самої бази SQLite."""

import hmac
import secrets

from flask import Blueprint, abort, render_template, request, session

from .uploads import MAX_PHOTO_BYTES

admin_bp = Blueprint("admin", __name__, url_prefix="/admin",
                     template_folder="templates", static_folder="static")


def csrf_token():
    """Одноразовий для сесії ключ: форма без нього вважається підробленою."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@admin_bp.before_request
def protect_forms():
    # Для вітрини діє ліміт 100 КБ на запит, адмінці треба більше: фото + поля форми
    request.max_content_length = MAX_PHOTO_BYTES + 1024 * 1024
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not hmac.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            abort(400)


@admin_bp.after_request
def private_pages(response):
    # Сторінки адмінки не кешуються (кнопка «Назад» після виходу) і не відкриваються у чужих фреймах
    if request.endpoint != "admin.static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@admin_bp.app_template_filter("num")
def num(value):
    """1999.0 -> 1999, 0.5 -> 0,5, None -> порожньо."""
    return "" if value is None else f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


@admin_bp.app_template_filter("money")
def money(value):
    return f"{value:,.2f}".replace(",", "\u00a0").replace(".00", "").replace(".", ",") + "\u00a0₴"


@admin_bp.errorhandler(400)
def bad_request(_e):
    return render_template("admin/error.html", title="Форма застаріла",
                           text="Поверніться назад, оновіть сторінку й надішліть форму ще раз."), 400


@admin_bp.errorhandler(404)
def missing(_e):
    return render_template("admin/error.html", title="Товар не знайдено",
                           text="Можливо, посилання застаріло."), 404


@admin_bp.errorhandler(413)
def too_large(_e):
    return render_template("admin/error.html", title="Файл завеликий",
                           text="Фото має важити не більше 5 МБ. Поверніться назад і виберіть інше."), 413


admin_bp.context_processor(lambda: {"csrf_token": csrf_token})

from . import auth, products  # noqa: E402,F401  підключають маршрути до admin_bp
