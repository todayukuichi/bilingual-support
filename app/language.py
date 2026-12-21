"""Deterministic bilingual slot filling. No dataset examples or answer keys are read."""

import re
import unicodedata

from .contracts import Context, Lang, Topic

MODEL = re.compile(r"(?<![A-Z0-9])([A-Z]{1,3})[\s-]?([0-9]{1,5})(?![A-Z0-9])")
ORDER = re.compile(r"(?<![A-Z0-9])D[\s-]?(\d{1,16})(?![A-Z0-9])")
WIDTH = re.compile(
    r"(?<![A-Z0-9.])((?:\d{1,3}\s*(?:[,、/+和与及或と]|AND)\s*)*\d{1,3})\s*"
    r"(?:MM|ミリ(?:メートル)?|毫米|公厘)"
)
INVALID_ORDER = re.compile(r"(?<![A-Z0-9])D[\s-]?[A-Z0-9]*[0-9][A-Z0-9]*")
NEW_ORDER_REFERENCE = re.compile(
    r"另[一外个笔单]|其他|别的|下一[个笔单]|新订单|换个|换一[个笔单]|改成|更正|弄错|写错|"
    r"別の|別件|別注文|ほかの|他の|次の|新しい|違う|訂正|変更|間違|"
    r"单号|订单编号|注文番号|伝票番号|[0-9]{3,}|(?<![A-Z0-9])[A-Z]{3,}"
)
UNSUPPORTED = re.compile(
    r"保证期|保修|质保|保証|修理|修复费|维修费|售[后後]费|费用|收费|費用|料金|多少钱|价格|価格|退款|退钱|退货|返金|返品|赔偿|补偿|折扣|优惠券|发票|发货时间|到货时间|什么时候到|何日で届|いつ届|到着予定|暗証番号|パスワード|运费|送料|免费|無料|有料|いくら|何円|到着日|到達日|邮费|保养期|保固|地址|住所|发到哪|修改订单|キャンセル|取消订单|撤销订单"
)
EXCHANGE = re.compile(
    r"换货|换机|换新|更换商品|换一台|退换|交换|交換|取り替え|取替え|取りかえ|取替"
)
DECLINED_EXCHANGE = re.compile(
    rf"(?:取消|撤销|不要|不想|不用|不需要|不打算|放弃|キャンセル|取り消|しない).{{0,10}}(?:{EXCHANGE.pattern})|"
    rf"不(?:再|要|想|用|需要|打算)?(?:更)?(?:{EXCHANGE.pattern})|"
    rf"(?:{EXCHANGE.pattern}).{{0,10}}(?:不要|中止|取消|しない|しません|しなく|したく(?:ない|ありません)|"
    r"必要ありません|いりません|キャンセル|取り消|やめ)"
)
WITHDRAWAL = re.compile(
    r"(?:取消|撤销|撤回|放弃|作废).{0,8}(?:申请|草稿|换货)|(?:申请|草稿).{0,6}(?:取消|撤销|撤回)|"
    r"不换了|不(?:再|想|用|要|需要)?申请(?:了|换货|[。!]|$)|拒绝换货|暂缓换货|"
    r"^(?:请|帮我)?(?:撤回|撤销|取消)(?:吧|了)?[。!]*$|"
    r"(?:交換|申請|希望).{0,10}(?:希望し(?:ていません|てない|ない|ません)|取り下げ|取り消|取消|やめ|しません)|"
    r"^(?:やっぱり|やはり)?(?:やめます|やめてください|取り消してください|キャンセルします)[。!]*$"
)
EXCHANGE_INFO = re.compile(
    r"咨询|了解|问问|请教|条件|材料|流程|手续|如何|怎么|哪些|能否|可否|是否|可以换|"
    r"可能ですか|できますか|できる|方法|手続き|必要な|書類|教えて|について|"
    r"吗|么|[?]|(?:です|ます|でしょう)か[。!]*$"
)
EXCHANGE_REQUEST = re.compile(
    rf"(?:想|要|申请|请|帮我|麻烦|办理|希望).{{0,12}}(?:{EXCHANGE.pattern})|"
    rf"(?:{EXCHANGE.pattern}).{{0,8}}(?:申请|お願い|したい|希望|ください|申請します)|"
    rf"^(?:(?:订单号?|注文番号)?\s*[DK][ -]?\d+\s*(?:の|的)?\s*)*(?:{EXCHANGE.pattern})[。!]*$"
)


