"""Сторінки вітрини: Flask збирає їх із шаблонів Jinja2 (папка templates)."""

from flask import Blueprint, render_template

pages = Blueprint("pages", __name__)

# Пункти головного меню: (сторінка, напис). Новий пункт досить дописати тут
MENU = (
    ("index", "Головна"),
    ("catalog", "Каталог"),
    ("bundles", "Набори"),
    ("standard", "Наш стандарт"),
    ("journal", "Журнал"),
    ("contacts", "Контакти"),
)

# Який пункт меню підсвітити на внутрішніх сторінках
SECTIONS = {
    "product": "catalog",
    "article-protein": "journal",
    "article-creatine": "journal",
    "article-recovery": "journal",
}


def render_page(page):
    return render_template(f"pages/{page}.html", menu=MENU, section=SECTIONS.get(page, page))


@pages.get("/")
def home():
    return render_page("index")


# any(...) пропускає лише перелічені назви, тож відкрити через адресу інший файл не вийде
@pages.get("/<any(index, catalog, bundles, standard, journal, contacts, product, delivery, account,"
           " 'article-protein', 'article-creatine', 'article-recovery'):page>.html")
def show(page):
    return render_page(page)
