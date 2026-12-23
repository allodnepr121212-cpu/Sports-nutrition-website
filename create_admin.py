"""Створює адміністратора SETPOINT. Запуск: python create_admin.py"""

import getpass
import sys

from werkzeug.security import generate_password_hash

from app import EMAIL_RE, MIN_PASSWORD, app
from database import get_db


def main():
    print("Новий адміністратор SETPOINT\n")
    email = input("E-mail: ").strip().lower()
    if not EMAIL_RE.match(email):
        sys.exit("Помилка: некоректний e-mail")

    with app.app_context():
        db = get_db()
        user = db.execute("SELECT id, name FROM users WHERE email = ?", (email,)).fetchone()
        if user:
            print(f"Такий акаунт уже є ({user['name']}). Він стане адміном і отримає новий пароль.")
            if input("Продовжити? (y/n): ").strip().lower() not in ("y", "yes", "так", "т"):
                sys.exit("Скасовано")
            name = user["name"]
        else:
            name = " ".join(input("Ім'я: ").split())[:60]
            if len(name) < 2:
                sys.exit("Помилка: вкажіть ім'я")

        # getpass не показує пароль на екрані під час введення
        password = getpass.getpass(f"Пароль (від {MIN_PASSWORD} символів, на екрані його не видно): ")
        if len(password) < MIN_PASSWORD:
            sys.exit(f"Помилка: пароль коротший за {MIN_PASSWORD} символів")
        if password != getpass.getpass("Повторіть пароль: "):
            sys.exit("Помилка: паролі не збігаються")

        password_hash = generate_password_hash(password)   # у базі лежить лише хеш
        if user:
            db.execute("UPDATE users SET role = 'admin', password_hash = ? WHERE id = ?", (password_hash, user["id"]))
        else:
            db.execute("INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
                       (name, email, password_hash))
        db.commit()
    print("\nГотово. Запустіть start.bat і відкрийте http://localhost:8000/admin")


if __name__ == "__main__":
    main()
