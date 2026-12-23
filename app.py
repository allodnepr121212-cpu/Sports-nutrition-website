"""
SETPOINT — сайт спортивного харчування на Flask.

Встановлення (один раз):  pip install -r requirements.txt
Запуск:                   python app.py
Сайт:                     http://localhost:8000
Замовлення:               http://localhost:8000/api/orders  (після входу в адмінку)
Адмінка:                  http://localhost:8000/admin  (перший адмін: python create_admin.py)
"""

import os
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from flask import Blueprint, Flask, abort, jsonify, make_response, request, session
from werkzeug.security import check_password_hash, generate_password_hash

import database
import security
from admin import admin_bp
from admin.auth import DUMMY_HASH, current_admin
from database import get_db
from pages import pages, render_page

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ORDER_STATUSES = {
    "new": "Прийнято, готуємо до відправки",
    "sent": "Відправлено",
    "delivered": "Доставлено",
    "cancelled": "Скасовано",
}

PHONE_RE = re.compile(r"^\+?[\d\s()\-]{9,20}$")
MIN_PASSWORD = 8
MAX_ORDER_ITEMS = 50

api = Blueprint("api", __name__, url_prefix="/api")

# Захист від підбору пароля: не більше 10 невдалих спроб входу за 15 хвилин з однієї адреси
FAILED_LOGINS = defaultdict(deque)
MAX_FAILED, FAILED_WINDOW = 10, 15 * 60

# Промокоди
SUBSCRIBE_DISCOUNT = 10                       # % знижки за підписку
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # без схожих символів 0/O, 1/I
FAILED_PROMOS = defaultdict(deque)            # захист від підбору промокодів


# ---------- Допоміжні функції ----------

def error(message, status=400):
    return jsonify({"error": message}), status


def clean(value, limit):
    """Прибирає зайві пробіли й обрізає рядок до limit символів."""
    return " ".join(str(value or "").split())[:limit]


def normalize(text):
    return (text or "").lower().replace("'", "’").replace("ʼ", "’").replace("`", "’")


def matches(product, query):
    hay = normalize(" ".join(str(product[k] or "") for k in ("name", "spec1", "spec2", "category", "keywords")))
    return all(word in hay for word in normalize(query).split())


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(make_response(jsonify({"error": "Некоректні дані"}), 400))
    return data


