"""/clients - CRM with payment history and revision tracking."""
from __future__ import annotations
import time
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from helm_core.db import db

router = APIRouter(prefix="/clients", tags=["clients"])


class ClientIn(BaseModel):
    name: str
    contact: str = ""
    company: str = ""
    status: str = "interested"
    tier: str = "normal"
    price: float = 0
    advance: float = 0
    notes: str = ""
    project_id: Optional[int] = None
    deadline_at: Optional[float] = None
    referral_name: str = ""
    referral_fee: float = 0
    referral_paid: int = 0


class PaymentIn(BaseModel):
    type: str = "payment"   # payment | revision | note
    amount: float = 0
    note: str = ""
    referral_name: str = ""
    referral_fee: float = 0


@router.get("")
def list_clients(archived: int = 0):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM clients WHERE archived=? ORDER BY created_at DESC",
            (archived,)
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/{client_id}")
def get_client(client_id: int):
    with db() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    if not row:
        raise HTTPException(404, "client not found")
    return dict(row)


@router.post("")
def create_client(body: ClientIn):
    now = time.time()
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO clients
               (name,contact,company,status,tier,price,advance,notes,project_id,deadline_at,referral_name,referral_fee,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (body.name, body.contact, body.company, body.status, body.tier,
             body.price, body.advance, body.notes, body.project_id, body.deadline_at,
             body.referral_name, body.referral_fee, now, now)
        )
        cid = cur.lastrowid
        # Если передан аванс - создаём первый платёж
        if body.advance and body.advance > 0:
            conn.execute(
                "INSERT INTO client_payments (client_id,type,amount,note,created_at) VALUES (?,?,?,?,?)",
                (cid, "payment", body.advance, "Аванс", now)
            )
        conn.commit()
        row = conn.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()
    return dict(row)


@router.patch("/{client_id}")
def update_client(client_id: int, body: dict):
    allowed = {"name", "contact", "company", "status", "tier", "price", "advance",
               "notes", "project_id", "project_folder", "revisions_count", "deadline_at",
               "referral_name", "referral_fee", "referral_paid"}
    fields = {k: v for k, v in body.items() if k in allowed}
    if not fields:
        raise HTTPException(400, "no valid fields")
    fields["updated_at"] = time.time()
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE clients SET {sets} WHERE id=?", (*fields.values(), client_id))
        conn.commit()
        row = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    if not row:
        raise HTTPException(404, "client not found")
    return dict(row)


@router.delete("/{client_id}")
def delete_client(client_id: int):
    with db() as conn:
        conn.execute("DELETE FROM clients WHERE id=?", (client_id,))
        conn.commit()
    return {"ok": True}


@router.get("/by-folder/{folder}")
def get_client_by_folder(folder: str):
    """Найти клиента по привязанной папке проекта."""
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM clients WHERE project_folder=? AND archived=0 LIMIT 1",
            (folder,)
        ).fetchone()
    if not row:
        return {"found": False, "client": None}
    return {"found": True, "client": dict(row)}


# ── Bulk status change ────────────────────────────────────────────────────────

class StatusMove(BaseModel):
    status: Optional[str] = None
    archived: Optional[int] = None   # 0 = активный, 1 = архив

@router.post("/{client_id}/move")
def move_client(client_id: int, body: StatusMove):
    """Быстрая смена статуса / архивирование."""
    now = time.time()
    allowed_statuses = {
        "interested", "awaiting_advance", "advance_received",
        "in_progress", "revisions", "ready", "ready_call", "paid",
    }
    fields = {}
    if body.status is not None:
        if body.status not in allowed_statuses:
            raise HTTPException(400, f"unknown status: {body.status}")
        fields["status"] = body.status
    if body.archived is not None:
        fields["archived"] = body.archived
    if not fields:
        raise HTTPException(400, "nothing to update")
    fields["updated_at"] = now
    sets = ", ".join(f"{k}=?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE clients SET {sets} WHERE id=?", (*fields.values(), client_id))
        conn.commit()
        row = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    if not row:
        raise HTTPException(404, "client not found")
    return dict(row)