def withdraws_exchange(text: str) -> bool:
    # A question about cancellation must not close an existing application.
    if re.search(
        r"不(?:要|用|想)?(?:取消|撤回|撤销)|キャンセルしない|取り消さない|"
        r"(?:如何|怎么|能否|可以|是否|怎样).{0,6}(?:取消|撤回|撤销)|"
        r"(?:取消|撤回|撤销).{0,14}(?:吗|[?]|方法|流程)|"
        r"(?:取り消|キャンセル|取り下げ).{0,10}(?:方法|できますか|せますか|[?])",
        text,
    ):
        return False
    return bool(DECLINED_EXCHANGE.search(text) or WITHDRAWAL.search(text))


LOGISTICS_QUESTION = re.compile(
    r"查|物流|状态|配送|状況|どこ|运输|送达|待って|確認|届|追跡|配達|签收"
)
REVIEW_QUESTION = re.compile(
    r"换货.{0,12}(?:进度|进展|状态|成功了|通过|批了|结果|审核|到哪一步|已经登记)|"
    r"交換.{0,12}(?:進捗|状況|結果|承認|審査|ステータス|受理され)|"
    r"(?:已经|已提交|上次|之前|先ほど|申請済み).{0,10}(?:换货申请|交換申請)"
)
ORDER_WORDS = re.compile(
    r"订单|查单|单号|物流|快递|包裹|送[到达]|签收|发货|在途|运输|配送|配達|注文|発送|荷物|届[いきか]|お届け|出荷|追跡"
)
CONNECTION = re.compile(
    r"蓝牙|藍牙|連接|连接|连[不上接]|联网|配[对對]|接続|繋|つな|ペアリング|ブルートゥース|BLUETOOTH|WI[\s-]?FI|無線|无线|添加打印机|プリンターを追加|连手机|手机.*怎么连|绑定|配网|スマホ.*連携"
)
DEVICE_SETUP = re.compile(
    r"(?:プリンター|印刷機|デバイス|機器)(?:の|を)?(?:登録|追加)|"
    r"アプリ(?:内)?(?:に|で).{0,12}(?:登録|追加)|"
    r"(?:应用|APP).{0,12}(?:添加|登记|注册|绑定)(?:设备|打印机)|添加设备"
)
WIDTH_WORDS = re.compile(
    r"ラベル幅|ラベルの幅|ラベル.*(?:対応|使え|利用|サイズ)|用紙幅|宽度|标签宽|纸宽|耗材|适配|适用|兼容|どの幅|何ミリ|多宽|哪种标签|标签尺寸|几毫米|何MM"
)
PRODUCT_TOPICS = ("error", "connection", "width")
FOLLOWUP_WORDS = re.compile(
    r"[\s。？！!?、,.:，~～]|我使用的|我用的|我的是|我用|用的|型号|换成|改成|改为|"
    r"使用的是|打印机|请问|怎么办|怎么处理|怎么样|实际是|不是|更正|订正|切换到|"
    r"呢|那就|那|是|的|新|ではなく|じゃなく|だったら|でした|です|では|なら|"
    r"の場合|こちら|型番|機種|型式|品番|モデル|机型|怎么|どう|なります|変えて|変更|それでは|じゃあ|だと|"
    r"お願いします|使っています|使っている|でしょうか|のほう|使ってます|プリンター|"
    r"すみません|ごめんなさい|間違えました|訂正|実は|抱歉|不好意思|说错了|就是|换成了|"
    r"わたし|私|は|を|の|に|で|か"
)


def normalize(text: str) -> str:
    clean = unicodedata.normalize("NFKC", text).upper()
    clean = re.sub(r"[‐‑‒–—−ー](?=\d|FI)", "-", clean)
    # Compact model + error notation ("K31E04") is common in mobile messages.
    clean = re.sub(r"(?<![A-Z0-9])(K[\s-]?\d{1,5})(?=E\d+(?![A-Z0-9]))", r"\1 ", clean)
    return re.sub(r"\s+", " ", clean).strip()


def language(text: str, fallback: Lang) -> Lang:
    if re.search(
        r"[\u3041-\u309f\u30a1-\u30fa]|注文|交換|配送状況|保証|配達|接続|幅設定|型番|送料", text
    ):
        return "ja"
    if re.search(r"[\u3400-\u9fff]", text):
        return "zh"
    return fallback


def model_names(text: str) -> list[str]:
    # A correction ("不是 K31，是 K46" / "K31 ではなく K46") has one active model.
    matches = [
        prefix + number
        for prefix, number in MODEL.findall(text)
        if prefix not in {"E", "D", "MM", "FI", "GHZ"}
    ]
    if (
        re.search(r"不是|改[成为]|实际是|说错|更正|ではなく|じゃなく|訂正|間違い", text)
        and len(matches) > 1
    ):
        matches = matches[-1:]
    return list(dict.fromkeys(matches))


