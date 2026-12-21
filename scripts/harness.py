"""Start the real ASGI server on an OS-assigned loopback port, with no public test hooks."""

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.main import create_app
from app.settings import Settings
from app.storage import Order
from app.tools import OrderService


class TimedOutOrderService(OrderService):
    def get_order(self, db: Session, account: str, order_id: str) -> Order | None:
        raise TimeoutError("simulated order timeout")


@contextmanager
def running_server(app: FastAPI) -> Iterator[str]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                log_level="error",
                access_log=False,
                log_config=None,
                lifespan="on",
                timeout_graceful_shutdown=5,
                ws="none",
            )
        )
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 12
            while not server.started:
                if not worker.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Uvicorn failed to start")
                threading.Event().wait(0.01)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            if worker.is_alive():
                raise RuntimeError("Uvicorn did not shut down")


@contextmanager
def server_client(path: Path, **services) -> Iterator[httpx.Client]:
    app = create_app(Settings(db=path, demo=False), **services)
    with (
        running_server(app) as url,
        httpx.Client(base_url=url, trust_env=False, timeout=20) as client,
    ):
        yield client
