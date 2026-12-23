"""Товари та їхні варіанти: список, створення, редагування, приховування."""

import math

from flask import abort, flash, redirect, render_template, request, url_for

from database import get_db

from . import admin_bp, num
from .auth import admin_required
from .uploads import delete_photo, read_photo, save_photo

SHOP_BRAND = "SETPOINT"
BUNDLE_CATEGORY = 5                    # «Набори» мають власну сторінку bundles.html
MACROS = (("protein", "Протеїн", "г"), ("kcal", "Калорії", "ккал"),
          ("carbs", "Вуглеводи", "г"), ("fat", "Жири", "г"))
AUTO_FACTS = {"Порція", "Бренд", *(label for _, label, _ in MACROS)}


# ---------- Розбір полів форми ----------

def text(value, limit):
    return " ".join((value or "").split())[:limit]


def number(value, label, errors, whole=False):
    """'1 999,50' -> 1999.5; порожнє поле -> None; сміття -> повідомлення про помилку."""
    raw = "".join((value or "").split()).replace(",", ".")
    if not raw:
        return None
    try:
        result = int(raw) if whole else float(raw)
        if not math.isfinite(result) or not 0 <= result <= 10_000_000:
            raise ValueError
    except ValueError:
        errors.append(f"{label}: введіть {'ціле ' if whole else ''}число, не менше 0")
        return None
    return result


# ---------- Рядки для вітрини ----------

def auto_spec2(variant):
    """'900 г · Шоколад': другий рядок на картці товару."""
    return " · ".join(p for p in (variant["pack"], variant["flavor"]) if p)


def build_facts(p):
    """Збирає таблицю складу у форматі вітрини: 'Порція|30 г;Протеїн|25 г;...'."""
    rows = [("Порція", p["serving"])] if p["serving"] else []
    rows += [(label, f"{num(p[key])} {unit}") for key, label, unit in MACROS if p[key] is not None]
    if p["brand"] and p["brand"] != SHOP_BRAND:
        rows.insert(0, ("Бренд", p["brand"]))
    return ";".join(f"{k}|{v}" for k, v in rows + p["extra"])


def extra_facts(facts):
    """Решта рядків складу (без порції та КБЖВ) — для текстового поля у формі."""
    pairs = [row.split("|", 1) for row in (facts or "").split(";") if "|" in row]
    return "\n".join(f"{k}: {v}" for k, v in pairs if k not in AUTO_FACTS)


def parse_extra(raw, errors):
    """'Кофеїн: 200 мг' у кожному рядку -> [('Кофеїн', '200 мг')]."""
    rows = []
    for line in (raw or "").splitlines():
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        # символи ; та | розділяють склад у базі, тому в тексті їх замінюємо
        key, value = (text(x, 80).replace(";", ",").replace("|", "/") for x in (key, value))
        if not colon or not key or not value:
            errors.append(f"Склад: рядок «{line.strip()[:40]}» запишіть як «Назва: значення»")
        elif key not in AUTO_FACTS:
            rows.append((key, value))
    return rows


# ---------- Форма ----------

def categories(product=None):
    """«Набори» пропонуємо лише товару, який уже там: каталог їх не показує."""
    rows = get_db().execute("SELECT id, name FROM categories ORDER BY id").fetchall()
    keep = product is not None and product["category_id"] == BUNDLE_CATEGORY
    return [c for c in rows if keep or c["id"] != BUNDLE_CATEGORY]


def read_variants(errors, product_id):
    """Збирає рядки таблиці варіантів. Повертає (варіанти, рядки_як_ввів_користувач)."""
    f = request.form
    columns = [f.getlist(name) for name in ("v_key", "v_flavor", "v_pack", "v_sku",
                                            "v_price", "v_old_price", "v_stock")]
    default_key = f.get("v_default")
    variants, raw_rows, seen = [], [], set()
    for n, (key, flavor, pack, sku, price, old_price, stock) in enumerate(zip(*columns), 1):
        raw_rows.append({"key": key, "flavor": flavor, "pack": pack, "sku": sku, "price": price,
                         "old_price": old_price, "stock": stock, "is_default": key == default_key})
        name = f"Варіант {n}"
        v = {"id": int(key) if key.isdigit() else None,
             "flavor": text(flavor, 60), "pack": text(pack, 60), "sku": text(sku, 40).upper(),
             "price": number(price, f"{name}, ціна", errors),
             "old_price": number(old_price, f"{name}, стара ціна", errors),
             "stock": number(stock, f"{name}, залишок", errors, whole=True),
             "is_default": key == default_key}
        if not v["pack"]:
            errors.append(f"{name}: вкажіть фасування, наприклад 900 г")
        if not v["price"]:
            errors.append(f"{name}: вкажіть ціну, більшу за 0")
        elif v["old_price"] is not None and v["old_price"] <= v["price"]:
            errors.append(f"{name}: стара ціна має бути більшою за нову")
        if v["sku"]:
            taken = get_db().execute(
                "SELECT 1 FROM product_variants WHERE sku = ? AND product_id IS NOT ?", (v["sku"], product_id)
            ).fetchone()
            if v["sku"] in seen or taken:
                errors.append(f"{name}: SKU {v['sku']} уже зайнятий")
            seen.add(v["sku"])
        variants.append(v)
    if not variants:
        errors.append("Додайте хоча б один варіант")
    elif not any(v["is_default"] for v in variants):
        variants[0]["is_default"] = raw_rows[0]["is_default"] = True
    return variants, raw_rows