def infer_topic(text: str) -> Topic:
    if UNSUPPORTED.search(text):
        return "unsupported"
    if REVIEW_QUESTION.search(text):
        return "exchange_review"
    if withdraws_exchange(text) or DECLINED_EXCHANGE.search(text):
        if LOGISTICS_QUESTION.search(text) and (ORDER_WORDS.search(text) or ORDER.search(text)):
            return "order"
        return "unsupported"
    errors = re.findall(r"(?<![A-Z0-9])E[\s-]?(\d+)(?![A-Z0-9])", text)
    if any(code != "04" for code in errors):
        return "unsupported"
    # Exchanging a roll is product troubleshooting, not a product exchange request.
    if EXCHANGE.search(text) and not re.search(
        r"(?:ラベル|用紙|紙|ロール|テープ|電池)(?:を|の)?交換|换新(?:标签|纸|一卷)|换新(?:的)?标签卷",
        text,
    ):
        if EXCHANGE_INFO.search(text) or not EXCHANGE_REQUEST.search(text):
            if re.search(r"取消|撤回|撤销|取り消|取り下げ", text):
                return "unsupported"
            return "exchange_review"
        return "exchange"
    if errors:
        return "error"
    if ORDER_WORDS.search(text) or ORDER.search(text):
        return "order"
    if CONNECTION.search(text) or (
        DEVICE_SETUP.search(text) and not re.search(r"会員|アカウント|账号|会员", text)
    ):
        return "connection"
    if WIDTH.search(text) or WIDTH_WORDS.search(text):
        return "width"
    return "unknown"


def interpret(message: str, previous: Context) -> Context:
    text = normalize(message)
    lang = language(text, previous.lang)
    models = model_names(text)
    orders = list(dict.fromkeys("D" + n for n in ORDER.findall(text)))
    topic = infer_topic(text)
    if previous.topic in ("exchange", "exchange_review") and (
        re.fullmatch(r"(?:确认(?:提交|登记)?|直接建单|確定|申請を確定)(?:[。!！])?", text)
        or (topic == "unknown" and re.search(r"审核|通过了吗|批了吗|審査|承認|進捗", text))
    ):
        topic = "exchange_review"
    widths = list(
        dict.fromkeys(int(n) for group in WIDTH.findall(text) for n in re.findall(r"\d+", group))
    )
    if len(orders) > 1 or INVALID_ORDER.search(ORDER.sub("", text)):
        return Context(lang=lang, topic="unsupported")
    if topic == "width" and re.search(r"\d+\.\d+\s*(?:MM|毫米|ミリ)", text):
        return Context(lang=lang, topic="unsupported", models=models)
    if (
        previous.awaiting == "order"
        and orders
        and topic == "order"
        and not LOGISTICS_QUESTION.search(text)
    ):
        topic = previous.topic
    short_followup = len(text) < 72 and not FOLLOWUP_WORDS.sub("", MODEL.sub("", text))
    if topic == "unknown" and models and previous.topic in PRODUCT_TOPICS and short_followup:
        topic = previous.topic
    if topic in PRODUCT_TOPICS:
        if (
            topic == previous.topic == "width"
            and not widths
            and short_followup
            and previous.width_mm is not None
        ):
            widths = [previous.width_mm, *previous.other_widths_mm]
        return Context(
            lang=lang,
            topic=topic,
            models=models or previous.models,
            width_mm=widths[0] if topic == "width" and widths else None,
            other_widths_mm=widths[1:] if topic == "width" else [],
        )
    if topic in ("order", "exchange"):
        # Reuse the preceding order for a bare follow-up, but never when the
        # customer signals a different purchase or supplies an unrecognised code.
        remembered = None if NEW_ORDER_REFERENCE.search(text) else previous.order_id
        return Context(
            lang=lang,
            topic=topic,
            order_id=orders[-1] if orders else remembered,
            models=models or (previous.models if previous.awaiting == "order" else []),
        )
    return Context(lang=lang, topic=topic, models=models)


TOPIC_LABELS = {
    "error": "E04 故障排查",
    "connection": "连接方式咨询",
    "width": "标签宽度咨询",
    "order": "订单物流查询",
    "exchange": "换货申请",
    "exchange_review": "换货审核咨询",
    "unsupported": "资料范围外咨询",
    "unknown": "其他咨询",
}


def title_for(ctx: Context, message: str) -> str:
    if ctx.topic == "unsupported" and re.search(r"保修|质保|保証", message):
        return " ".join([*ctx.models, "保修期限咨询"])
    if ctx.topic in ("unknown", "unsupported"):
        return " ".join(message.strip().split())[:28]
    prefix = ctx.order_id if ctx.topic in ("order", "exchange") else " / ".join(ctx.models)
    return " ".join(filter(None, (prefix, TOPIC_LABELS[ctx.topic])))
