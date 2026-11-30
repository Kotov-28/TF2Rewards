import os
import asyncio
import json
import hmac
import hashlib
import sqlite3
import random

from pathlib import Path
from datetime import date, timedelta, datetime, timezone
from urllib.parse import parse_qsl

from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton
)

from backend.market_prices import update_market_prices


# Настройки проекта

app = FastAPI(title="TF2Rewards")

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = BASE_DIR / "tf2rewards.db"

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_SECRET = os.getenv("ADMIN_SECRET")
ADMIN_ID = os.getenv("ADMIN_ID")


# Подключение к базе данных

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# Создание таблиц и обновление базы данных

def init_db():
    conn = get_db()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER UNIQUE,
                username TEXT,
                coins INTEGER DEFAULT 100,
                xp INTEGER DEFAULT 0,
                level INTEGER DEFAULT 1,
                daily_streak INTEGER DEFAULT 0,
                last_daily_date TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Поля для системы банов

        user_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(users)"
            ).fetchall()
        }

        if "is_banned" not in user_columns:
            conn.execute(
                "ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0"
            )

        if "ban_reason" not in user_columns:
            conn.execute(
                "ALTER TABLE users ADD COLUMN ban_reason TEXT"
            )

        if "banned_at" not in user_columns:
            conn.execute(
                "ALTER TABLE users ADD COLUMN banned_at TEXT"
            )

        if "banned_by" not in user_columns:
            conn.execute(
                "ALTER TABLE users ADD COLUMN banned_by INTEGER"
            )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT,
                price INTEGER NOT NULL,
                tier TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS case_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL,
                item_name TEXT NOT NULL,
                item_type TEXT,
                item_category TEXT,
                quality TEXT,
                price INTEGER DEFAULT 0,
                drop_chance REAL NOT NULL,
                image_url TEXT,
                market_sku TEXT,
                market_price_metal REAL,
                market_price_uah REAL,
                market_price_coins INTEGER,
                store_price_coins INTEGER,
                market_source TEXT,
                price_updated_at TEXT,
                FOREIGN KEY (case_id) REFERENCES cases(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                item_id INTEGER,
                item_name TEXT NOT NULL,
                item_type TEXT,
                item_category TEXT,
                quality TEXT,
                price INTEGER DEFAULT 0,
                purchased_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                operation TEXT NOT NULL,
                amount INTEGER NOT NULL,
                description TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                claim_date TEXT NOT NULL,
                reward INTEGER NOT NULL,
                UNIQUE(user_id, claim_date)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                setting_name TEXT PRIMARY KEY,
                setting_value TEXT
            )
        """)

        # Проверяем и добавляем рыночные поля

        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(case_items)"
            ).fetchall()
        }

        market_columns = {
            "market_sku": "TEXT",
            "market_price_metal": "REAL",
            "market_price_uah": "REAL",
            "market_price_coins": "INTEGER",
            "store_price_coins": "INTEGER",
            "market_source": "TEXT",
            "price_updated_at": "TEXT"
        }

        for column, column_type in market_columns.items():
            if column not in columns:
                conn.execute(
                    f"ALTER TABLE case_items "
                    f"ADD COLUMN {column} {column_type}"
                )

        # Начальные кейсы

        cases = [
            ("МГЕ братки", "Оружие и предметы для бойцов", 100, "cheap"),
            ("Главный машинист", "Предметы команды RED", 100, "cheap"),
            ("Паровозик", "Предметы команды BLU", 100, "cheap"),
            ("Не роняй мыло", "Редкое и ценное оружие", 200, "medium"),
            ("Не заходи на сервер в 3:00", "Коллекция косметики", 200, "medium"),
            ("Последний вагончик", "Предметы в стиле Хэллоуина", 200, "medium"),
            ("Тик-так", "Боевые предметы и экипировка", 200, "medium"),
            ("Братский подгон", "Коллекционные предметы", 700, "expensive"),
            ("Машинист", "Редкие качества предметов", 700, "expensive"),
            ("Поезд в никуда", "Самые ценные предметы", 2000, "elite")
        ]

        for case in cases:
            conn.execute("""
                INSERT OR IGNORE INTO cases
                (name, description, price, tier)
                VALUES (?, ?, ?, ?)
            """, case)

        # Удаляем старого тестового игрока и связанные с ним тестовые данные.
        # Реальные аккаунты с другими именами не затрагиваются.
        demo_users = conn.execute(
            "SELECT id FROM users WHERE LOWER(TRIM(username)) = ?",
            ("demoplayer",)
        ).fetchall()

        for demo_user in demo_users:
            demo_id = demo_user["id"]
            conn.execute("DELETE FROM inventory WHERE user_id = ?", (demo_id,))
            conn.execute("DELETE FROM transactions WHERE user_id = ?", (demo_id,))
            conn.execute("DELETE FROM daily_claims WHERE user_id = ?", (demo_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (demo_id,))

        conn.commit()

    finally:
        conn.close()


init_db()


# Проверка подлинности данных Telegram

def verify_telegram_data(init_data: str):
    if not BOT_TOKEN:
        raise HTTPException(
            status_code=500,
            detail="На сервере не настроен BOT_TOKEN"
        )

    if not init_data:
        raise HTTPException(
            status_code=401,
            detail="Нет данных авторизации Telegram"
        )

    try:
        parsed_data = dict(parse_qsl(
            init_data,
            keep_blank_values=True
        ))

        received_hash = parsed_data.pop("hash", None)

        if not received_hash:
            raise ValueError("Нет подписи Telegram")

        data_check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(parsed_data.items())
        )

        secret_key = hmac.new(
            key=b"WebAppData",
            msg=BOT_TOKEN.encode(),
            digestmod=hashlib.sha256
        ).digest()

        calculated_hash = hmac.new(
            key=secret_key,
            msg=data_check_string.encode(),
            digestmod=hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(
            calculated_hash,
            received_hash
        ):
            raise ValueError("Неверная подпись Telegram")

        auth_date = int(parsed_data.get("auth_date", "0"))

        current_time = int(
            datetime.now(timezone.utc).timestamp()
        )

        if auth_date <= 0 or current_time - auth_date > 86400:
            raise ValueError("Данные авторизации устарели")

        if auth_date > current_time + 60:
            raise ValueError("Некорректное время авторизации")

        user_data = json.loads(parsed_data["user"])

        telegram_id = user_data.get("id")

        if not telegram_id:
            raise ValueError("Не найден Telegram ID")

        return user_data

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Не удалось проверить авторизацию Telegram"
        )


# Получение текущего пользователя

def get_current_user(
    x_telegram_init_data: str = Header(
        default="",
        alias="X-Telegram-Init-Data"
    )
):
    telegram_user = verify_telegram_data(
        x_telegram_init_data
    )

    telegram_id = telegram_user["id"]

    username = (
        telegram_user.get("username")
        or telegram_user.get("first_name")
        or "Игрок"
    )

    conn = get_db()

    try:
        conn.execute("""
            INSERT OR IGNORE INTO users
            (telegram_id, username, coins)
            VALUES (?, ?, 100)
        """, (telegram_id, username))

        conn.execute("""
            UPDATE users
            SET username = ?
            WHERE telegram_id = ?
        """, (username, telegram_id))

        conn.commit()

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE telegram_id = ?
        """, (telegram_id,)).fetchone()

        if user is None:
            raise HTTPException(
                status_code=500,
                detail="Не удалось создать аккаунт"
            )

        if user["is_banned"]:
            raise HTTPException(
                status_code=403,
                detail={
                    "message": "Ваш аккаунт заблокирован",
                    "reason": user["ban_reason"] or "Причина не указана"
                }
            )

        return dict(user)

    finally:
        conn.close()


