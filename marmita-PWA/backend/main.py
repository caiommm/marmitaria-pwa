import json
import secrets
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import get_connection, init_db, verify_password

TZ = ZoneInfo("America/Sao_Paulo")
app = FastAPI(title="Marmitaria PWA API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrinja ao domínio em produção
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Sessões em memória para MVP (em produção, use Redis ou JWT/cookie assinado)
ACTIVE_TOKENS: dict[str, dict[str, str]] = {}


@app.on_event("startup")
def on_startup() -> None:
    init_db()


# --- Schemas ---
class LoginRequest(BaseModel):
    username: str
    password: str


class DishCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    category: Literal["executivo", "especial"]
    price_p: float = Field(gt=0)
    price_g: float = Field(gt=0)
    active: bool = True


class DishUpdate(BaseModel):
    name: str | None = None
    category: Literal["executivo", "especial"] | None = None
    price_p: float | None = Field(default=None, gt=0)
    price_g: float | None = Field(default=None, gt=0)
    active: bool | None = None


class SideCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    active: bool = True


class SideUpdate(BaseModel):
    name: str | None = None
    active: bool | None = None


class SettingsUpdate(BaseModel):
    whatsapp_phone: str | None = None
    open_hour: str | None = None
    close_hour: str | None = None
    enforce_hours: bool | None = None
    voucher_fee_type: Literal["fixed", "percent"] | None = None
    voucher_fee_value: float | None = Field(default=None, ge=0)
    base_included_text: str | None = None


class OrderItemInput(BaseModel):
    dish_id: int
    size: Literal["P", "G"]
    quantity: int = Field(ge=1, le=30)
    sides: list[str] = Field(default_factory=list)


class AddressInput(BaseModel):
    street: str
    number: str
    neighborhood: str
    complement: str | None = ""


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    customer_phone: str = Field(min_length=8, max_length=25)
    mode: Literal["delivery", "dine_in"]
    address: AddressInput | None = None
    needs_cutlery: bool = False
    payment_method: Literal["pix", "debit", "credit", "voucher"]
    items: list[OrderItemInput] = Field(min_length=1)


class OrderStatusUpdate(BaseModel):
    status: Literal["received", "preparing", "out_for_delivery", "ready", "completed", "cancelled"]


# --- Helpers ---
def get_settings_map(conn) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def is_kitchen_open(settings: dict[str, str]) -> bool:
    if settings.get("enforce_hours", "1") != "1":
        return True
    now_str = datetime.now(TZ).strftime("%H:%M")
    return settings.get("open_hour", "09:00") <= now_str <= settings.get("close_hour", "15:00")


def require_auth(authorization: str | None = Header(default=None)) -> dict[str, str]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Não autenticado.")
    token = authorization.removeprefix("Bearer ").strip()
    user = ACTIVE_TOKENS.get(token)
    if not user:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    return user


# --- Rotas Públicas (Cliente) ---
@app.get("/api/menu")
def get_menu():
    conn = get_connection()
    settings = get_settings_map(conn)
    dishes = [dict(r) for r in conn.execute("SELECT * FROM dishes WHERE active = 1 ORDER BY category, id").fetchall()]
    sides = [dict(r) for r in conn.execute("SELECT * FROM sides WHERE active = 1 ORDER BY id").fetchall()]
    conn.close()

    return {
        "is_open": is_kitchen_open(settings),
        "open_hour": settings["open_hour"],
        "close_hour": settings["close_hour"],
        "base_included_text": settings["base_included_text"],
        "voucher_fee_type": settings["voucher_fee_type"],
        "voucher_fee_value": float(settings["voucher_fee_value"]),
        "whatsapp_phone": settings["whatsapp_phone"],
        "dishes": dishes,
        "sides": sides,
    }


@app.post("/api/orders")
def create_order(payload: OrderCreate):
    conn = get_connection()
    settings = get_settings_map(conn)

    if not is_kitchen_open(settings):
        conn.close()
        raise HTTPException(
            status_code=400,
            detail=f"Pedidos disponíveis apenas entre {settings['open_hour']} e {settings['close_hour']}.",
        )

    if payload.mode == "delivery":
        if not payload.address or not payload.address.street.strip() or not payload.address.number.strip() or not payload.address.neighborhood.strip():
            conn.close()
            raise HTTPException(status_code=400, detail="Informe rua, número e bairro para entrega.")

    active_sides = {
        r["name"].strip().lower(): r["name"]
        for r in conn.execute("SELECT name FROM sides WHERE active = 1").fetchall()
    }

    subtotal = 0.0
    normalized_items = []

    for item in payload.items:
        dish = conn.execute("SELECT * FROM dishes WHERE id = ? AND active = 1", (item.dish_id,)).fetchone()
        if not dish:
            conn.close()
            raise HTTPException(status_code=404, detail=f"Prato #{item.dish_id} indisponível.")

        # Validação de acompanhamentos por tamanho
        clean_sides = [s.strip() for s in item.sides if s.strip()]
        lower_sides = [s.lower() for s in clean_sides]

        if any(ls not in active_sides for ls in lower_sides):
            conn.close()
            raise HTTPException(status_code=400, detail="Um ou mais acompanhamentos não estão ativos hoje.")

        if item.size == "P":
            if len(clean_sides) > 1:
                conn.close()
                raise HTTPException(status_code=400, detail="Marmita P permite no máximo 1 acompanhamento.")
        else:  # Tamanho G: até 2 e OBRIGATORIAMENTE diferentes
            if len(clean_sides) > 2:
                conn.close()
                raise HTTPException(status_code=400, detail="Marmita G permite no máximo 2 acompanhamentos.")
            if len(set(lower_sides)) != len(lower_sides):
                conn.close()
                raise HTTPException(status_code=400, detail="Na marmita G, os acompanhamentos devem ser diferentes.")

        unit_price = float(dish["price_p"] if item.size == "P" else dish["price_g"])
        line_total = round(unit_price * item.quantity, 2)
        subtotal = round(subtotal + line_total, 2)

        normalized_items.append(
            {
                "dish_id": dish["id"],
                "dish_name": dish["name"],
                "category": dish["category"],
                "size": item.size,
                "quantity": item.quantity,
                "sides": [active_sides[ls] for ls in lower_sides],
                "unit_price": unit_price,
                "line_total": line_total,
            }
        )

    # Cálculo do acréscimo de voucher (definido pelo dono)
    voucher_fee = 0.0
    if payload.payment_method == "voucher":
        fee_type = settings.get("voucher_fee_type", "fixed")
        fee_val = float(settings.get("voucher_fee_value", "0"))
        if fee_type == "percent":
            voucher_fee = round(subtotal * (fee_val / 100.0), 2)
        else:
            voucher_fee = round(fee_val, 2)

    total = round(subtotal + voucher_fee, 2)
    created_at = datetime.now(TZ).isoformat(timespec="seconds")
    addr = payload.address

    cur = conn.execute(
        """
        INSERT INTO orders (
            created_at, customer_name, customer_phone, mode,
            address_street, address_number, address_neighborhood, address_complement,
            needs_cutlery, payment_method, subtotal, voucher_fee, total, status, items_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'received', ?)
        """,
        (
            created_at,
            payload.customer_name.strip(),
            payload.customer_phone.strip(),
            payload.mode,
            addr.street.strip() if addr else None,
            addr.number.strip() if addr else None,
            addr.neighborhood.strip() if addr else None,
            (addr.complement or "").strip() if addr else None,
            1 if payload.needs_cutlery else 0,
            payload.payment_method,
            subtotal,
            voucher_fee,
            total,
            json.dumps(normalized_items, ensure_ascii=False),
        ),
    )
    order_id = cur.lastrowid
    conn.commit()
    conn.close()

    return {
        "order_id": order_id,
        "subtotal": subtotal,
        "voucher_fee": voucher_fee,
        "total": total,
        "whatsapp_phone": settings["whatsapp_phone"],
        "status": "received",
    }


# --- Autenticação Admin ---
@app.post("/api/auth/login")
def login(payload: LoginRequest):
    conn = get_connection()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (payload.username.strip(),)).fetchone()
    conn.close()

    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")

    token = secrets.token_hex(24)
    ACTIVE_TOKENS[token] = {"username": user["username"], "role": user["role"]}
    return {"token": token, "username": user["username"], "role": user["role"]}