def read_product(errors, product):
    f = request.form
    p = {"name": text(f.get("name"), 120), "brand": text(f.get("brand"), 60).replace(";", ",").replace("|", "/"),
         "category_id": f.get("category_id", type=int), "description": (f.get("description") or "").strip()[:3000],
         "usage": (f.get("usage") or "").strip()[:1000], "keywords": text(f.get("keywords"), 300),
         "serving": text(f.get("serving"), 40).replace(";", ",").replace("|", "/"),
         "spec1": text(f.get("spec1"), 120), "spec2": text(f.get("spec2"), 120),
         "is_active": 1 if f.get("is_active") else 0,
         "popularity": number(f.get("popularity"), "Популярність", errors, whole=True) or 0}
    for key, label, _unit in MACROS:
        p[key] = number(f.get(key), label, errors)
    p["extra"] = parse_extra(f.get("extra"), errors)
    if len(p["name"]) < 2:
        errors.append("Вкажіть назву товару")
    if not p["brand"]:
        errors.append("Вкажіть бренд")
    if p["category_id"] not in {c["id"] for c in categories(product)}:
        errors.append("Оберіть категорію")
    return p


def render_form(product, form, variants, status=200):
    return render_template("admin/product_form.html", product=product, form=form, variants=variants,
                           categories=categories(product), macros=MACROS,
                           bundle=product is not None and product["category_id"] == BUNDLE_CATEGORY), status


def save(product):
    """Створює товар (product = None) або оновлює наявний. Повертає відповідь для браузера."""
    db, errors = get_db(), []
    product_id = product["id"] if product else None
    p = read_product(errors, product)
    variants, raw_rows = read_variants(errors, product_id)
    photo, ext, photo_error = read_photo(request.files.get("photo"))
    if photo_error:
        errors.append(photo_error)
    if errors:                         # показуємо форму з тим, що вже ввели
        for message in errors:
            flash(message, "error")
        return render_form(product, {**request.form.to_dict(), "is_active": p["is_active"]}, raw_rows, 400)

    main = next(v for v in variants if v["is_default"])
    # Рядки картки: порожні складаємо самі. Другий оновлюємо й тоді, коли він був автоматичним
    old_main = product and db.execute(
        "SELECT flavor, pack FROM product_variants WHERE product_id = ? AND is_default = 1", (product_id,)).fetchone()
    if not p["spec2"] or (old_main and p["spec2"] == auto_spec2(old_main)):
        p["spec2"] = auto_spec2(main)
    if not p["spec1"]:
        p["spec1"] = " · ".join(f"{num(p[k])} {unit}" for k, unit in
                                (("protein", "г протеїну"), ("kcal", "ккал")) if p[k] is not None)

    fields = {k: v for k, v in p.items() if k != "extra"}
    fields["facts"] = build_facts(p)
    # Вітрина читає ціну й наявність із products, тож переносимо їх з головного варіанта
    fields.update(price=main["price"], old_price=main["old_price"], in_stock=0 if main["stock"] == 0 else 1)
    old_image = product["image"] if product else None
    if photo:
        fields["image"] = save_photo(photo, ext)

    try:                               # товар і варіанти зберігаються разом або не зберігаються зовсім
        if product:
            db.execute(f"UPDATE products SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?",
                       (*fields.values(), product_id))
        else:
            product_id = db.execute(
                f"INSERT INTO products ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
                tuple(fields.values())).lastrowid
        save_variants(db, product_id, variants)
        db.commit()
    except Exception:
        db.rollback()
        if photo:
            delete_photo(fields["image"])
        raise
    if photo:
        delete_photo(old_image)
    flash("Зміни збережено" if product else "Товар створено", "ok")
    return redirect(url_for("admin.product_edit", product_id=product_id))


