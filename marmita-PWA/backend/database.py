import hashlib
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "marmitaria.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected = stored_hash.split("$", 1)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return digest == expected


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('owner', 'staff'))
        );

        CREATE TABLE IF NOT EXISTS dishes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL CHECK(category IN ('executivo', 'especial')),
            price_p REAL NOT NULL,
            price_g REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS sides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            mode TEXT NOT NULL CHECK(mode IN ('delivery', 'dine_in')),
            address_street TEXT,
            address_number TEXT,
            address_neighborhood TEXT,
            address_complement TEXT,
            needs_cutlery INTEGER NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL CHECK(payment_method IN ('pix', 'debit', 'credit', 'voucher')),
            subtotal REAL NOT NULL,
            voucher_fee REAL NOT NULL DEFAULT 0,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'received' CHECK(status IN ('received', 'preparing', 'out_for_delivery', 'ready', 'completed', 'cancelled')),
            items_json TEXT NOT NULL
        );
        """
    )

    # Usuários iniciais (dono + 1 funcionário)
    default_users = [
        ("dono", hash_password("dono123"), "owner"),
        ("funcionario", hash_password("func123"), "staff"),
    ]
    for username, pw_hash, role in default_users:
        cur.execute(
            "INSERT OR IGNORE INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            (username, pw_hash, role),
        )

    # Configurações padrão (taxa de voucher em aberto -> 0 até o dono definir)
    default_settings = {
        "whatsapp_phone": "5521999999999",
        "open_hour": "09:00",
        "close_hour": "15:00",
        "enforce_hours": "1",
        "voucher_fee_type": "fixed",  # 'fixed' (R$) ou 'percent' (%)
        "voucher_fee_value": "0",     # Em aberto para o dono definir
        "base_included_text": "Arroz branco, feijão preto e farofa",
    }
    for key, value in default_settings.items():
        cur.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )

    # Cardápio inicial se estiver vazio
    existing_dishes = cur.execute("SELECT COUNT(*) AS cnt FROM dishes").fetchone()["cnt"]
    if existing_dishes == 0:
        seed_dishes = [
            ("Frango grelhado", "executivo", 22.0, 28.0, 1),
            ("Calabresa", "executivo", 22.0, 28.0, 1),
            ("Ovo frito", "executivo", 20.0, 26.0, 1),
            ("Frango empanado", "executivo", 23.0, 29.0, 1),
            ("Costela com agrião", "especial", 27.0, 34.0, 1),
            ("Feijoada", "especial", 28.0, 35.0, 1),
            ("Peixe frito", "especial", 27.0, 34.0, 1),
            ("Peixe empanado", "especial", 27.0, 34.0, 1),
            ("Frango à milanesa", "especial", 26.0, 33.0, 1),
        ]
        cur.executemany(
            "INSERT INTO dishes (name, category, price_p, price_g, active) VALUES (?, ?, ?, ?, ?)",
            seed_dishes,
        )

    # Acompanhamentos iniciais se estiver vazio
    existing_sides = cur.execute("SELECT COUNT(*) AS cnt FROM sides").fetchone()["cnt"]
    if existing_sides == 0:
        seed_sides = [
            ("Fritas", 1),
            ("Mix de legumes", 1),
        ]
        cur.executemany(
            "INSERT INTO sides (name, active) VALUES (?, ?)",
            seed_sides,
        )

    conn.commit()
    conn.close()