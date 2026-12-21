"""Optional local stdio bridge. The host selects a demo login once, outside tool arguments."""

import argparse
import asyncio
import json
from contextlib import suppress

import httpx
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from app.contracts import OrderQuery
from app.settings import ACCOUNTS


async def serve(port: int, account: str):
    server = Server("kotodesk-readonly")

    @server.list_tools()
    async def tools() -> list[types.Tool]:
        return [
            types.Tool(
                name="get_order",
                description="核对当前模拟账号的订单状态。不能查询其他账号，不支持写操作。",
                inputSchema=OrderQuery.model_json_schema(),
                annotations=types.ToolAnnotations(
                    readOnlyHint=True,
                    destructiveHint=False,
                    idempotentHint=True,
                    openWorldHint=False,
                ),
            )
        ]

    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5, follow_redirects=False
    ) as client:
        (await client.post("/login", json={"account": account})).raise_for_status()

        @server.call_tool()
        async def invoke(name: str, arguments: dict) -> list[types.TextContent]:
            if name != "get_order":
                raise ValueError("仅开放只读 get_order")
            query = OrderQuery.model_validate(arguments)
            try:
                response = await client.post("/orders/lookup", json=query.model_dump())
                result = response.raise_for_status().json()
            except (httpx.HTTPError, ValueError):
                result = {
                    "status": "unavailable",
                    "message": "查单服务不可用，请稍后重试或转人工。",
                }
            return [types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]

        try:
            async with stdio_server() as (reader, writer):
                await server.run(reader, writer, server.create_initialization_options())
        finally:
            with suppress(httpx.HTTPError):
                await client.post("/logout", json={})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="KotoDesk MCP · stdio, read-only")
    parser.add_argument("--account", choices=ACCOUNTS, required=True)
    parser.add_argument("--port", type=int, default=8101)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("invalid port")
    asyncio.run(serve(args.port, args.account))
