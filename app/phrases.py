"""Review translations clause by clause. Unknown text requires manual review."""

import re

from .contracts import Article

ZH_JA = {
    "K31 使用蓝牙连接手机": "K31 はスマートフォンに Bluetooth で接続します",
    "开启蓝牙后": "Bluetooth をオンにしてから",
    "在设备列表中点「附近的打印机」": "機器一覧で「近くのプリンター」をタップし",
    "选中 K31 并确认": "K31 を選んで確定してください",
    "K31 报 E04 时纸仓中没有标签卷": "K31 の E04 はラベルロールが入っていないことを示します",
    "放入新卷并合上盖子": "新しいロールをセットしてカバーを閉じ",
    "点「继续打印」": "「印刷を続ける」をタップしてください",
    "若仍有提示请联系支持人员": "解消しない場合はサポートにお問い合わせください",
}
JA_ZH = {
    "K46 の接続には 2.4 GHz の Wi-Fi を使います": "K46 通过 2.4 GHz Wi-Fi 连接",
    "Bluetooth は利用できません": "不支持蓝牙",
    "スマホを同じネットワークにつなぎ": "请让手机加入同一网络",
    "機器一覧で K46 を登録します": "在设备列表中登记 K46",
    "K46 の E04 はラベル幅の設定エラーです": "K46 的 E04 表示标签宽度设置有误",
    "ロールの外箱に記載された幅を確認し": "请查看标签卷外包装上的宽度",
    "印刷画面で同じ幅を指定して再試行してください": "在打印页选择该宽度后重试",
}


def translate(doc: Article) -> str | None:
    mapping, comma = (ZH_JA, "、") if doc.language == "zh" else (JA_ZH, "，")
    result = []
    for part in re.split(r"([，、。])", doc.text):
        if not part:
            continue
        if part in {"，", "、", "。"}:
            result.append("。" if part == "。" else comma)
        elif part in mapping:
            result.append(mapping[part])
        else:
            return None
    return "".join(result)
