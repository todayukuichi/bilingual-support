"""Server-sent progress events for a POST. Never stream unvalidated model text."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator

from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from .contracts import Ask
from .service import SupportService
from .tools import Problem

logger = logging.getLogger("uvicorn.error")


def ask_stream(service: SupportService, owner: str, body: Ask, trace: str) -> StreamingResponse:
    async def generate() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def progress(stage: str):
            loop.call_soon_threadsafe(
                queue.put_nowait, ("stage", {"stage": stage, "trace_id": trace})
            )

        async def process():
            try:
                result = await run_in_threadpool(service.ask, owner, body, trace, progress=progress)
                await queue.put(("result", result))
            except Problem as exc:
                await queue.put(
                    (
                        "error",
                        {
                            "status": exc.status,
                            "code": exc.code,
                            "detail": exc.detail,
                            "trace_id": trace,
                        },
                    )
                )
            except Exception as exc:
                logger.error("trace=%s streaming_failure=%s", trace, type(exc).__name__)
                await queue.put(
                    (
                        "error",
                        {
                            "status": 503,
                            "code": "service_error",
                            "detail": "处理失败，请刷新核对后重试。",
                            "trace_id": trace,
                        },
                    )
                )

        async with asyncio.TaskGroup() as group:
            group.create_task(process())
            while True:
                try:
                    event, data = await asyncio.wait_for(queue.get(), timeout=10)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                yield f"event: {event}\ndata: {payload}\n\n"
                if event in ("result", "error"):
                    break

    return StreamingResponse(
        generate(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )
