"""Real Chromium walkthrough with a throwaway demo DB. No connection to the user's profile."""

import argparse
import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, expect, sync_playwright

from app.main import create_app
from app.settings import ROOT, Settings
from app.tools import OrderService
from scripts.harness import running_server


def choose_browser(pw, preferred: str):
    candidates = [preferred] if preferred != "auto" else ["chrome", "msedge", "chromium"]
    for channel in candidates:
        try:
            browser = pw.chromium.launch(
                channel=None if channel == "chromium" else channel, headless=True
            )
            return browser, channel
        except PlaywrightError:
            if channel == candidates[-1]:
                raise RuntimeError(
                    "找不到浏览器。安装 Chrome/Edge 或执行 python -m playwright install chromium。"
                ) from None


def capture(page: Page, directory: Path, name: str):
    page.evaluate("document.fonts.ready")
    page.screenshot(path=directory / f"{name}.png", animations="disabled")


def no_overflow(page: Page):
    bad = page.locator(
        ".workspace, .messages, .thread, .details-scroll, .topbar, .subpage, dialog[open], .input-tools"
    ).evaluate_all(
        """els => els.filter(e=>e.clientWidth && e.scrollWidth > e.clientWidth + 1)
        .map(e=>[e.className,e.scrollWidth,e.clientWidth])"""
    )
    assert not bad, bad


def check_retry(browser, path, out, errors):
    """Inject one timeout into a separate server. There is no failure switch in the page."""

    class TimeoutOnce(OrderService):
        remaining = 1

        def get_order(self, *args):
            if self.remaining:
                self.remaining -= 1
                raise TimeoutError
            return super().get_order(*args)

    app = create_app(Settings(db=path, demo=False), orders=TimeoutOnce())
    with running_server(app) as url, closing(sqlite3.connect(path)) as db:
        page = browser.new_page(locale="zh-CN", viewport={"width": 1366, "height": 768})
        page.set_default_timeout(6500)
        page.on("pageerror", lambda x: errors.append(str(x)))
        page.on("console", lambda x: errors.append(x.text) if x.type == "error" else None)
        page.on(
            "response",
            lambda x: errors.append(f"HTTP {x.status} {x.url}") if x.status >= 400 else None,
        )
        page.goto(url)
        page.locator('.auth [data-key="u1"]').click()
        box = page.locator("#message")
        box.fill("Ｄ７３１の配送状況を教えてください。")
        box.press("Enter")
        last = page.locator(".bot .bubble").last
        expect(last).to_contain_text("もう一度")
        expect(last).not_to_contain_text("配達済み")
        expect(page.locator(".details")).to_contain_text("order_timeout")
        expect(page.locator(".work-card")).to_have_count(0)
        page.locator('.details-head [data-act="trace"]').click()
        expect(page.locator("#dialog")).to_contain_text("order_timeout")
        page.locator('#dialog [data-act="close"]').click()
        capture(page, out, "07-retry")
        page.locator(".retry").click()
        expect(last).to_contain_text("配達済み")
        assert db.execute(
            "SELECT outcome FROM audit WHERE operation='get_order' ORDER BY seq"
        ).fetchall() == [("timeout",), ("ok",)]
        assert db.execute("SELECT COUNT(*) FROM tickets").fetchone() == (0,)
        page.close()