# ── Salary / Month-close ─────────────────────────────────────────────────────

class SalaryCloseIn(BaseModel):
    month_key: str           # "2026-05"
    received: float = 0
    tax: float = 0
    salary_a: float = 0
    salary_b: float = 0
    ai_cost: float = 0
    referral_total: float = 0
    other: float = 0
    note: str = ""
    manual: int = 1


@router.get("/salary/months")
def salary_months():
    """Все закрытые месяцы из БД."""
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM salary_withdrawals ORDER BY month_key DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@router.post("/salary/close")
def salary_close(body: SalaryCloseIn):
    """Закрыть месяц - зафиксировать выплаты."""
    now = time.time()
    total_withdrawn = body.salary_a + body.salary_b + body.ai_cost + body.referral_total + body.other + body.tax
    with db() as conn:
        conn.execute(
            """INSERT INTO salary_withdrawals
               (month_key,received,tax,salary_a,salary_b,ai_cost,referral_total,other,total_withdrawn,note,manual,closed_at,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(month_key) DO UPDATE SET
                 received=excluded.received,tax=excluded.tax,
                 salary_a=excluded.salary_a,salary_b=excluded.salary_b,
                 ai_cost=excluded.ai_cost,referral_total=excluded.referral_total,
                 other=excluded.other,total_withdrawn=excluded.total_withdrawn,
                 note=excluded.note,manual=excluded.manual,closed_at=excluded.closed_at""",
            (body.month_key, body.received, body.tax, body.salary_a, body.salary_b,
             body.ai_cost, body.referral_total, body.other, total_withdrawn,
             body.note, body.manual, now, now)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM salary_withdrawals WHERE month_key=?", (body.month_key,)).fetchone()
    return dict(row)


@router.delete("/salary/months/{month_key}")
def salary_open(month_key: str):
    """Открыть (разморозить) закрытый месяц."""
    with db() as conn:
        conn.execute("DELETE FROM salary_withdrawals WHERE month_key=?", (month_key,))
        conn.commit()
    return {"ok": True, "month_key": month_key}


# ── Payments / Revisions ─────────────────────────────────────────────────────

@router.get("/payments/all")
def all_payments():
    """Все платежи всех клиентов - для месячной аналитики."""
    with db() as conn:
        rows = conn.execute(
            """SELECT cp.*, c.name as client_name, c.archived as client_archived
               FROM client_payments cp
               JOIN clients c ON c.id = cp.client_id
               ORDER BY cp.created_at DESC""",
        ).fetchall()
    return [dict(r) for r in rows]

@router.get("/{client_id}/payments")
def list_payments(client_id: int):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM client_payments WHERE client_id=? ORDER BY created_at DESC",
            (client_id,)
        ).fetchall()
    return [dict(r) for r in rows]


@router.post("/{client_id}/payments")
def add_payment(client_id: int, body: PaymentIn):
    now = time.time()
    with db() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
        if not row:
            raise HTTPException(404, "client not found")
        conn.execute(
            "INSERT INTO client_payments (client_id,type,amount,note,referral_name,referral_fee,created_at) VALUES (?,?,?,?,?,?,?)",
            (client_id, body.type, body.amount, body.note, body.referral_name, body.referral_fee, now)
        )
        # Если это платёж - обновляем advance (накапливаем)
        if body.type == "payment" and body.amount > 0:
            new_advance = (row["advance"] or 0) + body.amount
            conn.execute(
                "UPDATE clients SET advance=?, updated_at=? WHERE id=?",
                (new_advance, now, client_id)
            )
            # Если у платежа есть реферал - синхронизируем на уровень клиента
            if body.referral_name and body.referral_fee > 0:
                conn.execute(
                    "UPDATE clients SET referral_name=?, referral_fee=?, updated_at=? WHERE id=?",
                    (body.referral_name, body.referral_fee, now, client_id)
                )
        # Если правка - только счётчик
        elif body.type == "revision":
            conn.execute(
                "UPDATE clients SET revisions_count=revisions_count+1, updated_at=? WHERE id=?",
                (now, client_id)
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    return {"client": dict(updated), "event": {"type": body.type, "amount": body.amount}}


@router.delete("/{client_id}/payments/{payment_id}")
def delete_payment(client_id: int, payment_id: int):
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM client_payments WHERE id=? AND client_id=?",
            (payment_id, client_id)
        ).fetchone()
        if not row:
            raise HTTPException(404, "payment not found")
        # Если платёж - вычитаем из advance
        if row["type"] == "payment" and row["amount"] > 0:
            conn.execute(
                "UPDATE clients SET advance=MAX(0, advance-?), updated_at=? WHERE id=?",
                (row["amount"], time.time(), client_id)
            )
        elif row["type"] == "revision":
            conn.execute(
                "UPDATE clients SET revisions_count=MAX(0, revisions_count-1), updated_at=? WHERE id=?",
                (time.time(), client_id)
            )
        conn.execute("DELETE FROM client_payments WHERE id=?", (payment_id,))
        conn.commit()
    return {"ok": True}