# --- Rotas Admin (Dono + Funcionário) ---
@app.get("/api/admin/dishes")
def admin_list_dishes(_user=Depends(require_auth)):
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM dishes ORDER BY category, id").fetchall()]
    conn.close()
    return rows


@app.post("/api/admin/dishes")
def admin_create_dish(payload: DishCreate, _user=Depends(require_auth)):
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO dishes (name, category, price_p, price_g, active) VALUES (?, ?, ?, ?, ?)",
        (payload.name.strip(), payload.category, payload.price_p, payload.price_g, 1 if payload.active else 0),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id}


@app.patch("/api/admin/dishes/{dish_id}")
def admin_update_dish(dish_id: int, payload: DishUpdate, _user=Depends(require_auth)):
    conn = get_connection()
    dish = conn.execute("SELECT * FROM dishes WHERE id = ?", (dish_id,)).fetchone()
    if not dish:
        conn.close()
        raise HTTPException(status_code=404, detail="Prato não encontrado.")

    name = payload.name.strip() if payload.name is not None else dish["name"]
    category = payload.category if payload.category is not None else dish["category"]
    price_p = payload.price_p if payload.price_p is not None else dish["price_p"]
    price_g = payload.price_g if payload.price_g is not None else dish["price_g"]
    active = (1 if payload.active else 0) if payload.active is not None else dish["active"]

    conn.execute(
        "UPDATE dishes SET name = ?, category = ?, price_p = ?, price_g = ?, active = ? WHERE id = ?",
        (name, category, price_p, price_g, active, dish_id),
    )
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/admin/sides")
def admin_list_sides(_user=Depends(require_auth)):
    conn = get_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM sides ORDER BY id").fetchall()]
    conn.close()
    return rows