# Проверка прав администратора

def require_admin(
    user: dict = Depends(get_current_user)
):
    if not ADMIN_ID:
        raise HTTPException(
            status_code=403,
            detail="Администратор не настроен"
        )

    if str(user.get("telegram_id")) != str(ADMIN_ID):
        raise HTTPException(
            status_code=403,
            detail="Недостаточно прав"
        )

    return user


# Админ-панель: поиск игроков

@app.get("/api/admin/players")
def admin_players(
    q: str = "",
    admin: dict = Depends(require_admin)
):
    conn = get_db()

    try:
        search = f"%{q.strip()}%"

        players = conn.execute("""
            SELECT
                id,
                telegram_id,
                username,
                coins,
                level,
                xp,
                created_at,
                is_banned
            FROM users
            WHERE username LIKE ?
            OR CAST(telegram_id AS TEXT) LIKE ?
            ORDER BY id DESC
            LIMIT 50
        """, (search, search)).fetchall()

        return {
            "success": True,
            "players": [dict(player) for player in players]
        }

    finally:
        conn.close()


# Админ-панель: управление балансом игроков

@app.post("/api/admin/coins")
def admin_manage_coins(
    data: dict,
    admin: dict = Depends(require_admin)
):
    user_id = data.get("user_id")
    amount = data.get("amount")
    action = data.get("action")

    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise HTTPException(400, "Неверный ID игрока")

    if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
        raise HTTPException(400, "Неверное количество монет")

    if action not in ("add", "remove", "set"):
        raise HTTPException(400, "Неизвестное действие")

    if action != "set" and amount == 0:
        raise HTTPException(400, "Количество монет должно быть больше нуля")

    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        player = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if player is None:
            raise HTTPException(404, "Игрок не найден")

        old_balance = player["coins"]

        if action == "add":
            new_balance = old_balance + amount
            description = "Администратор выдал монеты"

        elif action == "remove":
            if old_balance < amount:
                raise HTTPException(
                    400,
                    "У игрока недостаточно монет"
                )

            new_balance = old_balance - amount
            description = "Администратор забрал монеты"

        else:
            new_balance = amount
            description = "Администратор установил баланс"

        difference = new_balance - old_balance

        conn.execute(
            "UPDATE users SET coins = ? WHERE id = ?",
            (new_balance, user_id)
        )

        conn.execute("""
            INSERT INTO transactions
            (user_id, operation, amount, description)
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            "admin_" + action,
            difference,
            f"{description}. Администратор Telegram ID: {admin['telegram_id']}. "
            f"Баланс: {old_balance} → {new_balance}"
        ))

        conn.commit()

        return {
            "success": True,
            "old_balance": old_balance,
            "new_balance": new_balance,
            "changed": difference
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Вспомогательные функции

def get_user(conn, user_id):
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?",
        (user_id,)
    ).fetchone()

    if user is None:
        raise HTTPException(404, "Пользователь не найден")

    return user


def add_transaction(conn, user_id, operation, amount, description):
    conn.execute("""
        INSERT INTO transactions
        (user_id, operation, amount, description)
        VALUES (?, ?, ?, ?)
    """, (user_id, operation, amount, description))


# Главная страница

@app.get("/")
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount(
    "/static",
    StaticFiles(directory=FRONTEND_DIR),
    name="static"
)


# Проверка сервера

@app.get("/api/status")
def get_status():
    return {
        "status": "ok",
        "project": "TF2Rewards"
    }


# Проверка входа и получение профиля

@app.get("/api/me")
def get_me(user: dict = Depends(get_current_user)):
    conn = get_db()

    try:
        inventory = conn.execute("""
            SELECT
                COUNT(*) AS total,
                COALESCE(
                    SUM(
                        COALESCE(
                            case_items.market_price_coins,
                            inventory.price
                        )
                    ),
                    0
                ) AS value
            FROM inventory
            LEFT JOIN case_items
                ON case_items.id = inventory.item_id
            WHERE inventory.user_id = ?
        """, (user["id"],)).fetchone()

        opened = conn.execute("""
            SELECT COUNT(*) AS total
            FROM transactions
            WHERE user_id = ?
            AND operation = 'case_open'
        """, (user["id"],)).fetchone()["total"]

        return {
            "id": user["id"],
            "username": user["username"],
            "coins": user["coins"],
            "xp": user["xp"],
            "level": user["level"],
            "inventory_count": inventory["total"],
            "inventory_value": inventory["value"],
            "opened_cases": opened,
            "created_at": user["created_at"],
            "is_admin": str(user["telegram_id"]) == str(ADMIN_ID)
        }

    finally:
        conn.close()


# Обновление рыночных цен

@app.post("/api/market/update")
def market_update(x_admin_secret: str = Header(default="")):
    if not ADMIN_SECRET or not hmac.compare_digest(
        x_admin_secret,
        ADMIN_SECRET
    ):
        raise HTTPException(
            status_code=403,
            detail="Доступ запрещён"
        )

    try:
        return update_market_prices(DB_PATH)

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Ошибка обновления цен"
        )


# Список кейсов

@app.get("/api/cases")
def get_cases():
    conn = get_db()

    try:
        cases = conn.execute("""
            SELECT * FROM cases
            ORDER BY id
        """).fetchall()

        return [dict(case) for case in cases]

    finally:
        conn.close()


# Предметы конкретного кейса

@app.get("/api/cases/{case_id}/items")
def get_case_items(case_id: int):
    conn = get_db()

    try:
        items = conn.execute("""
            SELECT * FROM case_items
            WHERE case_id = ?
        """, (case_id,)).fetchall()

        return [dict(item) for item in items]

    finally:
        conn.close()


# Магазин

@app.get("/api/shop/items")
def get_shop_items():
    conn = get_db()

    try:
        items = conn.execute("""
            SELECT
                id,
                item_name,
                item_type,
                item_category,
                quality,
                image_url,
                market_price_coins,
                store_price_coins,
                market_price_uah,
                market_source,
                price_updated_at
            FROM case_items
            ORDER BY store_price_coins ASC
        """).fetchall()

        result = []

        for item in items:
            data = dict(item)
            market_price = data["market_price_coins"]

            data["sell_price_coins"] = (
                round(market_price * 0.95)
                if market_price is not None else None
            )

            data["available"] = (
                market_price is not None
                and data["store_price_coins"] is not None
                and data["price_updated_at"] is not None
            )

            result.append(data)

        return result

    finally:
        conn.close()


# Покупка предмета

@app.post("/api/shop/items/{item_id}/buy")
def buy_shop_item(
    item_id: int,
    user: dict = Depends(get_current_user)
):
    user_id = user["id"]
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        current_user = get_user(conn, user_id)

        item = conn.execute("""
            SELECT *
            FROM case_items
            WHERE id = ?
        """, (item_id,)).fetchone()

        if item is None:
            raise HTTPException(404, "Предмет не найден")

        if (
            item["market_price_coins"] is None
            or item["store_price_coins"] is None
            or item["price_updated_at"] is None
        ):
            raise HTTPException(
                400,
                "У предмета нет рыночной цены. Покупка невозможна."
            )

        price = int(item["store_price_coins"])

        if price <= 0:
            raise HTTPException(400, "Некорректная цена предмета")

        if current_user["coins"] < price:
            raise HTTPException(400, "Недостаточно монет")

        conn.execute("""
            UPDATE users
            SET coins = coins - ?
            WHERE id = ?
        """, (price, user_id))

        conn.execute("""
            INSERT INTO inventory (
                user_id, item_id, item_name, item_type,
                item_category, quality, price
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            item["id"],
            item["item_name"],
            item["item_type"],
            item["item_category"],
            item["quality"],
            item["market_price_coins"]
        ))

        add_transaction(
            conn,
            user_id,
            "shop_purchase",
            -price,
            "Покупка: " + item["item_name"]
        )

        conn.commit()

        return {
            "success": True,
            "item": item["item_name"],
            "spent_coins": price,
            "balance": current_user["coins"] - price
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Открытие кейса

@app.post("/api/cases/{case_id}/open")
def open_case(
    case_id: int,
    user: dict = Depends(get_current_user)
):
    user_id = user["id"]
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        current_user = get_user(conn, user_id)

        case = conn.execute("""
            SELECT * FROM cases
            WHERE id = ?
        """, (case_id,)).fetchone()

        if case is None:
            raise HTTPException(404, "Кейс не найден")

        if current_user["coins"] < case["price"]:
            raise HTTPException(400, "Недостаточно монет")

        items = conn.execute("""
            SELECT * FROM case_items
            WHERE case_id = ?
        """, (case_id,)).fetchall()

        if not items:
            raise HTTPException(
                400,
                "В этом кейсе пока нет предметов"
            )

        chosen = random.choices(
            items,
            weights=[item["drop_chance"] for item in items],
            k=1
        )[0]

        xp_reward = {
            "cheap": 10,
            "medium": 20,
            "expensive": 50,
            "elite": 100
        }.get(case["tier"], 10)

        new_coins = current_user["coins"] - case["price"]
        new_xp = current_user["xp"] + xp_reward
        new_level = current_user["level"]

        while new_xp >= new_level * 100:
            new_xp -= new_level * 100
            new_level += 1
            new_coins += 50

        conn.execute("""
            UPDATE users
            SET coins = ?, xp = ?, level = ?
            WHERE id = ?
        """, (new_coins, new_xp, new_level, user_id))

        conn.execute("""
            INSERT INTO inventory (
                user_id, item_id, item_name, item_type,
                item_category, quality, price
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            chosen["id"],
            chosen["item_name"],
            chosen["item_type"],
            chosen["item_category"],
            chosen["quality"],
            chosen["price"]
        ))

        add_transaction(
            conn,
            user_id,
            "case_open",
            -case["price"],
            "Открытие кейса: " + case["name"]
        )

        conn.commit()

        return {
            "success": True,
            "item": dict(chosen),
            "coins": new_coins,
            "xp": new_xp,
            "level": new_level
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Инвентарь


@app.get("/api/inventory")
def get_inventory(user: dict = Depends(get_current_user)):
    user_id = user["id"]
    conn = get_db()

    try:
        items = conn.execute("""
            SELECT
                inventory.*,
                case_items.market_price_coins,
                case_items.store_price_coins,
                case_items.price_updated_at,
                case_items.market_source,
                case_items.image_url
            FROM inventory
            LEFT JOIN case_items
                ON case_items.id = inventory.item_id
            WHERE inventory.user_id = ?
            ORDER BY inventory.id DESC
        """, (user_id,)).fetchall()

        result = []

        for item in items:
            data = dict(item)
            market_price = data["market_price_coins"]

            data["sell_price_coins"] = (
                round(market_price * 0.95)
                if market_price is not None else None
            )

            data["price_available"] = (
                market_price is not None
                and data["price_updated_at"] is not None
            )

            result.append(data)

        return result

    finally:
        conn.close()


# Продажа предмета

@app.post("/api/inventory/{item_id}/sell")
def sell_item(
    item_id: int,
    user: dict = Depends(get_current_user)
):
    user_id = user["id"]
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        current_user = get_user(conn, user_id)

        item = conn.execute("""
            SELECT
                inventory.*,
                case_items.market_price_coins,
                case_items.price_updated_at
            FROM inventory
            LEFT JOIN case_items
                ON case_items.id = inventory.item_id
            WHERE inventory.id = ?
            AND inventory.user_id = ?
        """, (item_id, user_id)).fetchone()

        if item is None:
            raise HTTPException(404, "Предмет не найден")

        if (
            item["market_price_coins"] is None
            or item["price_updated_at"] is None
        ):
            raise HTTPException(
                400,
                "Нет рыночной цены. Продажа невозможна."
            )

        reward = round(item["market_price_coins"] * 0.95)

        if reward <= 0:
            raise HTTPException(
                400,
                "Стоимость предмета слишком мала для продажи"
            )

        conn.execute("""
            DELETE FROM inventory
            WHERE id = ? AND user_id = ?
        """, (item_id, user_id))

        conn.execute("""
            UPDATE users
            SET coins = coins + ?
            WHERE id = ?
        """, (reward, user_id))

        add_transaction(
            conn,
            user_id,
            "item_sale",
            reward,
            "Продажа: " + item["item_name"]
        )

        conn.commit()

        return {
            "success": True,
            "earned_coins": reward,
            "balance": current_user["coins"] + reward
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Ежедневный бонус

@app.post("/api/daily")
def daily_bonus(user: dict = Depends(get_current_user)):
    user_id = user["id"]
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        current_user = get_user(conn, user_id)

        today = date.today()
        yesterday = today - timedelta(days=1)
        last_date = current_user["last_daily_date"]

        if last_date == str(today):
            raise HTTPException(
                400,
                "Сегодня бонус уже получен"
            )

        if last_date == str(yesterday):
            streak = min(current_user["daily_streak"] + 1, 7)
        else:
            streak = 1

        reward = streak * 10

        conn.execute("""
            UPDATE users
            SET coins = coins + ?,
                daily_streak = ?,
                last_daily_date = ?
            WHERE id = ?
        """, (reward, streak, str(today), user_id))

        conn.execute("""
            INSERT INTO daily_claims
            (user_id, claim_date, reward)
            VALUES (?, ?, ?)
        """, (user_id, str(today), reward))

        add_transaction(
            conn,
            user_id,
            "daily_bonus",
            reward,
            "Ежедневный бонус"
        )

        conn.commit()

        return {
            "success": True,
            "reward": reward,
            "streak": streak,
            "balance": current_user["coins"] + reward
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# История операций

@app.get("/api/transactions")
def get_transactions(user: dict = Depends(get_current_user)):
    user_id = user["id"]
    conn = get_db()

    try:
        transactions = conn.execute("""
            SELECT *
            FROM transactions
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 100
        """, (user_id,)).fetchall()

        return [dict(item) for item in transactions]

    finally:
        conn.close()


# Апгрейд предметов

@app.get("/api/upgrade/items")
def get_upgrade_items(user: dict = Depends(get_current_user)):
    conn = get_db()

    try:
        # Предметы игрока, которые можно использовать для апгрейда
        inventory = conn.execute("""
            SELECT
                inventory.id AS inventory_id,
                inventory.item_id,
                inventory.item_name,
                inventory.quality,
                case_items.market_price_coins,
                case_items.image_url,
                case_items.price_updated_at
            FROM inventory
            LEFT JOIN case_items
                ON case_items.id = inventory.item_id
            WHERE inventory.user_id = ?
            ORDER BY inventory.id DESC
        """, (user["id"],)).fetchall()

        # Предметы, которые можно получить
        targets = conn.execute("""
            SELECT
                id,
                item_name,
                quality,
                image_url,
                market_price_coins,
                price_updated_at
            FROM case_items
            WHERE market_price_coins > 0
            AND price_updated_at IS NOT NULL
            ORDER BY market_price_coins ASC
        """).fetchall()

        return {
            "success": True,
            "inventory": [dict(item) for item in inventory],
            "targets": [dict(item) for item in targets]
        }

    finally:
        conn.close()


@app.post("/api/upgrade")
def upgrade_item(
    data: dict,
    user: dict = Depends(get_current_user)
):
    inventory_id = data.get("inventory_id")
    target_item_id = data.get("target_item_id")

    if (
        not isinstance(inventory_id, int)
        or isinstance(inventory_id, bool)
        or inventory_id <= 0
    ):
        raise HTTPException(400, "Неверный предмет из инвентаря")

    if (
        not isinstance(target_item_id, int)
        or isinstance(target_item_id, bool)
        or target_item_id <= 0
    ):
        raise HTTPException(400, "Неверный целевой предмет")

    user_id = user["id"]
    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        # Проверяем исходный предмет и его владельца
        source = conn.execute("""
            SELECT
                inventory.*,
                case_items.market_price_coins,
                case_items.price_updated_at
            FROM inventory
            LEFT JOIN case_items
                ON case_items.id = inventory.item_id
            WHERE inventory.id = ?
            AND inventory.user_id = ?
        """, (inventory_id, user_id)).fetchone()

        if source is None:
            raise HTTPException(404, "Предмет в инвентаре не найден")

        if (
            source["market_price_coins"] is None
            or source["price_updated_at"] is None
            or source["market_price_coins"] <= 0
        ):
            raise HTTPException(
                400,
                "У исходного предмета нет актуальной рыночной цены"
            )

        # Проверяем предмет, который игрок хочет получить
        target = conn.execute("""
            SELECT *
            FROM case_items
            WHERE id = ?
        """, (target_item_id,)).fetchone()

        if target is None:
            raise HTTPException(404, "Целевой предмет не найден")

        if (
            target["market_price_coins"] is None
            or target["price_updated_at"] is None
            or target["market_price_coins"] <= 0
        ):
            raise HTTPException(
                400,
                "У целевого предмета нет актуальной рыночной цены"
            )

        source_price = int(source["market_price_coins"])
        target_price = int(target["market_price_coins"])

        if target_price < source_price:
            raise HTTPException(
                400,
                "Выбери предмет такой же или большей стоимости"
            )

        # Формула: стоимость исходного / стоимость целевого * 90%
        chance = min(
            90.0,
            (source_price / target_price) * 90.0
        )

        success = random.random() * 100 < chance

        # Исходный предмет сгорает в любом случае
        conn.execute("""
            DELETE FROM inventory
            WHERE id = ? AND user_id = ?
        """, (inventory_id, user_id))

        if success:
            # При успехе добавляем целевой предмет
            conn.execute("""
                INSERT INTO inventory (
                    user_id,
                    item_id,
                    item_name,
                    item_type,
                    item_category,
                    quality,
                    price
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                target["id"],
                target["item_name"],
                target["item_type"],
                target["item_category"],
                target["quality"],
                target_price
            ))

            operation = "upgrade_win"
            description = (
                f"Апгрейд: {source['item_name']} → "
                f"{target['item_name']}. Шанс: {chance:.2f}%"
            )

        else:
            operation = "upgrade_fail"
            description = (
                f"Неудачный апгрейд: {source['item_name']} → "
                f"{target['item_name']}. Шанс: {chance:.2f}%"
            )

        add_transaction(
            conn,
            user_id,
            operation,
            0,
            description
        )

        conn.commit()

        return {
            "success": True,
            "won": success,
            "chance": round(chance, 2),
            "source_item": source["item_name"],
            "target_item": target["item_name"],
            "item": dict(target) if success else None
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Админ-панель: блокировка и разблокировка игроков

@app.post("/api/admin/ban")
def admin_set_ban(
    data: dict,
    admin: dict = Depends(require_admin)
):
    user_id = data.get("user_id")
    banned = data.get("banned")
    reason = data.get("reason", "")

    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise HTTPException(400, "Неверный ID игрока")

    if not isinstance(banned, bool):
        raise HTTPException(400, "Укажите статус блокировки")

    if not isinstance(reason, str):
        raise HTTPException(400, "Неверная причина блокировки")

    reason = reason.strip()

    if len(reason) > 300:
        raise HTTPException(400, "Причина слишком длинная")

    conn = get_db()

    try:
        player = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if player is None:
            raise HTTPException(404, "Игрок не найден")

        if str(player["telegram_id"]) == str(ADMIN_ID):
            raise HTTPException(
                403,
                "Нельзя заблокировать администратора"
            )

        if banned:
            conn.execute("""
                UPDATE users
                SET is_banned = 1,
                    ban_reason = ?,
                    banned_at = CURRENT_TIMESTAMP,
                    banned_by = ?
                WHERE id = ?
            """, (
                reason or "Причина не указана",
                admin["telegram_id"],
                user_id
            ))

            message = "Игрок заблокирован"

        else:
            conn.execute("""
                UPDATE users
                SET is_banned = 0,
                    ban_reason = NULL,
                    banned_at = NULL,
                    banned_by = NULL
                WHERE id = ?
            """, (user_id,))

            message = "Игрок разблокирован"

        conn.commit()

        return {
            "success": True,
            "message": message,
            "user_id": user_id,
            "is_banned": banned
        }

    finally:
        conn.close()


# Telegram bot: admin chat menu

dp = Dispatcher()
bot = None
bot_polling_task = None


def is_telegram_admin(telegram_id):
    return bool(ADMIN_ID) and str(telegram_id) == str(ADMIN_ID)


def admin_chat_keyboard():
    """Постоянная клавиатура администратора под полем ввода Telegram."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="👥 Игроки"),
                KeyboardButton(text="💰 Баланс")
            ],
            [
                KeyboardButton(text="🚫 Блокировки"),
                KeyboardButton(text="📦 Кейсы")
            ],
            [
                KeyboardButton(text="📊 Статистика"),
                KeyboardButton(text="🔄 Цены")
            ]
        ],
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
        input_field_placeholder="Выберите раздел админ-панели"
    )


@dp.message(Command("start"))
async def bot_start(message: Message):
    if is_telegram_admin(message.from_user.id):
        await message.answer(
            "Добро пожаловать, администратор TF2Rewards!\n"
            "Панель управления находится под полем ввода.",
            reply_markup=admin_chat_keyboard()
        )
    else:
        await message.answer("Добро пожаловать в TF2Rewards!")


@dp.message(Command("admin"))
async def bot_admin_command(message: Message):
    if not is_telegram_admin(message.from_user.id):
        await message.answer("⛔ У вас нет доступа к админ-панели.")
        return

    await message.answer(
        "⚙ Админ-панель TF2Rewards\n\n"
        "Выберите нужный раздел на клавиатуре под полем ввода:",
        reply_markup=admin_chat_keyboard()
    )



@dp.message(F.text == "👥 Игроки")
async def admin_players_button(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return

    conn = get_db()
    try:
        rows = conn.execute("""
            SELECT id, username, telegram_id, coins, is_banned
            FROM users ORDER BY id DESC LIMIT 10
        """).fetchall()

        total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

        if rows:
            lines = [
                f"ID: {r['id']} | Telegram ID: {r['telegram_id']}\n"
                f"Игрок: {r['username'] or 'Без имени'} | "
                f"Монеты: {r['coins']}"
                + (" | 🚫 БАН" if r['is_banned'] else "")
                for r in rows
            ]

            answer = (
                f"👥 Игроков всего: {total}\n\n"
                + "\n\n".join(lines)
            )
        else:
            answer = "Пока игроков нет."

        await message.answer(answer, reply_markup=admin_chat_keyboard())

    finally:
        conn.close()


@dp.message(F.text == "💰 Баланс")
async def admin_balance_button(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    await message.answer(
        "💰 Управление балансом:\n"
        "/coins ID_ИГРОКА add КОЛИЧЕСТВО — добавить\n"
        "/coins ID_ИГРОКА remove КОЛИЧЕСТВО — снять\n"
        "/coins ID_ИГРОКА set КОЛИЧЕСТВО — установить\n\n"
        "ID игрока — внутренний ID из списка игроков.",
        reply_markup=admin_chat_keyboard()
    )


@dp.message(F.text == "🚫 Блокировки")
async def admin_bans_button(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    await message.answer(
        "🚫 Управление блокировками:\n"
        "/ban ID_ИГРОКА причина — заблокировать\n"
        "/unban ID_ИГРОКА — разблокировать\n\n"
        "ID игрока — внутренний ID из списка игроков.",
        reply_markup=admin_chat_keyboard()
    )


@dp.message(F.text == "📦 Кейсы")
async def admin_cases_button(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    conn = get_db()
    try:
        rows = conn.execute("SELECT id, name, price FROM cases ORDER BY id").fetchall()
        if rows:
            answer = "📦 Кейсы TF2Rewards:\n" + "\n".join(
                f"{r['id']}. {r['name']} — {r['price']} монет" for r in rows
            )
        else:
            answer = "Кейсов пока нет."
        await message.answer(answer, reply_markup=admin_chat_keyboard())
    finally:
        conn.close()


@dp.message(F.text == "📊 Статистика")
async def admin_stats_button(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    conn = get_db()
    try:
        players = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        banned = conn.execute("SELECT COUNT(*) FROM users WHERE is_banned = 1").fetchone()[0]
        inventory = conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
        opened = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE operation = 'case_open'"
        ).fetchone()[0]
        coins = conn.execute("SELECT COALESCE(SUM(coins), 0) FROM users").fetchone()[0]
        await message.answer(
            "📊 Статистика TF2Rewards:\n"
            f"Игроков: {players}\n"
            f"Заблокировано: {banned}\n"
            f"Предметов в инвентарях: {inventory}\n"
            f"Открытий кейсов: {opened}\n"
            f"Монет на балансах: {coins}",
            reply_markup=admin_chat_keyboard()
        )
    finally:
        conn.close()


@dp.message(F.text == "🔄 Цены")
async def admin_prices_button(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    await message.answer(
        "🔄 Начинаю обновление рыночных цен...",
        reply_markup=admin_chat_keyboard()
    )
    try:
        result = await asyncio.to_thread(update_market_prices, DB_PATH)
        await message.answer(
            "Обновление цен завершено.\n"
            + json.dumps(result, ensure_ascii=False, indent=2),
            reply_markup=admin_chat_keyboard()
        )
    except Exception as error:
        await message.answer(
            f"Не удалось обновить цены: {error}",
            reply_markup=admin_chat_keyboard()
        )


@dp.message(Command("coins"))
async def bot_admin_coins(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return

    parts = (message.text or "").split()
    if len(parts) != 4:
        await message.answer("Формат: /coins ID_ИГРОКА add|remove|set КОЛИЧЕСТВО")
        return

    try:
        user_id = int(parts[1])
        action = parts[2].lower()
        amount = int(parts[3])
        if user_id <= 0 or amount < 0 or action not in ("add", "remove", "set"):
            raise ValueError
        if action != "set" and amount == 0:
            raise ValueError
    except ValueError:
        await message.answer("Проверьте ID, действие и количество монет.")
        return

    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        player = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if player is None:
            await message.answer("Игрок не найден.")
            conn.rollback()
            return
        old = player["coins"]
        if action == "add":
            new = old + amount
        elif action == "remove":
            if old < amount:
                await message.answer("У игрока недостаточно монет.")
                conn.rollback()
                return
            new = old - amount
        else:
            new = amount
        conn.execute("UPDATE users SET coins = ? WHERE id = ?", (new, user_id))
        conn.execute("""
            INSERT INTO transactions (user_id, operation, amount, description)
            VALUES (?, ?, ?, ?)
        """, (user_id, "admin_" + action, new - old, f"Изменение баланса администратором {message.from_user.id}"))
        conn.commit()
        await message.answer(f"Баланс игрока {user_id}: {old} → {new} монет.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@dp.message(Command("ban"))
async def bot_admin_ban(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Формат: /ban ID_ИГРОКА причина")
        return
    try:
        user_id = int(parts[1])
        if user_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Неверный ID игрока.")
        return
    reason = parts[2] if len(parts) > 2 else "Причина не указана"
    conn = get_db()
    try:
        player = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if player is None:
            await message.answer("Игрок не найден.")
            return
        if str(player["telegram_id"]) == str(ADMIN_ID):
            await message.answer("Нельзя заблокировать администратора.")
            return
        conn.execute("""
            UPDATE users SET is_banned = 1, ban_reason = ?,
            banned_at = CURRENT_TIMESTAMP, banned_by = ? WHERE id = ?
        """, (reason[:300], message.from_user.id, user_id))
        conn.commit()
        await message.answer(f"Игрок {user_id} заблокирован. Причина: {reason[:300]}")
    finally:
        conn.close()


@dp.message(Command("unban"))
async def bot_admin_unban(message: Message):
    if not is_telegram_admin(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("Формат: /unban ID_ИГРОКА")
        return
    try:
        user_id = int(parts[1])
        if user_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Неверный ID игрока.")
        return
    conn = get_db()
    try:
        cursor = conn.execute("""
            UPDATE users SET is_banned = 0, ban_reason = NULL,
            banned_at = NULL, banned_by = NULL WHERE id = ?
        """, (user_id,))
        conn.commit()
        await message.answer("Игрок разблокирован." if cursor.rowcount else "Игрок не найден.")
    finally:
        conn.close()


@app.on_event("startup")
async def start_telegram_bot():
    global bot, bot_polling_task
    if not BOT_TOKEN:
        print("BOT_TOKEN не задан — Telegram-бот не запущен.")
        return
    bot = Bot(token=BOT_TOKEN)
    bot_polling_task = asyncio.create_task(dp.start_polling(bot))
    print("Telegram-бот TF2Rewards запущен.")


@app.on_event("shutdown")
async def stop_telegram_bot():
    global bot, bot_polling_task
    if bot_polling_task is not None:
        await dp.stop_polling()
        try:
            await bot_polling_task
        except Exception as error:
            print(f"Ошибка остановки Telegram-бота: {error}")
        bot_polling_task = None
    if bot is not None:
        await bot.session.close()
        bot = None
