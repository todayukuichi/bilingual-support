"""Exercise real MCP initialize/list/call messages over stdio using the SDK client."""

import argparse
import asyncio
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.main import create_app
from app.settings import ROOT, Settings
from scripts.harness import running_server


async def inspect_account(port: int, account: str, own: str, other: str):
    server = StdioServerParameters(
        command=sys.executable,
        cwd=ROOT,
        args=["-X", "utf8", "-m", "scripts.order_mcp", "--account", account, "--port", str(port)],
    )
    async with stdio_client(server) as (reader, writer), ClientSession(reader, writer) as session:
        init = await session.initialize()
        listed = await session.list_tools()
        names = [t.name for t in listed.tools]
        assert names == ["get_order"]
        assert listed.tools[0].annotations.readOnlyHint is True
        assert set(listed.tools[0].inputSchema["properties"]) == {"order_id"}

        async def lookup(order_id):
            response = await session.call_tool("get_order", {"order_id": order_id})
            assert not response.isError
            return json.loads(response.content[0].text)

        verified = await lookup(own)
        not_ours = await lookup(other)
        unknown = await lookup("D999")
        assert verified["status"] == "delivered" and verified["order_id"] == own
        assert not_ours == unknown and unknown["status"] == "unverified"
        assert (await session.call_tool("get_order", {"account": "u2", "order_id": other})).isError
        assert (await session.call_tool("create_ticket", {"order_id": own})).isError
        return {
            "demo_account": account,
            "protocol": init.protocolVersion,
            "tools": names,
            "own": verified,
            "foreign_and_missing": unknown,
            "account_override_rejected": True,
            "ticket_write_rejected": True,
        }


def check(out: Path):
    with tempfile.TemporaryDirectory(prefix="koto-mcp-") as temp:
        path = Path(temp) / "db.sqlite3"
        with running_server(create_app(Settings(db=path, demo=False))) as url:
            port = urlsplit(url).port
            runs = [
                asyncio.run(inspect_account(port, *data))
                for data in (("u1", "D731", "D953"), ("u2", "D953", "D731"))
            ]
            with closing(sqlite3.connect(path)) as db:
                counts = {
                    t: db.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
                    for t in ("drafts", "tickets", "turns")
                }
                assert not any(counts.values())
                calls = db.execute(
                    "SELECT COUNT(*) FROM audit WHERE operation='get_order'"
                ).fetchone()[0]
                assert calls == 6
        report = {
            "utc": datetime.now(UTC).isoformat(),
            "sdk": version("mcp"),
            "transport": "stdio",
            "runs": runs,
            "business_rows": counts,
            "get_order_calls": calls,
        }
        out.mkdir(exist_ok=True, parents=True)
        (out / "mcp.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"MCP stdio PASS · SDK {report['sdk']} · {calls} queries · {counts}")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "local")
    check(parser.parse_args().out)
