"""Фото товарів: перевірка та збереження.

Папка сайту для статичних файлів називається public, тому фото лежать у
public/static/uploads/products і відкриваються за адресою /static/uploads/products/...
"""

import os
import uuid

from flask import current_app

UPLOAD_URL = "static/uploads/products"
ALLOWED = {"png", "jpg", "jpeg", "webp"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024


def _real_type(data):
    """Визначає формат за першими байтами файлу, а не за назвою."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def read_photo(file):
    """Повертає (дані, розширення, помилка). Файл не вибрано — усі три None."""
    if file is None or not file.filename:
        return None, None, None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED:
        return None, None, "Фото має бути у форматі PNG, JPG, JPEG або WEBP"
    data = file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        return None, None, "Фото має важити не більше 5 МБ"
    # Перейменований virus.exe -> photo.jpg тут не пройде
    if _real_type(data) != ("jpg" if ext == "jpeg" else ext):
        return None, None, "Вміст файлу не відповідає його розширенню. Збережіть фото заново"
    return data, ext, None


def save_photo(data, ext):
    """Зберігає фото під випадковим іменем: назва від користувача в шлях не потрапляє."""
    folder = os.path.join(current_app.static_folder, *UPLOAD_URL.split("/"))
    os.makedirs(folder, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(folder, name), "wb") as f:
        f.write(data)
    return f"{UPLOAD_URL}/{name}"


def delete_photo(image):
    """Видаляє замінене фото. Стартові фото з папки img не чіпає."""
    if image and image.startswith(UPLOAD_URL + "/"):
        path = os.path.join(current_app.static_folder, *UPLOAD_URL.split("/"), os.path.basename(image))
        try:
            os.remove(path)
        except OSError:                # файл уже видалили вручну
            pass