@app.post("/api/admin/sides")
def admin_create_side(payload: SideCreate, _user=Depends(require_auth)):
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO sides (name, active) VALUES (?, ?)",
            (payload.name.strip(), 1 if payload.active else 0),
        )
        conn.commit()
    except Exception:
        conn.close()
        raise HTTPException(status_code=400, detail="Acompanhamento já cadastrado.")
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id}


@app.patch("/api/admin/sides/{side_id}")
def admin_update_side(side_id: int, payload: SideUpdate, _user=Depends(require_auth)):
    conn = get_connection()
    side = conn.execute("SELECT * FROM sides WHERE id = ?", (side_id,)).fetchone()
    if not side:
        conn.close()
        raise HTTPException(status_code=404, detail="Acompanhamento não encontrado.")

    name = payload.name.strip() if payload.name is not None else side["name"]
    active = (1 if payload.active else 0) if payload.active is not None else side["active"]
    conn.execute("UPDATE sides SET name = ?, active = ? WHERE id = ?", (name, active, side_id))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/admin/settings")
def admin_get_settings(_user=Depends(require_auth)):
    conn = get_connection()
    data = get_settings_map(conn)
    conn.close()
    return data


@app.put("/api/admin/settings")
def admin_update_settings(payload: SettingsUpdate, _user=Depends(require_auth)):
    conn = get_connection()
    updates: dict[str, str] = {}
    if payload.whatsapp_phone is not None:
        updates["whatsapp_phone"] = payload.whatsapp_phone.strip()
    if payload.open_hour is not None:
        updates["open_hour"] = payload.open_hour.strip()
    if payload.close_hour is not None:
        updates["close_hour"] = payload.close_hour.strip()
    if payload.enforce_hours is not None:
        updates["enforce_hours"] = "1" if payload.enforce_hours else "0"
    if payload.voucher_fee_type is not None:
        updates["voucher_fee_type"] = payload.voucher_fee_type
    if payload.voucher_fee_value is not None:
        updates["voucher_fee_value"] = str(payload.voucher_fee_value)
    if payload.base_included_text is not None:
        updates["base_included_text"] = payload.base_included_text.strip()

    for key, val in updates.items():
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, val))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.get("/api/admin/orders")
def admin_list_orders(date: str | None = None, _user=Depends(require_auth)):
    conn = get_connection()
    target_date = date or datetime.now(TZ).strftime("%Y-%m-%d")
    rows = conn.execute(
        "SELECT * FROM orders WHERE substr(created_at, 1, 10) = ? ORDER BY id DESC",
        (target_date,),
    ).fetchall()
    conn.close()

    orders = []
    totals_by_payment = {"pix": 0.0, "debit": 0.0, "credit": 0.0, "voucher": 0.0}
    gross_total = 0.0
    voucher_fees_total = 0.0

    for r in rows:
        item = dict(r)
        item["items"] = json.loads(item.pop("items_json"))
        orders.append(item)
        if item["status"] != "cancelled":
            pm = item["payment_method"]
            totals_by_payment[pm] = round(totals_by_payment.get(pm, 0.0) + float(item["total"]), 2)
            gross_total = round(gross_total + float(item["total"]), 2)
            voucher_fees_total = round(voucher_fees_total + float(item["voucher_fee"]), 2)

    return {
        "date": target_date,
        "orders_count": len(orders),
        "gross_total": gross_total,
        "voucher_fees_total": voucher_fees_total,
        "totals_by_payment": totals_by_payment,
        "orders": orders,
    }


