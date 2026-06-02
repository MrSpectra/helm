"""CLI entry: `python -m helm_core`."""
from __future__ import annotations

import socket
import sys

import uvicorn

from helm_core.config import DB_PATH, HELM_HOST, HELM_PORT


def _server_already_running(host: str, port: int) -> bool:
    """True если на host:port кто-то уже слушает (Helm уже работает).

    Single-instance guard: предотвращает «миллион серверов» на одном порту -
    второй инстанс молча выходит вместо того чтобы плодиться/перебивать порт.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        return s.connect_ex((host, port)) == 0


def main() -> None:
    if _server_already_running(HELM_HOST, HELM_PORT):
        print(
            f"helm-core: порт {HELM_PORT} уже занят - Helm уже работает. "
            f"Второй сервер не нужен, выхожу."
        )
        sys.exit(0)

    # импорт app откладываем до прохождения guard - не тащить тяжёлый app
    # (роуты/сервисы) в процесс, который тут же завершится.
    from helm_core.app import app

    print(f"helm-core starting on http://{HELM_HOST}:{HELM_PORT}  (db: {DB_PATH})")
    uvicorn.run(app, host=HELM_HOST, port=HELM_PORT, log_level="info")


if __name__ == "__main__":
    main()