def current_user():
    """Поточний користувач із сесії або None."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    row = get_db().execute(
        "SELECT id, name, email, phone, created_at FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if row is None:          # користувача видалили — чистимо сесію
        session.clear()
        return None
    return dict(row)


def log_in(user_id):
    session.clear()
    session["user_id"] = user_id
    session.permanent = True  # пам'ятати вхід 30 днів


def too_many_attempts(ip):
    attempts = FAILED_LOGINS[ip]
    while attempts and attempts[0] < time.time() - FAILED_WINDOW:
        attempts.popleft()
    return len(attempts) >= MAX_FAILED


def digits(value):
    return re.sub(r"\D", "", str(value or ""))


def new_promo_code(db):
    """Генерує унікальний код вигляду SETPOINT-7K2F9Q."""
    while True:
        code = "SETPOINT-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not db.execute("SELECT 1 FROM promo_codes WHERE code = ?", (code,)).fetchone():
            return code


def find_promo(db, code, phone=None, user_id=None):
    """Перевіряє промокод. Повертає (рядок_коду, None) або (None, текст_помилки)."""
    code = clean(code, 40).upper()
    if not code:
        return None, "Введіть промокод"
    row = db.execute("SELECT * FROM promo_codes WHERE code = ?", (code,)).fetchone()
    if row is None:
        return None, "Такого промокоду не існує"
    if row["used_order_id"]:
        return None, "Цей промокод уже використано"
    # знижка лише на перше замовлення: перевіряємо телефон і акаунт
    if phone and len(digits(phone)) >= 9:
        tail = digits(phone)[-9:]
        for r in db.execute("SELECT customer_phone FROM orders WHERE promo_code IS NOT NULL"):
            if digits(r["customer_phone"]).endswith(tail):
                return None, "Знижка діє лише на перше замовлення — на цей номер її вже використано"
    if user_id and db.execute(
        "SELECT 1 FROM orders WHERE user_id = ? AND promo_code IS NOT NULL", (user_id,)
    ).fetchone():
        return None, "Знижка діє лише на перше замовлення — у вашому акаунті її вже використано"
    return row, None


# ---------- Реєстрація та вхід ----------

@api.post("/register")
def register():
    data = json_body()
    name = clean(data.get("name"), 60)
    email = clean(data.get("email"), 120).lower()
    phone = clean(data.get("phone"), 20) or None
    password = str(data.get("password") or "")

    if len(name) < 2:
        return error("Вкажіть ім'я")
    if not EMAIL_RE.match(email):
        return error("Введіть коректний e-mail")
    if phone and not PHONE_RE.match(phone):
        return error("Введіть коректний номер телефону")
    if len(password) < MIN_PASSWORD:
        return error(f"Пароль має містити щонайменше {MIN_PASSWORD} символів")
    if len(password) > 200:
        return error("Пароль занадто довгий")

    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        return error("Цей e-mail уже зареєстровано. Увійдіть у свій акаунт.", 409)
    cur = db.execute(
        "INSERT INTO users (name, email, phone, password_hash) VALUES (?, ?, ?, ?)",
        (name, email, phone, generate_password_hash(password)),
    )
    db.commit()
    log_in(cur.lastrowid)
    return jsonify({"user": current_user()}), 201


@api.post("/login")
def login():
    ip = request.remote_addr or "?"
    if too_many_attempts(ip):
        return error("Забагато спроб входу. Спробуйте за 15 хвилин.", 429)
    data = json_body()
    email = clean(data.get("email"), 120).lower()
    password = str(data.get("password") or "")
    row = get_db().execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
    # Хеш рахуємо навіть для невідомої адреси: інакше за швидкістю відповіді видно, хто зареєстрований
    password_ok = check_password_hash(row["password_hash"] if row else DUMMY_HASH, password)
    if row is None or not password_ok:
        FAILED_LOGINS[ip].append(time.time())
        return error("Невірний e-mail або пароль", 401)
    FAILED_LOGINS.pop(ip, None)
    log_in(row["id"])
    return jsonify({"user": current_user()})


@api.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@api.get("/me")
def me():
    """Хто зараз увійшов: {"user": {...}} або {"user": null}."""
    return jsonify({"user": current_user()})


@api.patch("/me")
def update_me():
    """Змінити ім'я та телефон у профілі."""
    user = current_user()
    if not user:
        return error("Увійдіть в акаунт", 401)
    data = json_body()
    name = clean(data.get("name"), 60)
    phone = clean(data.get("phone"), 20) or None
    if len(name) < 2:
        return error("Вкажіть ім'я")
    if phone and not PHONE_RE.match(phone):
        return error("Введіть коректний номер телефону")
    db = get_db()
    db.execute("UPDATE users SET name = ?, phone = ? WHERE id = ?", (name, phone, user["id"]))
    db.commit()
    return jsonify({"user": current_user()})


@api.get("/my-orders")
def my_orders():
    """Замовлення поточного користувача."""
    user = current_user()
    if not user:
        return error("Увійдіть в акаунт", 401)
    db = get_db()
    result = [dict(r) for r in db.execute(
        """SELECT id, total, discount, promo_code, status, np_city, np_branch, created_at FROM orders
           WHERE user_id = ? ORDER BY id DESC""", (user["id"],))]
    for order in result:
        order["status_text"] = ORDER_STATUSES.get(order["status"], order["status"])
        order["items"] = [dict(r) for r in db.execute(
            """SELECT p.id, p.name, p.image, i.quantity, i.unit_price FROM order_items i
               JOIN products p ON p.id = i.product_id WHERE i.order_id = ?""", (order["id"],))]
    return jsonify(result)


# ---------- Товари ----------

@api.get("/products")
def products():
    """Список товарів. /api/products?q=протеїн — пошук."""
    rows = get_db().execute(
        """SELECT p.id, p.name, p.price, p.old_price, p.spec1, p.spec2, p.keywords,
                  p.description, p.usage, p.facts,
                  p.image, p.popularity, p.in_stock, c.name AS category,
                  (SELECT ROUND(AVG(rating), 1) FROM reviews r WHERE r.product_id = p.id) AS rating,
                  (SELECT COUNT(*) FROM reviews r WHERE r.product_id = p.id) AS reviews_count
           FROM products p LEFT JOIN categories c ON c.id = p.category_id
           WHERE p.is_active = 1          -- приховані в адмінці товари покупець не бачить
           ORDER BY p.id"""
    ).fetchall()
    items = [dict(r) for r in rows]
    query = request.args.get("q", "").strip()
    if query:
        items = [p for p in items if matches(p, query)]
    return jsonify(items)


@api.get("/products/<int:product_id>")
def product(product_id):
    row = get_db().execute(
        """SELECT p.*, c.name AS category FROM products p
           LEFT JOIN categories c ON c.id = p.category_id WHERE p.id = ? AND p.is_active = 1""",
        (product_id,),
    ).fetchone()
    if row is None:
        return error("Товар не знайдено", 404)
    return jsonify(dict(row))