def run(out: Path, preferred="auto"):
    out.mkdir(parents=True, exist_ok=True)
    checks = []
    errors = []
    report = {"utc": datetime.now(UTC).isoformat(), "checks": checks, "browser_errors": errors}

    def passed(name):
        checks.append(name)
        print("PASS", name, flush=True)

    with tempfile.TemporaryDirectory(prefix="koto-browser-") as tmp, sync_playwright() as pw:
        path = Path(tmp) / "walkthrough.sqlite3"
        browser, channel = choose_browser(pw, preferred)
        report.update(browser=channel, version=browser.version)
        with (
            running_server(create_app(Settings(db=path, demo=True))) as url,
            closing(sqlite3.connect(path)) as db,
        ):
            context = browser.new_context(locale="zh-CN", viewport={"width": 1440, "height": 900})
            page = context.new_page()
            external_requests = []
            network = {"application_requests": 0, "internal_resources": 0, "external_requests": 0}
            report["network"] = network

            def observe(req):
                # Downloading a chat can open Edge's own edge://downloads-hub UI.
                # Its browser resources are local. Continue checking every network
                # URL from every page, including any request made by that UI.
                parts = urlsplit(req.url)
                if req.url.startswith(url + "/"):
                    network["application_requests"] += 1
                elif parts.scheme in {"edge", "chrome", "about", "data"} or req.url.startswith(
                    "blob:" + url + "/"
                ):
                    network["internal_resources"] += 1
                else:
                    network["external_requests"] += 1
                    external_requests.append((parts.scheme, parts.hostname, parts.port))

            context.on("request", observe)
            page.set_default_timeout(6500)
            page.on("pageerror", lambda x: errors.append(str(x)))
            page.on("console", lambda x: errors.append(x.text) if x.type == "error" else None)
            page.on(
                "response",
                lambda x: errors.append(f"HTTP {x.status} {x.url}") if x.status >= 400 else None,
            )

            def click(name):
                page.get_by_role("button", name=name, exact=True).first.click()

            def act(name):
                page.locator(f'button[data-act="{name}"]:visible').first.click()

            def assert_rows(query, expected):
                value = db.execute(query).fetchall()
                assert value == expected, (query, value)

            def latest(text):
                expect(page.locator(".bot .bubble").last).to_contain_text(text)

            def type_send(text):
                box = page.locator("#message")
                box.fill(text)
                box.press("Enter")

            try:
                page.goto(url + "/")
                latest("印刷を続ける")
                expect(page.locator(".chat-row")).to_have_count(5)
                expect(page.locator(".details .source-card")).to_contain_text("A2")
                expect(page.locator(".details .source-card")).to_contain_text("sample-v1")
                assert_rows("SELECT count(*) FROM tickets", [(0,)])
                capture(page, out, "01-workspace")
                passed("首访自动登录 u1，5 条离线示例会话，A2 原文和版本可见，工单表为空")
                for width, height in [
                    (1920, 1080),
                    (1440, 900),
                    (1366, 768),
                    (1280, 720),
                    (1101, 768),
                    (1024, 768),
                    (821, 700),
                    (768, 1024),
                    (390, 844),
                    (360, 740),
                    (320, 660),
                ]:
                    page.set_viewport_size({"width": width, "height": height})
                    no_overflow(page)
                    expect(page.locator(".send")).to_be_in_viewport()
                    if width in (1366, 390):
                        capture(page, out, f"layout-{width}")
                passed("11 种视口下主区无横向溢出，发送按钮在屏内")
                page.set_viewport_size({"width": 1440, "height": 900})
                page.locator(".source-chip").first.click()
                expect(page.locator(".source-card")).to_contain_text("S2")
                act("latest")
                page.locator(".source-card").click()
                expect(page.locator("#dialog")).to_contain_text("纸仓中没有标签卷")
                click("关闭")
                act("trace")
                expect(page.locator("#dialog")).to_contain_text("ask")
                click("关闭")
                passed("按轮次切换依据，查看资料原文及运行记录")
                act("guide")
                act("start")
                latest("型番")
                expect(page.locator(".source-card")).to_contain_text("S2")
                click("K31")
                latest("ロール")
                expect(page.locator(".source-card")).to_contain_text("A2")
                click("切换到 K46")
                latest("ラベル幅")
                expect(page.locator(".source-card")).to_contain_text("B2")
                expect(page.locator(".thread-title")).to_contain_text("K46")
                capture(page, out, "02-switch-model")
                passed("快速开始发起全角 E04，追问后点击 K31，再切换 K46，依据从 S2 到 A2 到 B2")
                click("查询订单")
                latest("配達済み")
                expect(page.locator(".tool-line")).to_contain_text("D731")
                click("申请换货")
                latest("下書き")
                expect(page.locator(".thread-title")).to_contain_text("D731 换货申请")
                expect(page.locator(".work-card")).to_contain_text("已送达")
                assert_rows("SELECT state FROM drafts", [("pending",)])
                assert_rows("SELECT COUNT(*) FROM tickets", [(0,)])
                page.reload()
                latest("下書き")
                expect(page.locator(".work-card")).to_be_visible()
                capture(page, out, "03-pending")
                passed("查单、申请、刷新恢复，草稿 1 行，未确认工单 0 行")
                click("确认登记")
                latest("審査待ち")
                row = db.execute("SELECT id, status FROM tickets").fetchall()
                assert len(row) == 1 and row[0][1] == "pending_review"
                number = row[0][0]
                report["ticket_id"] = number
                latest(number)
                expect(page.locator(".send")).to_be_enabled()
                page.locator("#message").fill("K46 可以连接蓝牙吗？")
                click("发送消息")
                latest("不支持蓝牙")
                assert_rows("SELECT COUNT(*) FROM tickets", [(1,)])
                passed("确认草稿后可直接用发送按钮继续咨询，不影响已有工单")
                click("售后工单")
                page.locator(".ticket-table button").click()
                act("verify-ticket")
                expect(page.locator("#dialog")).to_contain_text("未重复登记")
                assert page.locator("#dialog").inner_text().count(number) == 2
                assert_rows("SELECT count(*) FROM tickets", [(1,)])
                capture(page, out, "04-replay")
                click("关闭")
                passed("确认登记后待审核，网页重放同一请求返回相同编号，工单表仍为 1 行")
                click("知识库")
                expect(page.locator(".doc")).to_have_count(9)
                click("K46")
                expect(page.locator(".doc")).to_have_count(3)
                page.locator("#sub-search").fill("E04")
                expect(page.locator(".doc")).to_have_count(1)
                page.locator(".doc").first.click()
                expect(page.locator("#dialog")).to_contain_text("ラベル幅")
                click("关闭")
                page.locator("#sub-search").fill("")
                click("全部资料")
                capture(page, out, "05-library")
                passed("资料库筛选、搜索和查看日文资料")
                click("客服工作台")
                second = context.new_page()
                second.goto(url)
                expect(second.locator(".account")).to_contain_text("u1")
                expect(second.locator(".tiny-ticket")).to_have_count(1)
                act("accounts")
                page.locator('#dialog [data-key="u2"]').click()
                expect(page.locator(".account")).to_contain_text("u2")
                expect(second.locator(".account")).to_contain_text("u2")
                expect(second.locator(".chat-row")).to_have_count(0)
                expect(second.locator(".tiny-ticket")).to_have_count(0)
                second.close()
                passed("同浏览器双标签页切换账号后同步刷新，旧账号会话和工单已隐藏")
                expect(page.locator(".chat-row")).to_have_count(0)
                expect(page.locator(".dock-empty")).to_be_visible()
                type_send("我的订单 D731 送到了吗？")
                latest("未能核对")
                expect(page.locator(".details")).not_to_contain_text("K31")
                type_send("D953 换货")
                latest("草稿")
                click("取消草稿")
                latest("已取消")
                assert_rows("SELECT count(*) FROM tickets WHERE owner='u2'", [(0,)])
                passed("u2 看不到 u1 会话、工单和订单状态，可为自己的订单生成并取消草稿")
                click("新建会话")
                act("examples")
                page.locator(".example-row").filter(has_text="比较标签宽度").click()
                expect(page.locator("#message")).to_have_value(
                    "K31 和 K46 都能用 18 毫米标签卷吗？"
                )
                click("发送消息")
                latest("K46 支持 18")
                expect(page.locator(".source-card")).to_have_count(2)
                passed("示例填入、发送和双来源对照")
                act("manage")
                with page.expect_download() as transfer:
                    act("export")
                export_path = Path(tmp) / "chat.json"
                transfer.value.save_as(export_path)
                raw = export_path.read_text(encoding="utf-8")
                exported = json.loads(raw)
                assert exported["turns"][-1]["source_ids"] == ["A3", "B3"]
                assert "K46 支持 18" in exported["turns"][-1]["note"]
                assert number not in raw and "koto_session" not in raw
                passed("导出当前会话 JSON，核对双语证据与内部备注，不含上个账号的工单或会话令牌")
                act("manage")
                page.locator("#new-title").fill("复核标签宽度")
                click("保存")
                expect(page.locator(".thread-title")).to_contain_text("复核标签宽度")
                act("manage")
                act("pin")
                expect(page.locator(".chat-row").first).to_contain_text("复核标签宽度")
                act("manage")
                act("archive")
                expect(page.locator(".chat-row")).to_have_count(1)
                act("archived")
                page.locator(".chat-row").first.click()
                expect(page.locator(".thread-title")).to_contain_text("复核标签宽度")
                act("manage")
                act("archive")
                page.locator("#chat-filter").fill("宽度")
                expect(page.locator(".chat-row")).to_have_count(1)
                passed("重命名、置顶、归档、恢复及搜索会话")
                page.set_viewport_size({"width": 390, "height": 844})
                click("打开会话列表")
                click("新建会话")
                type_send("D953の交換をお願いしたいです。")
                latest("下書き")
                expect(page.locator(".work-card")).to_be_in_viewport()
                no_overflow(page)
                capture(page, out, "06-mobile-confirm")
                click("确认登记")
                latest("審査待ち")
                assert_rows("SELECT COUNT(*) FROM tickets WHERE owner='u2'", [(1,)])
                click("切换辅助面板")
                expect(page.locator(".work-card")).to_contain_text("待人工审核")
                click("关闭辅助面板")
                passed("390 像素宽的侧栏、输入、抽屉式确认和工单结果")
                act("accounts")
                act("logout")
                page.reload()
                expect(page.locator(".auth")).to_be_visible()
                page.locator('.auth [data-key="u1"]').click()
                expect(page.locator(".tiny-ticket")).to_have_count(1)
                assert_rows("PRAGMA integrity_check", [("ok",)])
                assert_rows("PRAGMA foreign_key_check", [])
                passed("退出后刷新仍停留在登录页，重新选择 u1 恢复原工单，实库完整性检查通过")
                page.set_viewport_size({"width": 1366, "height": 768})
                click("新建会话")
                type_send("订单 D731 申请换货")
                expect(page.locator(".existing-ticket")).to_contain_text("已有 1 条待审核申请")
                click("取消草稿")
                latest("已取消")
                expect(page.locator(".send")).to_be_enabled()
                assert_rows("SELECT COUNT(*) FROM tickets WHERE owner='u1'", [(1,)])
                passed("同一订单另建申请时提示已有待审核工单，取消新草稿后仍可发送")
                for inquiry, expected, withdrawal, closed in (
                    (
                        "D731の交換は希望していません。届いたかどうかだけ教えてください。",
                        "配達済み",
                        "やっぱりやめます。",
                        "取り消しました",
                    ),
                    (
                        "我只是想了解一下 D731 换货需要哪些材料，先不用申请",
                        "人工客服",
                        "先不换了，帮我取消刚才的申请",
                        "已取消",
                    ),
                ):
                    click("新建会话")
                    type_send(inquiry)
                    latest(expected)
                    assert_rows("SELECT COUNT(*) FROM drafts WHERE state='pending'", [(0,)])
                    type_send("D731 申请换货")
                    latest("草稿已生成")
                    (draft_id,) = db.execute(
                        "SELECT id FROM drafts WHERE state='pending'"
                    ).fetchone()
                    type_send(withdrawal)
                    latest(closed)
                    page.reload()
                    latest(closed)
                    expect(page.locator(".task-link")).to_have_count(0)
                    expect(page.get_by_role("button", name="确认登记", exact=True)).to_have_count(0)
                    stale = context.request.post(
                        f"{url}/tickets/{draft_id}/confirm",
                        data={"request_id": "stale-" + draft_id},
                        headers={"Origin": url},
                    )
                    assert stale.status == 409, stale.text()
                    assert_rows("SELECT COUNT(*) FROM tickets WHERE owner='u1'", [(1,)])
                    passed(
                        f"咨询无草稿，明确申请后发送「{withdrawal}」，刷新无确认入口，旧请求 409"
                    )
                click("新建会话")
                user_input = 'メッセージの原文 <b>示例</b> & "日本語" ' + "Ａ" * 920
                type_send(user_input)
                latest("担当者")
                entry = page.locator(".user .bubble").last
                expect(entry).to_have_text(user_input)
                expect(entry.locator("b")).to_have_count(0)
                no_overflow(page)
                page.set_viewport_size({"width": 320, "height": 660})
                no_overflow(page)
                expect(page.locator(".send")).to_be_in_viewport()
                passed("含尖括号和超长连续字符的消息按原文显示，窄屏可继续输入")
                assert network["application_requests"] > 0 and not external_requests, (
                    external_requests
                )
                passed("离线工作台的页面、字体、图标及业务请求均未访问外部站点")
                report["final_rows"] = {
                    t: db.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
                    for t in ("conversations", "drafts", "tickets")
                }
                check_retry(browser, Path(tmp) / "retry.sqlite3", out, errors)
                passed("另起临时服务模拟一次查单超时，页面未泄露状态，可查看错误原因并重试成功")
                assert not errors, errors
                passed("检查期间未发现脚本错误、浏览器错误日志或 HTTP 错误响应")
            except BaseException:
                print("ERRORS", errors)
                capture(page, out, "failure")
                print(page.locator("body").inner_text()[-1300:])
                raise
            finally:
                context.close()
                browser.close()
    (out / "browser.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"浏览器验收通过 {len(checks)} 项，{channel} {report['version']}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "local" / "browser")
    parser.add_argument(
        "--channel", choices=["auto", "chrome", "msedge", "chromium"], default="auto"
    )
    options = parser.parse_args()
    run(options.out, options.channel)
