
import json
import sqlite3
import time
import urllib.request
import urllib.error
import urllib.parse

from datetime import datetime, timezone


# Настройки источников цен

PRICEDB_URL = "https://pricedb.io"
KEY_SKU = "5021;6"

STEAM_APP_ID = 440
STEAM_COUNTRY = "UA"

STEAM_KEY_NAME = "Mann Co. Supply Crate Key"

COINS_PER_UAH = 200
STORE_MARKUP = 0.05

HISTORY_LIMIT = 6


def request_json(url, data=None):
    """Отправляет запрос и получает JSON."""

    headers = {
        "Accept": "application/json",
        "User-Agent": "TF2Rewards/1.0"
    }

    if data is not None:
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        url,
        data=data,
        headers=headers
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=60
        ) as response:
            return json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:
        raise RuntimeError(
            f"Ошибка HTTP {error.code} "
            f"при запросе к {urllib.parse.urlparse(url).netloc}"
        )

    except Exception as error:
        raise RuntimeError(f"Ошибка запроса: {error}")


def normalize_name(name):
    """Нормализует название предмета."""

    return " ".join(str(name).lower().split())


def get_steam_key_price():
    """Получает цену TF2-ключа в гривнах через TastyRock и НБУ."""

    data = request_json(
        "https://tastyrock.com/api/public/prices/440"
    )

    items = data.get("items", [])

    key_item = next(
        (
            item for item in items
            if item.get("market_hash_name") == STEAM_KEY_NAME
        ),
        None
    )

    if not key_item or not key_item.get("price_cents"):
        raise RuntimeError(
            "TastyRock не вернул цену Mann Co. Supply Crate Key"
        )

    price_usd = float(key_item["price_cents"]) / 100

    exchange_data = request_json(
        "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchangeNew?json&valcode=USD"
    )

    if isinstance(exchange_data, dict):
        rates = exchange_data.get("value", [])
    else:
        rates = exchange_data

    if not rates:
        raise RuntimeError("НБУ не вернул курс доллара")

    usd_to_uah = float(rates[0]["rate"])

    return price_usd * usd_to_uah


def get_price_catalog():
    """Получает каталог предметов и их SKU из PriceDB."""

    data = request_json(
        f"{PRICEDB_URL}/api/items"
    )

    if isinstance(data, dict):
        items = data.get("value", data.get("items", []))
    else:
        items = data

    catalog = {}

    for item in items:
        name = item.get("name")
        sku = item.get("sku")

        if name and sku:
            catalog[normalize_name(name)] = sku

    return catalog


def get_bulk_prices(skus):
    """Получает цены нескольких предметов."""

    result = []

    for start in range(0, len(skus), 100):
        batch = skus[start:start + 100]

        body = json.dumps({
            "skus": batch
        }).encode("utf-8")

        data = request_json(
            f"{PRICEDB_URL}/api/items-bulk",
            data=body
        )

        if isinstance(data, dict):
            items = data.get("value", [])
        else:
            items = data

        result.extend(items)

        time.sleep(0.2)

    return result


def get_item_image_url(sku):
    """Получает ссылку на изображение предмета."""

    if not sku:
        return None

    url = (
        "https://sku.pricedb.io/api/sku/"
        + urllib.parse.quote(str(sku), safe=";")
        + "/image"
    )

    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "TF2Rewards/1.0"
            }
        )

        with urllib.request.urlopen(
            request,
            timeout=30
        ) as response:
            image_url = response.geturl()

        if image_url.startswith("http://"):
            image_url = "https://" + image_url[7:]

        return image_url

    except Exception:
        return None


def get_sell_metal(item_data, key_metal):
    """Переводит цену продажи предмета в металл."""

    sell = item_data.get("sell", {})

    keys = float(sell.get("keys", 0) or 0)
    metal = float(sell.get("metal", 0) or 0)

    return keys * key_metal + metal


def prepare_database(conn):
    """Подготавливает таблицы и столбцы базы данных."""

    columns = {
        row[1]
        for row in conn.execute(
            "PRAGMA table_info(case_items)"
        ).fetchall()
    }

    required_columns = {
        "market_sku": "TEXT",
        "market_price_metal": "REAL",
        "market_price_uah": "REAL",
        "market_price_coins": "INTEGER",
        "store_price_coins": "INTEGER",
        "market_source": "TEXT",
        "price_updated_at": "TEXT",
        "image_url": "TEXT"
    }

    for column, column_type in required_columns.items():
        if column not in columns:
            conn.execute(
                f"ALTER TABLE case_items "
                f"ADD COLUMN {column} {column_type}"
            )

    conn.execute("""
        CREATE TABLE IF NOT EXISTS market_price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL,
            price_metal REAL NOT NULL,
            price_uah REAL NOT NULL,
            price_coins INTEGER NOT NULL,
            source TEXT,
            recorded_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_market_history_item_date
        ON market_price_history(item_id, recorded_at)
    """)

    conn.commit()


