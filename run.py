"""Local entry point. Run from the project directory using the project venv."""

import argparse
import threading
import time
import webbrowser

import httpx
import uvicorn

from app.main import create_app
from app.settings import Settings


def open_when_ready(port: int):
    url = f"http://127.0.0.1:{port}"
    with httpx.Client(timeout=1, trust_env=False) as client:
        for _ in range(40):
            try:
                if client.get(url + "/health").json().get("service") == "kotodesk":
                    webbrowser.open(url)
                    return
            except (ValueError, httpx.HTTPError, AttributeError):
                pass
            time.sleep(0.25)


def main():
    cfg = Settings.load()
    parser = argparse.ArgumentParser(description="KotoDesk 双语客服工作台")
    parser.add_argument("--host", default=cfg.host)
    parser.add_argument("--port", type=int, default=cfg.port)
    parser.add_argument("--init-only", action="store_true")
    parser.add_argument("--open", action="store_true", help="服务就绪后用默认浏览器打开")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须介于 1 和 65535 之间")
    app = create_app(cfg)
    if args.init_only:
        app.state.database.initialize()
        app.state.database.close()
        print(f"已初始化 {cfg.db_path}")
        return
    if args.open:
        threading.Thread(target=open_when_ready, args=(args.port,), daemon=True).start()
    print(
        f"KotoDesk · http://{args.host}:{args.port} · {'外部接口' if cfg.external else '本地离线'}"
    )
    uvicorn.run(app, host=args.host, port=args.port, access_log=False)


if __name__ == "__main__":
    main()