def save_variants(db, product_id, variants):
    """Перезаписує варіанти товару, зберігаючи номери наявних."""
    own = {r["id"] for r in db.execute("SELECT id FROM product_variants WHERE product_id = ?", (product_id,))}
    db.execute("DELETE FROM product_variants WHERE product_id = ?", (product_id,))
    used = {v["sku"] for v in variants if v["sku"]}
    n = 0
    for v in variants:
        while not v["sku"]:            # SKU не вказали: беремо перший вільний SP-012-1, SP-012-2...
            n += 1
            sku = f"SP-{product_id:03d}-{n}"
            if sku not in used and not db.execute(
                    "SELECT 1 FROM product_variants WHERE sku = ?", (sku,)).fetchone():
                v["sku"] = sku
                used.add(sku)
        # id з форми приймаємо, лише якщо це справді варіант цього товару, і лише раз
        variant_id = v["id"] if v["id"] in own else None
        own.discard(variant_id)
        db.execute(
            """INSERT INTO product_variants (id, product_id, flavor, pack, sku, price, old_price, stock, is_default)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (variant_id, product_id, v["flavor"], v["pack"], v["sku"], v["price"],
             v["old_price"], v["stock"], int(v["is_default"])))


def get_product(product_id):
    row = get_db().execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    return row or abort(404)


# ---------- Сторінки ----------

@admin_bp.get("")
@admin_bp.get("/")
@admin_required
def home():
    return redirect(url_for("admin.product_list"))


@admin_bp.get("/products")
@admin_required
def product_list():
    db = get_db()
    q = text(request.args.get("q"), 80)
    category = request.args.get("category", type=int)
    status = request.args.get("status", "")
    rows = db.execute(
        """SELECT p.*, c.name AS category, COUNT(v.id) AS variants, GROUP_CONCAT(v.sku, ' ') AS skus,
                  GROUP_CONCAT(v.flavor, ' ') AS flavors, SUM(v.stock) AS stock, COUNT(v.stock) AS counted
           FROM products p LEFT JOIN categories c ON c.id = p.category_id
           LEFT JOIN product_variants v ON v.product_id = p.id
           GROUP BY p.id ORDER BY p.id DESC""").fetchall()

    def fits(p):
        # Шукаємо в Python: LOWER() у SQLite не вміє зменшувати українські літери
        hay = " ".join(str(p[k] or "") for k in ("name", "brand", "skus", "flavors", "keywords")).lower()
        return (all(word in hay for word in q.lower().split())
                and (not category or p["category_id"] == category)
                and (status != "active" or p["is_active"])
                and (status != "hidden" or not p["is_active"])
                and (status != "out" or not p["in_stock"]))

    return render_template("admin/products.html", products=[p for p in rows if fits(p)], total=len(rows),
                           q=q, category=category, status=status,
                           categories=db.execute("SELECT id, name FROM categories ORDER BY id").fetchall())


@admin_bp.route("/products/new", methods=["GET", "POST"])
@admin_required
def product_new():
    if request.method == "POST":
        return save(None)
    blank = {"key": "new1", "is_default": True}
    return render_form(None, {"brand": SHOP_BRAND, "is_active": 1}, [blank])


@admin_bp.route("/products/<int:product_id>", methods=["GET", "POST"])
@admin_required
def product_edit(product_id):
    product = get_product(product_id)
    if request.method == "POST":
        return save(product)
    form = {**dict(product), "extra": extra_facts(product["facts"])}
    variants = [{**dict(v), "key": v["id"]} for v in get_db().execute(
        "SELECT * FROM product_variants WHERE product_id = ? ORDER BY id", (product_id,))]
    return render_form(product, form, variants)


@admin_bp.post("/products/<int:product_id>/visibility")
@admin_required
def product_visibility(product_id):
    """М'яке приховування: запис лишається в базі, тож історія замовлень не ламається."""
    product = get_product(product_id)
    active = 1 if request.form.get("active") == "1" else 0
    db = get_db()
    db.execute("UPDATE products SET is_active = ? WHERE id = ?", (active, product_id))
    db.commit()
    flash(f"«{product['name']}» {'знову на вітрині' if active else 'приховано з вітрини'}", "ok")
    return redirect(url_for("admin.product_list"))
