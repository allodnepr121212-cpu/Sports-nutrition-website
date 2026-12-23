"""Захист усього сайту: заголовки браузера, ліміти запитів, перевірка джерела, зіпсовані дані."""

import base64
import hashlib
import os
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from flask import jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix

WINDOW = 15 * 60
# Скільки запитів з однієї адреси дозволено за 15 хвилин
LIMITS = {
    "api.register": 15,
    "api.create_order": 20,
    "api.create_review": 10,
    "api.subscribe": 10,
    "api.order_status": 20,      # інакше можна перебирати номери чужих замовлень
}
HITS = defaultdict(deque)

# Єдині два обробники, записані просто в HTML (заглушки для фото й логотипа).
# Браузер виконає лише код із таким самим хешем, а чужий скрипт із відгуку чи назви заблокує.
INLINE_HANDLERS = (
    "this.parentElement.classList.add('is-missing')",
    'this.nextElementSibling.removeAttribute("hidden");this.remove()',
)


def _csp():
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(code.encode()).digest()).decode() + "'"
        for code in INLINE_HANDLERS)
    return "; ".join((
        "default-src 'self'",
        f"script-src 'self' 'unsafe-hashes' {hashes}",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ))


def _too_many(endpoint):
    """True, якщо з цієї адреси забагато запитів до цього маршруту."""
    now, limit = time.time(), LIMITS.get(endpoint)
    if limit is None:
        return False
    if len(HITS) > 10_000:       # не даємо журналу рости без кінця
        for key in [k for k, v in HITS.items() if not v or v[-1] < now - WINDOW]:
            del HITS[key]
    hits = HITS[(endpoint, request.remote_addr)]
    while hits and hits[0] < now - WINDOW:
        hits.popleft()
    if len(hits) >= limit:
        return True
    hits.append(now)
    return False


def init_app(app):
    # Увімкніть після публікації: змінна середовища SETPOINT_HTTPS=1
    https = os.environ.get("SETPOINT_HTTPS") == "1"
    if https:
        app.config["SESSION_COOKIE_SECURE"] = True       # cookie входу лише через HTTPS
        # хостинг стоїть перед сайтом: беремо справжню адресу відвідувача, а не проксі
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    csp = _csp()

    @app.before_request
    def guard():
        # Браузер сам підписує запит джерелом. Чужому сайту змінювати дані не дозволяємо
        origin = request.headers.get("Origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and urlsplit(origin).netloc != request.host:
            return jsonify({"error": "Запит з іншого сайту відхилено"}), 403
        if _too_many(request.endpoint):
            return jsonify({"error": "Забагато запитів. Спробуйте за 15 хвилин."}), 429
        return None

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = csp
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.path.startswith("/api/"):             # профіль і замовлення не лишаються в кеші
            response.headers["Cache-Control"] = "no-store"
        return response

    # Числа, які не влазять у базу, та зіпсовані символи: це помилка запиту, а не сервера
    @app.errorhandler(OverflowError)
    @app.errorhandler(UnicodeError)
    def broken_data(_e):
        return jsonify({"error": "Некоректні дані"}), 400