# ── Smart Load - разбор свободного текста через Claude CLI ──────────────────

class SmartLoadIn(BaseModel):
    text: str

_SMART_PROMPT = """Ты CRM-ассистент. Из свободного текста извлеки данные о клиенте.

ВЕРНИ ТОЛЬКО JSON-объект (без markdown, без пояснений):
{{
  "name": "Имя клиента (обязательно)",
  "contact": "контакт: @telegram, телефон, VK-ссылка или email",
  "company": "компания или ИП (пусто если нет)",
  "status": "один из: interested | awaiting_advance | advance_received | in_progress | revisions | ready | paid",
  "tier": "один из: good | normal | bad",
  "price": 0,
  "advance": 0,
  "notes": "всё важное что не вошло в другие поля",
  "deadline_at": null,
  "payment_event": null,
  "revision_note": null,
  "referral_name": "",
  "referral_fee": 0
}}

Правила:
- status: упомянут интерес → interested, ждём аванс → awaiting_advance, аванс получен → advance_received, в работе → in_progress, правки → revisions, готово → ready, оплачено → paid
- tier: хороший надёжный → good, обычный → normal, плохой проблемный кинул → bad
- price и advance - числа в рублях (0 если неизвестно)
- deadline_at - unix timestamp если упомянута дата, иначе null
- payment_event - если упомянута НОВАЯ оплата (не аванс при создании), укажи: {{"amount": X, "note": "..."}}
- revision_note - если упомянуты правки (НЕ оплата), укажи строку-описание
- referral_name - если упомянуто кто привёл клиента / реферал / порекомендовал (имя/ник), иначе пусто
- referral_fee - вознаграждение рефералу в рублях если упомянуто, иначе 0

ТЕКСТ:
{TEXT}

JSON:"""


