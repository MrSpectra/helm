# Helm - личная full-stack система управления (демо, обезличено)

> **Demo / portfolio build.** Это публичная, обезличенная копия рабочей системы.
> Все секреты вырезаны, реальные клиенты/финансы/крипто-балансы заменены на
> вымышленные демо-данные. Личные модули (персональные боты, ассистенты)
> исключены целиком. Оригинал - приватный.

Helm - это локальный «центр управления» одного разработчика: оркестратор
проектов и задач, мини-CRM для клиентов, трекинг дедлайнов и крипто-портфеля,
плюс интеграция с Claude Code CLI для автономного прогона задач по проектам.
Всё работает локально на одном порту (`:7777`), данные - в одном SQLite-файле.

---

## Проблема, которую решает

У фрилансера/инди-разработчика контекст размазан по десяткам мест: задачи в
голове, клиенты в заметках, дедлайны в календаре, прогон AI-агентов в терминале.
Helm сводит это в один экран:

- **Проекты и задачи** - очередь, статусы, приоритеты, авто-прогон через Claude CLI,
  параллельные воркеры, лог активности, авто-саммари сессий.
- **CRM** - клиенты, статусы сделок (канбан), платежи, рефералки, помесячная сводка.
- **Дедлайны** - привязка к проектам/клиентам, цветовая срочность.
- **Крипто-портфель** - лоты, депозиты, P&L (реализованный/нереализованный),
  мульти-валютный учёт (RUB/CZK), агрегатор цен (CoinGecko → Binance → CryptoCompare),
  сигналы «позиция в диапазоне» (buy/hold/sell). В демо портфель пустой.
- **Live-дашборд** - SSE-стрим событий, активные задачи, токены/стоимость Claude.

---

## Стек

| Слой        | Технологии |
|-------------|-----------|
| Backend     | **Python · FastAPI · uvicorn · Pydantic v2** |
| Хранилище   | **SQLite** (версионируемые миграции, WAL) |
| Frontend    | **React 18** (babel-in-browser, без бандлера) + **Tailwind** |
| Realtime    | **Server-Sent Events** (in-process pub/sub) |
| Интеграции  | Claude Code CLI, GitHub CLI, Telegram (опционально), Anthropic Batch API |

> Фронтенд намеренно без сборки: каждый `.jsx` грузится отдельным
> `<script type="text/babel">`, что упрощает локальный запуск и отладку.

---

## Архитектура

```
helm_core/                 FastAPI backend
├── app.py                  app factory + lifespan + middleware + статика
├── __main__.py             python -m helm_core  →  uvicorn на :7777
├── config.py               пути и startup-only знания (всё остальное в БД)
├── db.py                   SQLite-схема + версионируемые миграции + db() контекст
├── models.py               Pydantic request/response модели
├── settings_store.py       типизированные runtime-настройки (single source of truth)
├── events.py               EventBus (SSE fan-out) + durable event log
├── routes/                 43 модуля, ~200 эндпоинтов (resilient-загрузчик)
│   ├── projects, tasks, task_actions, project_actions, sessions, directives
│   ├── clients, deadlines            ← CRM + сроки
│   ├── crypto, crypto_coins, crypto_prices   ← портфель + цены + сигналы
│   ├── ingest, improve, reviews, edits       ← AI-интеграция (Claude CLI/Batch)
│   ├── control, rate_limit, workers, backup, restart, shutdown
│   └── health, metrics, feed, search, events, ...
└── services/               35 модулей бизнес-логики
    ├── worker_pool, claude_runner, ingest, smart_ingest, batch_*  ← движок задач
    ├── crypto_sources                ← каскадный агрегатор цен
    ├── backup, retention, timeout, rate_limit_watcher             ← фоновые лупы
    └── github_integration, terminal_launcher, finalize, ...

web/                        React frontend
├── index.html              стили (Tailwind config + большой design-system CSS)
├── src/core.jsx            api-клиент, иконки, toast
├── src/components/         chrome (Sidebar/Topbar), atoms, widgets, modals
└── src/views/              dashboard, project, clients, deadlines, events, settings
```

**Ключевые решения:**

- **Resilient route loader** (`routes/__init__.py`): если один модуль не
  импортируется - логируем и пропускаем, остальные поднимаются. Опечатка в одном
  роуте не роняет весь сервер. Статус виден на `GET /health/routes`.
- **Версионируемые миграции** (`db.py`): базовая схема + список
  `(version, SQL)`, применяемых ровно один раз, идемпотентно на каждом старте.
- **Settings как single source of truth**: всё runtime-настраиваемое живёт в
  таблице `settings`; на первом старте сидится из `HELM_*` env-переменных.
- **Встроенный пул воркеров**: параллельный прогон задач прямо внутри процесса
  сервера, с heartbeat и контролем лимитов.

---

## Запуск на демо-данных

Требуется Python 3.11+.

```bash
# 1. зависимости
pip install -r requirements.txt

# 2. (опционально) скопировать пример конфигурации
cp .env.example .env        # всё опционально; без .env тоже работает

# 3. засеять вымышленные демо-данные (Acme Corp, fake-проекты/платежи)
python seed_demo.py

# 4. поднять сервер
python -m helm_core
# → http://127.0.0.1:7777
```

Открой `http://127.0.0.1:7777` - увидишь дашборд с демо-проектами, клиентами и
дедлайнами. Крипто-портфель в демо пустой (реальные холдинги не показываем).

API-доки (OpenAPI): `http://127.0.0.1:7777/docs`.

---

## Что вырезано в этой публичной копии

- Все `.env` и любые токены/ключи - только `.env.example` с плейсхолдерами.
- Реальная БД - заменена на схему + `seed_demo.py` с вымышленными данными.
- Реальные финансы/зарплаты/имена клиентов - обобщены (Доля A/B, Acme Corp…).
- Личные крипто-балансы и интеграция с конкретной биржей - убраны (логика и
  архитектура портфеля сохранены, данные пустые).
- Персональные модули-ассистенты, чат-боты с личностью, личные пути и контакты -
  исключены целиком.

> Демо отражает архитектуру и инженерные решения, не личные данные автора.