@app.patch("/api/admin/orders/{order_id}/status")
def admin_update_order_status(order_id: int, payload: OrderStatusUpdate, _user=Depends(require_auth)):
    conn = get_connection()
    row = conn.execute("SELECT id FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")
    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (payload.status, order_id))
    conn.commit()
    conn.close()
    return {"ok": True}
import re


@app.get("/api/admin/customers")
def admin_list_customers(q: str | None = None, _user=Depends(require_auth)):
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT
            customer_name,
            customer_phone,
            mode,
            address_street,
            address_number,
            address_neighborhood,
            address_complement,
            total,
            status,
            created_at
        FROM orders
        ORDER BY id DESC
        """
    ).fetchall()
    conn.close()

    customers_map: dict[str, dict] = {}
    search = (q or "").strip().lower()
    search_digits = re.sub(r"\D", "", search)

    for r in rows:
        phone_digits = re.sub(r"\D", "", r["customer_phone"] or "")
        key = phone_digits or r["customer_name"].strip().lower()

        if key not in customers_map:
            address_parts = [
                p for p in [
                    r["address_street"],
                    r["address_number"],
                    r["address_neighborhood"],
                    r["address_complement"],
                ] if p
            ]
            last_address = ", ".join(address_parts) if r["mode"] == "delivery" and address_parts else "Comer na loja / Retirar"

            customers_map[key] = {
                "customer_name": r["customer_name"],
                "customer_phone": r["customer_phone"],
                "orders_count": 0,
                "total_spent": 0.0,
                "last_order_at": r["created_at"],
                "last_mode": r["mode"],
                "last_address": last_address,
            }

        entry = customers_map[key]
        entry["orders_count"] += 1
        if r["status"] != "cancelled":
            entry["total_spent"] = round(entry["total_spent"] + float(r["total"]), 2)

    customers = list(customers_map.values())
    if search:
        customers = [
            c for c in customers
            if search in c["customer_name"].lower()
            or (search_digits and search_digits in re.sub(r"\D", "", c["customer_phone"]))
        ]

    customers.sort(key=lambda c: c["last_order_at"], reverse=True)
    return {"count": len(customers), "customers": customers}