@router.post("/smart-load")
async def smart_load(body: SmartLoadIn):
    """Разбор свободного текста → создание/обновление клиента через Claude CLI."""
    import json
    import re
    import tempfile
    from pathlib import Path

    text = body.text.strip()
    if not text:
        raise HTTPException(400, "text required")

    # ── Запускаем Claude CLI ─────────────────────────────────────────────────
    try:
        from helm_core.services import claude_runner
    except Exception as e:
        raise HTTPException(503, f"claude_runner недоступен: {e}")

    ok, where = claude_runner.check_available()
    if not ok:
        raise HTTPException(503, "Claude CLI не найден")

    prompt = _SMART_PROMPT.replace("{TEXT}", text[:4000])
    tmpdir = tempfile.mkdtemp(prefix="helm-smart-client-")
    log_path = str(Path(tmpdir) / "out.log")

    try:
        res = await claude_runner.run(
            prompt=prompt, cwd=tmpdir, log_path=log_path, timeout_sec=60.0
        )
    except Exception as e:
        raise HTTPException(500, f"Claude ошибка: {e}")

    if res.exit_code != 0 or res.timed_out:
        raise HTTPException(500, "Claude не ответил вовремя")

    # Читаем output (после маркера "--- output ---")
    raw = ""
    try:
        full = Path(log_path).read_text(encoding="utf-8", errors="ignore")
        marker = "--- output ---"
        idx = full.find(marker)
        raw = full[idx + len(marker):].strip() if idx >= 0 else full.strip()
    except Exception:
        pass

    # Убираем markdown-обёртку
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    raw = re.sub(r"\s*```\s*$", "", raw)

    # Извлекаем JSON - пробуем прямой парс, затем первый {...} блок
    parsed = None
    try:
        parsed = json.loads(raw)
    except Exception:
        m2 = re.search(r'\{[\s\S]+\}', raw)
        if m2:
            try:
                parsed = json.loads(m2.group())
            except Exception:
                pass

    if not parsed or not parsed.get("name", "").strip():
        raise HTTPException(422, f"Claude не вернул JSON с именем. Raw: {raw[:300]}")

    now = time.time()
    name = parsed["name"].strip()

    # ── Ищем существующего клиента ───────────────────────────────────────────
    with db() as conn:
        existing = conn.execute(
            "SELECT * FROM clients WHERE LOWER(name) LIKE ?",
            (f"%{name.lower()}%",)
        ).fetchone()

    payment_event  = parsed.pop("payment_event",  None)
    revision_note  = parsed.pop("revision_note",  None)

    allowed = {"name","contact","company","status","tier","price","advance","notes","deadline_at","referral_name","referral_fee"}
    fields = {k: v for k,v in parsed.items() if k in allowed and v is not None}

    if existing:
        # Обновляем
        fields["updated_at"] = now
        sets = ", ".join(f"{k}=?" for k in fields)
        with db() as conn:
            conn.execute(f"UPDATE clients SET {sets} WHERE id=?", (*fields.values(), existing["id"]))
            conn.commit()
            client = dict(conn.execute("SELECT * FROM clients WHERE id=?", (existing["id"],)).fetchone())
        action = "updated"
        cid = existing["id"]
    else:
        # Создаём
        fields.setdefault("status", "interested")
        fields.setdefault("tier", "normal")
        fields.setdefault("price", 0)
        fields.setdefault("advance", 0)
        fields.setdefault("notes", "")
        fields["created_at"] = now
        fields["updated_at"] = now
        cols = ", ".join(fields.keys())
        placeholders = ", ".join("?" * len(fields))
        with db() as conn:
            cur = conn.execute(
                f"INSERT INTO clients ({cols}) VALUES ({placeholders})",
                tuple(fields.values())
            )
            cid = cur.lastrowid
            # Если advance > 0 - создаём payment event
            adv = float(fields.get("advance", 0) or 0)
            if adv > 0:
                conn.execute(
                    "INSERT INTO client_payments (client_id,type,amount,note,created_at) VALUES (?,?,?,?,?)",
                    (cid, "payment", adv, "Аванс", now)
                )
            conn.commit()
            client = dict(conn.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone())
        action = "created"

    # ── Доп. платёж ─────────────────────────────────────────────────────────
    if payment_event and isinstance(payment_event, dict):
        amt = float(payment_event.get("amount", 0) or 0)
        if amt > 0:
            with db() as conn:
                conn.execute(
                    "INSERT INTO client_payments (client_id,type,amount,note,created_at) VALUES (?,?,?,?,?)",
                    (cid, "payment", amt, payment_event.get("note","Платёж"), now)
                )
                new_adv = (client.get("advance") or 0) + amt
                conn.execute("UPDATE clients SET advance=?, updated_at=? WHERE id=?", (new_adv, now, cid))
                conn.commit()

    # ── Правка ──────────────────────────────────────────────────────────────
    if revision_note and isinstance(revision_note, str):
        with db() as conn:
            conn.execute(
                "INSERT INTO client_payments (client_id,type,amount,note,created_at) VALUES (?,?,?,?,?)",
                (cid, "revision", 0, revision_note, now)
            )
            conn.execute(
                "UPDATE clients SET revisions_count=revisions_count+1, updated_at=? WHERE id=?",
                (now, cid)
            )
            conn.commit()

    return {
        "action": action,
        "client": client,
        "payment_added": bool(payment_event),
        "revision_added": bool(revision_note),
    }