# ---------- Відгуки ----------

@api.get("/reviews")
def reviews():
    """Відгуки товару: /api/reviews?product_id=1 (нові спочатку)."""
    product_id = request.args.get("product_id", type=int)
    if not product_id:
        return error("Вкажіть product_id")
    rows = get_db().execute(
        "SELECT id, author, rating, text, created_at FROM reviews WHERE product_id = ? ORDER BY id DESC",
        (product_id,),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@api.post("/reviews")
def create_review():
    data = json_body()
    if data.get("website"):  # приховане поле-пастка для спам-ботів
        return jsonify({"ok": True}), 201
    try:
        product_id = int(data.get("product_id", 0))
        rating = int(data.get("rating", 0))
    except (TypeError, ValueError):
        return error("Некоректні дані")
    author = clean(data.get("author"), 60)
    text = str(data.get("text") or "").strip()[:1000]

    if not 1 <= rating <= 5:
        return error("Оберіть оцінку від 1 до 5 зірок")
    if len(author) < 2:
        return error("Вкажіть ім'я")
    if len(text) < 5:
        return error("Напишіть хоча б кілька слів")

    db = get_db()
    if db.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone() is None:
        return error("Товар не знайдено", 404)
    cur = db.execute(
        "INSERT INTO reviews (product_id, author, rating, text) VALUES (?, ?, ?, ?)",
        (product_id, author, rating, text),
    )
    db.commit()
    row = db.execute(
        "SELECT id, author, rating, text, created_at FROM reviews WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return jsonify(dict(row)), 201


# ---------- Замовлення ----------

@api.post("/orders")
def create_order():
    data = json_body()
    name = clean(data.get("name"), 100)
    phone = clean(data.get("phone"), 30)
    email = clean(data.get("email"), 120) or None
    city = clean(data.get("city"), 80)
    branch = clean(data.get("branch"), 120)
    items = data.get("items") or []

    if not name or not phone or not isinstance(items, list) or not items:
        return error("Вкажіть ім'я, телефон і додайте товари")
    if len(items) > MAX_ORDER_ITEMS:
        return error("Забагато позицій в одному замовленні")
    if not city:
        return error("Вкажіть місто")
    if not branch:
        return error("Вкажіть відділення або поштомат Нової пошти")
    if email and not EMAIL_RE.match(email):
        return error("Невірний e-mail")

    db = get_db()
    promo = None
    if data.get("promo_code"):
        promo, problem = find_promo(db, data.get("promo_code"), phone, session.get("user_id"))
        if problem:
            return error(problem)
    total, prepared = 0.0, []
    try:
        for item in items:
            product_id, qty = int(item.get("product_id", 0)), int(item.get("quantity", 0))
            row = db.execute("SELECT id, price, in_stock FROM products WHERE id = ? AND is_active = 1", (product_id,)).fetchone()
            if row is None or not row["in_stock"] or not 0 < qty <= 99:
                return error("Один із товарів недоступний")
            total += row["price"] * qty
            prepared.append((product_id, qty, row["price"]))
    except (TypeError, ValueError, AttributeError):
        return error("Некоректні дані замовлення")

    subtotal = round(total, 2)
    discount = round(subtotal * promo["discount_percent"] / 100) if promo else 0
    total = subtotal - discount

    address = f"{city}, Нова пошта: {branch}"
    user_id = session.get("user_id")  # якщо покупець увійшов — замовлення з'явиться в його кабінеті
    cur = db.execute(
        """INSERT INTO orders (customer_name, customer_phone, customer_email, address, np_city, np_branch,
                               total, user_id, promo_code, discount)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, phone, email, address, city, branch, round(total, 2), user_id,
         promo["code"] if promo else None, discount),
    )
    order_id = cur.lastrowid
    db.executemany(
        "INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (?, ?, ?, ?)",
        [(order_id, *p) for p in prepared],
    )
    if promo:  # промокод одноразовий
        used = db.execute(
            """UPDATE promo_codes SET used_order_id = ?, used_at = datetime('now')
               WHERE id = ? AND used_order_id IS NULL""", (order_id, promo["id"]))
        if used.rowcount == 0:  # два замовлення одночасно: код дістався іншому
            db.rollback()
            return error("Цей промокод уже використано")
    db.commit()
    return jsonify({"order_id": order_id, "subtotal": subtotal, "discount": discount,
                    "total": round(total, 2)}), 201


@api.get("/orders")
def orders():
    """Список усіх замовлень. Тут телефони й адреси покупців, тож лише для адміна."""
    if current_admin() is None:
        return error("Увійдіть в адмінку: /admin", 401)
    db = get_db()
    result = [dict(r) for r in db.execute("SELECT * FROM orders ORDER BY id DESC")]
    for order in result:
        order["items"] = [dict(r) for r in db.execute(
            """SELECT p.name, i.quantity, i.unit_price FROM order_items i
               JOIN products p ON p.id = i.product_id WHERE i.order_id = ?""",
            (order["id"],),
        )]
    return jsonify(result)


@api.get("/order-status")
def order_status():
    """Статус для покупця: /api/order-status?id=5&phone=0501234567"""
    order_id = request.args.get("id", "").strip().lstrip("№#")
    phone = re.sub(r"\D", "", request.args.get("phone", ""))
    if not order_id.isdecimal() or len(phone) < 9:   # повний номер: останні 4 цифри легко підібрати
        return error("Вкажіть номер замовлення і повний номер телефону")
    row = get_db().execute(
        "SELECT id, customer_phone, total, status, created_at FROM orders WHERE id = ?", (int(order_id),)
    ).fetchone()
    if row is None or not re.sub(r"\D", "", row["customer_phone"]).endswith(phone[-9:]):
        return error("Замовлення не знайдено. Перевірте номер і телефон.", 404)
    return jsonify({
        "id": row["id"],
        "total": row["total"],
        "created_at": row["created_at"],
        "status": ORDER_STATUSES.get(row["status"], row["status"]),
    })


# ---------- Підписка ----------

@api.post("/subscribe")
def subscribe():
    """Підписка + персональний промокод на −10% на перше замовлення."""
    email = clean(json_body().get("email"), 120).lower()
    if not EMAIL_RE.match(email):
        return error("Введіть коректний e-mail")
    db = get_db()
    db.execute("INSERT OR IGNORE INTO subscribers (email) VALUES (?)", (email,))
    row = db.execute("SELECT * FROM promo_codes WHERE email = ? ORDER BY id LIMIT 1", (email,)).fetchone()
    if row and row["used_order_id"]:
        db.commit()
        return jsonify({"ok": True, "code": None, "already_used": True})
    if row is None:  # перша підписка — створюємо код
        code = new_promo_code(db)
        db.execute("INSERT INTO promo_codes (code, discount_percent, email) VALUES (?, ?, ?)",
                   (code, SUBSCRIBE_DISCOUNT, email))
        row = {"code": code, "discount_percent": SUBSCRIBE_DISCOUNT}
    db.commit()
    return jsonify({"ok": True, "code": row["code"], "discount_percent": row["discount_percent"]}), 201


@api.post("/promo/check")
def check_promo():
    """Перевірка промокоду в кошику (перед оформленням)."""
    ip = request.remote_addr or "?"
    attempts = FAILED_PROMOS[ip]
    while attempts and attempts[0] < time.time() - FAILED_WINDOW:
        attempts.popleft()
    if len(attempts) >= 20:
        return error("Забагато спроб. Спробуйте пізніше.", 429)
    data = json_body()
    row, problem = find_promo(get_db(), data.get("code"), data.get("phone"), session.get("user_id"))
    if problem:
        attempts.append(time.time())
        return error(problem)
    return jsonify({"code": row["code"], "discount_percent": row["discount_percent"]})


# ---------- Застосунок ----------

def load_secret_key():
    """Секретний ключ сесій: створюється один раз і зберігається у файлі .secret_key.
    Не публікуйте цей файл — з ним можна підробити вхід в акаунт."""
    path = os.path.join(BASE_DIR, ".secret_key")
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(secrets.token_hex(32))
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def create_app():
    app = Flask(__name__, static_folder="public", static_url_path="")
    app.config.update(
        DATABASE=os.path.join(BASE_DIR, "setpoint.db"),
        MAX_CONTENT_LENGTH=100 * 1024,   # не більше 100 КБ на запит
        SECRET_KEY=load_secret_key(),    # підписує cookie сесії (вхід в акаунт)
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    app.json.ensure_ascii = False        # українські літери в JSON без \u-кодів

    security.init_app(app)
    database.init_app(app)
    app.register_blueprint(pages)        # сторінки вітрини з шаблонів Jinja2
    app.register_blueprint(api)
    app.register_blueprint(admin_bp)     # адмінка: /admin

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return error("Не знайдено", 404)
        return render_page("index"), 404

    @app.errorhandler(405)
    def wrong_method(_e):
        return error("Метод не підтримується", 405)

    @app.errorhandler(413)
    def too_large(_e):
        return error("Занадто великий запит", 413)

    return app


app = create_app()

if __name__ == "__main__":
    print("SETPOINT запущено: http://localhost:8000  (зупинити: Ctrl+C)")
    app.run(host="127.0.0.1", port=8000, debug=False)
