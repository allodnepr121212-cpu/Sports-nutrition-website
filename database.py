"""
Робота з базою даних SQLite для Flask.

get_db()   — одне з'єднання на запит (зберігається у flask.g)
init_db()  — створює таблиці, додає товари й оновлює стару базу
"""

import os
import re
import sqlite3

from flask import current_app, g


def get_db():
    """Повертає з'єднання з базою для поточного запиту."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    """Закриває з'єднання наприкінці запиту."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _add_missing_columns(conn, table, columns):
    """Додає колонки, яких бракує в старій базі (щоб не втратити замовлення й відгуки).
    columns — назви колонок (тип TEXT) або пари (назва, тип)."""
    existing = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    if not existing:  # таблиці ще немає — її створить schema.sql
        return
    for col in columns:
        name, col_type = col if isinstance(col, tuple) else (col, "TEXT")
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}")


def _fact_number(facts, key):
    """Дістає число з рядка складу: 'Жири|0,5 г' -> 0.5. Немає такого рядка — None."""
    found = re.search(rf"(?:^|;){key}\|([\d\s]+(?:[.,]\d+)?)", facts or "")
    return float(re.sub(r"\s", "", found.group(1)).replace(",", ".")) if found else None


def _fill_admin_fields(conn):
    """Готує товари, створені до появи адмінки: КБЖВ зі складу та перший варіант.
    Чіпає лише товари без жодного варіанта, тому вдруге нічого не змінює."""
    rows = conn.execute(
        """SELECT id, price, old_price, spec2, facts, in_stock FROM products
           WHERE id NOT IN (SELECT product_id FROM product_variants)"""
    ).fetchall()
    for pid, price, old_price, spec2, facts, in_stock in rows:
        serving = re.search(r"(?:^|;)Порція\|([^;]+)", facts or "")
        conn.execute(
            """UPDATE products SET brand = COALESCE(brand, 'SETPOINT'), serving = ?,
                      kcal = ?, protein = ?, fat = ?, carbs = ? WHERE id = ?""",
            (serving.group(1) if serving else None, _fact_number(facts, "Калорії"),
             _fact_number(facts, "Протеїн"), _fact_number(facts, "Жири"),
             _fact_number(facts, "Вуглеводи"), pid),
        )
        # '30 порцій / 900 г · Шоколад' -> фасування та смак
        pack, dot, flavor = (spec2 or "").rpartition(" · ")
        if not dot:
            pack, flavor = "1 шт", ""
        # Справжній залишок невідомий: NULL означає «без обліку», 0 — «немає в наявності»
        conn.execute(
            """INSERT INTO product_variants (product_id, flavor, pack, sku, price, old_price, stock, is_default)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (pid, flavor, pack, f"SP-{pid:03d}-1", price, old_price, None if in_stock else 0),
        )


def init_db(app):
    """Створює/оновлює базу. Викликається один раз під час запуску."""
    schema_path = os.path.join(app.root_path, "schema.sql")
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        _add_missing_columns(conn, "products", ("keywords", "description", "usage", "facts", "brand", "serving",
                                            ("kcal", "REAL"), ("protein", "REAL"), ("fat", "REAL"),
                                            ("carbs", "REAL"), ("is_active", "INTEGER NOT NULL DEFAULT 1")))
        # усі, хто вже зареєстрований, лишаються звичайними покупцями
        _add_missing_columns(conn, "users", (("role", "TEXT NOT NULL DEFAULT 'user'"),))
        _add_missing_columns(conn, "orders", ("np_city", "np_branch", ("user_id", "INTEGER"), "promo_code",
                                          ("discount", "REAL NOT NULL DEFAULT 0")))
        with open(schema_path, encoding="utf-8") as f:
            conn.executescript(f.read())
        _fill_admin_fields(conn)
        conn.commit()
    finally:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)
    init_db(app)