def get_average_price(conn, item_id):
    """Считает среднюю цену по последним шести обновлениям."""

    rows = conn.execute("""
        SELECT price_coins
        FROM market_price_history
        WHERE item_id = ?
        ORDER BY id DESC
        LIMIT ?
    """, (item_id, HISTORY_LIMIT)).fetchall()

    if not rows:
        return None

    prices = [row[0] for row in rows]

    return round(sum(prices) / len(prices))


def update_market_prices(db_path):
    """Обновляет рыночные цены и изображения предметов TF2."""

    conn = sqlite3.connect(db_path)

    try:
        prepare_database(conn)

        items = conn.execute("""
            SELECT id, item_name, market_sku
            FROM case_items
        """).fetchall()

        missing_skus = []

        for item_id, item_name, market_sku in items:
            if not market_sku:
                missing_skus.append(
                    (item_id, item_name)
                )

        if missing_skus:
            catalog = get_price_catalog()

            for item_id, item_name in missing_skus:
                sku = catalog.get(
                    normalize_name(item_name)
                )

                if sku:
                    conn.execute("""
                        UPDATE case_items
                        SET market_sku = ?
                        WHERE id = ?
                    """, (sku, item_id))

            conn.commit()

        items = conn.execute("""
            SELECT id, item_name, market_sku
            FROM case_items
            WHERE market_sku IS NOT NULL
              AND market_sku != ''
        """).fetchall()

        # Получаем ссылки на изображения

        images_updated = 0

        for item_id, item_name, sku in items:
            image_url = get_item_image_url(sku)

            if image_url:
                conn.execute("""
                    UPDATE case_items
                    SET image_url = ?
                    WHERE id = ?
                """, (image_url, item_id))

                images_updated += 1

        conn.commit()

        # Получаем цены

        key_price_uah = get_steam_key_price()

        skus = [KEY_SKU]

        for item_id, item_name, sku in items:
            skus.append(sku)

        skus = list(dict.fromkeys(skus))

        price_data = get_bulk_prices(skus)

        price_map = {}

        for item in price_data:
            sku = item.get("sku")

            if sku:
                price_map[sku] = item

        key_data = price_map.get(KEY_SKU)

        if not key_data:
            raise RuntimeError(
                "PriceDB не вернул цену Mann Co. Supply Crate Key"
            )

        key_price_metal = get_sell_metal(
            key_data,
            1
        )

        if key_price_metal <= 0:
            raise RuntimeError(
                "Некорректная цена ключа в PriceDB"
            )

        updated = 0
        not_found = []

        now = datetime.now(timezone.utc).isoformat()

        for item_id, item_name, sku in items:
            item_data = price_map.get(sku)

            if not item_data:
                not_found.append(item_name)
                continue

            price_metal = get_sell_metal(
                item_data,
                key_price_metal
            )

            if price_metal <= 0:
                not_found.append(item_name)
                continue

            price_uah = (
                price_metal / key_price_metal
            ) * key_price_uah

            price_coins = max(
                1,
                round(price_uah * COINS_PER_UAH)
            )

            conn.execute("""
                INSERT INTO market_price_history (
                    item_id,
                    price_metal,
                    price_uah,
                    price_coins,
                    source,
                    recorded_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                item_id,
                price_metal,
                price_uah,
                price_coins,
                item_data.get("source", "bptf"),
                now
            ))

            average_coins = get_average_price(
                conn,
                item_id
            )

            store_price = round(
                average_coins * (1 + STORE_MARKUP)
            )

            conn.execute("""
                UPDATE case_items
                SET
                    price = ?,
                    market_price_metal = ?,
                    market_price_uah = ?,
                    market_price_coins = ?,
                    store_price_coins = ?,
                    market_source = ?,
                    price_updated_at = ?
                WHERE id = ?
            """, (
                average_coins,
                price_metal,
                price_uah,
                average_coins,
                store_price,
                item_data.get("source", "bptf"),
                now,
                item_id
            ))

            updated += 1

        conn.commit()

        return {
            "success": True,
            "updated": updated,
            "images_updated": images_updated,
            "not_found": len(not_found),
            "not_found_items": not_found,
            "key_price_uah": round(key_price_uah, 2),
            "key_price_metal": key_price_metal,
            "coins_per_uah": COINS_PER_UAH,
            "history_limit": HISTORY_LIMIT
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
