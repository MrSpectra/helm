import sqlite3

from helm_core.config import DB_PATH

conn = sqlite3.connect(str(DB_PATH))
conn.row_factory = sqlite3.Row
cur = conn.cursor()

tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print('Таблицы:', [t['name'] for t in tables])

print()
print('=== salary_withdrawals ===')
try:
    rows = cur.execute("SELECT * FROM salary_withdrawals").fetchall()
    for r in rows: print(dict(r))
    if not rows: print('пусто')
except Exception as e:
    print('Ошибка:', e)

print()
print('=== clients ===')
rows = cur.execute("SELECT id, name, full_price, paid, status, archived, referral_name, referral_fee, referral_paid FROM clients").fetchall()
for r in rows: print(dict(r))

print()
print('=== client_payments ===')
rows = cur.execute("SELECT * FROM client_payments").fetchall()
for r in rows: print(dict(r))

conn.close()
