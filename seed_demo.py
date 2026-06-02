# -*- coding: utf-8 -*-
"""Seed the demo database with FAKE, anonymized data.

Run once after first boot (which creates the schema), or standalone - it calls
init_db() itself. Safe to re-run: it clears the demo tables first.

    python seed_demo.py

All clients, projects, payments and crypto lots below are invented. There are
NO real names, contacts, amounts, balances or holdings.
"""
from __future__ import annotations

import time

from helm_core.db import db, init_db

NOW = time.time()


def _clear(conn):
    for t in ("client_payments", "clients", "salary_withdrawals",
              "tasks", "projects", "deadlines",
              "crypto_lots", "crypto_deposits"):
        try:
            conn.execute(f"DELETE FROM {t}")
        except Exception:
            pass


PROJECTS = [
    ("acme-landing", r"C:\Users\you\HelmProjects\acme-landing", "Marketing landing page for Acme Corp", "ready"),
    ("beta-crm", r"C:\Users\you\HelmProjects\beta-crm", "Internal CRM rebuild for Beta LLC", "in_review"),
    ("gamma-bot", r"C:\Users\you\HelmProjects\gamma-bot", "Support chatbot for Gamma Inc", "planned"),
]
TASKS = {
    "acme-landing": [
        ("Hero section + responsive layout", "done", 1),
        ("Contact form with validation", "done", 2),
        ("Lighthouse pass > 90", "queued", 3),
    ],
    "beta-crm": [
        ("Migrate legacy contacts table", "in_progress", 1),
        ("Role-based access control", "backlog", 2),
    ],
    "gamma-bot": [
        ("Define intents + fallback flow", "backlog", 2),
    ],
}

CLIENTS = [
    ("Acme Corp", "@acme_demo", "Acme Corp", "in_progress", "good", 80000, 30000, "Лендинг + интеграции (демо-данные)"),
    ("Beta LLC", "beta@example.com", "Beta LLC", "advance_received", "normal", 120000, 40000, "CRM rebuild (демо)"),
    ("Gamma Inc", "+1-555-0100", "Gamma Inc", "interested", "normal", 50000, 0, "Чат-бот, обсуждаем ТЗ (демо)"),
    ("Delta Studio", "@delta_demo", "Delta Studio", "paid", "good", 65000, 65000, "Завершён, оплачен (демо)"),
]
PAYMENTS = [
    (0, "payment", 30000, "Аванс"),
    (1, "payment", 40000, "Аванс"),
    (3, "payment", 32500, "Аванс"),
    (3, "payment", 32500, "Финальная оплата"),
]


def main() -> None:
    init_db()
    with db() as conn:
        _clear(conn)

        proj_ids: dict[str, int] = {}
        for name, path, vision, status in PROJECTS:
            cur = conn.execute(
                "INSERT INTO projects (name, path, vision, project_status, created_at) VALUES (?,?,?,?,?)",
                (name, path, vision, status, NOW),
            )
            proj_ids[name] = cur.lastrowid

        for name, tasks in TASKS.items():
            pid = proj_ids[name]
            for i, (title, st, prio) in enumerate(tasks):
                conn.execute(
                    "INSERT INTO tasks (project_id, title, priority, status, queue_order, created_at) VALUES (?,?,?,?,?,?)",
                    (pid, title, prio, st, i, NOW),
                )

        client_ids: list[int] = []
        for name, contact, company, status, tier, price, advance, notes in CLIENTS:
            cur = conn.execute(
                "INSERT INTO clients (name, contact, company, status, tier, price, advance, notes, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (name, contact, company, status, tier, price, advance, notes, NOW, NOW),
            )
            client_ids.append(cur.lastrowid)

        for ci, ptype, amount, note in PAYMENTS:
            conn.execute(
                "INSERT INTO client_payments (client_id, type, amount, note, created_at) VALUES (?,?,?,?,?)",
                (client_ids[ci], ptype, amount, note, NOW),
            )

        conn.execute(
            "INSERT INTO deadlines (title, due_at, tag, client_id, created_at) VALUES (?,?,?,?,?)",
            ("Acme landing - финальная сдача", NOW + 7 * 86400, "client", client_ids[0], NOW),
        )
        conn.execute(
            "INSERT INTO deadlines (title, due_at, tag, client_id, created_at) VALUES (?,?,?,?,?)",
            ("Beta CRM - демо для заказчика", NOW + 14 * 86400, "client", client_ids[1], NOW),
        )

        # Crypto module intentionally seeded EMPTY (no real holdings). The coins
        # catalog (BTC/ETH/TON/...) is created by db migrations; the portfolio
        # (crypto_lots / crypto_deposits) stays empty in the demo.

        conn.commit()

    print("Demo data seeded:")
    print(f"  projects: {len(PROJECTS)}  tasks: {sum(len(v) for v in TASKS.values())}")
    print(f"  clients:  {len(CLIENTS)}  payments: {len(PAYMENTS)}")
    print("  crypto portfolio: empty (no real holdings)")


if __name__ == "__main__":
    main()
