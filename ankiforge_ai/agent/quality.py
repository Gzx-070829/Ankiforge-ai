"""Advisory questions for the reviewer. No approval or factual verdict."""

from __future__ import annotations

import re
import unicodedata

from .fact_signals import signals

IMAGE_ADVISORY = "未检查图像内容，请对照原图、图注和答案核实标记、方向或读数。"


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


_CONDITION = re.compile(
    r"若|当|只有|仅在|前提|条件|适用于|情况下|保持|恒定|不变|匀速|固定|时[,，]|"
    r"\b(?:if|when|assuming|given|constant|provided)\b"
)
_GIVEN = re.compile(r"只有|仅在|保持|恒定|不变|匀速|固定|\b(?:assuming|given|constant)\b")
_ABSOLUTE = re.compile(r"总是|必然|任何情况下|绝不|\b(?:always|never)\b")
# A bare variable such as s or m is weak evidence of a stated unit.
_UNIT = re.compile(
    r"(?<![a-z])(?:[kcmμ]m|[kc]?m/s|kg|[mμ]s|hz|pa|ω)(?![a-z])"
    r"|(?<![a-z])(?:mv|ml|mg|mol|mpa|l/min|v/mm|km/h|%)(?![a-z])|米|千克|秒|赫兹|帕斯卡|牛顿|焦耳|瓦|伏|安培|欧姆"
    r"|(?:单位|用|为|以|\d|\bin\b)\s*(?:是|为|取|[:=])?\s*[msnjwva](?![a-z])"
)

_METHODS = {
    "concept": "问会改变选择的场景。分清角色、必要条件与因果方向，跨句推断保留各前提。",
    "formula": "按目标区分默写、判断适用性和计算。只给解题必需的已知量；若要回忆范围就隐藏判据。验算单位与边界。",
    "language": "理解保留原句问此处意图，表达给角色、对象和限制并隐藏措辞。除指定默写外接受符合语境的等价答案。",
    "visual": "只有实际见图才能读图。核对方向、刻度、单位和图注，指出冲突。问关系要从图上举证。缺图时说明缺口。",
}
_DIRECTIONS = {
    "recognition": "给出待识别对象，要求根据一个可观察线索辨认。",
    "recall": "开放提问，不给备选或要回忆的措辞。",
    "application": "按一种常见误解试答。若也能得满分，换一个有依据的条件让结果分开，或直接问关键一步。接受等价推导。",
    "expression": "只给交际情境，让学习者自己说完整句。",
}
_ACTIONS = (
    (r"主动表达|中到英|自己说|说完整句|(?:用|以).{1,5}语.{0,6}(?:说|写|请求|催|邀请|道歉|表达|询问)", "expression"),
    (r"回忆|默写|无提示", "recall"),
    (r"只练理解|英到中|识别|辨认|听懂", "recognition"),
    (r"判断|应用|推断|推导|计算|解释|求出|求\s*[a-zA-Z]", "application"),
)


def guidance(method: str, goal: str, preferences: dict | None = None) -> str:
    """Static instructions only. Supply source and learner text separately as data."""
    prefs = preferences or {}
    parts = [
        "本次要求优先。保留值得练的动作，答案写全判分所需的条件和单位，推导放补充。"
        "核对原文，再看整批。能抄别题或总猜同一句就答对时，换情境或合并，别硬凑正反比例。",
        _METHODS.get(method, "按目标选方法，区分辨认、开放回忆、选用与表达。"),
    ]
    actions = re.sub(r"(?:不想|不要|无需|不用|不练|不考)[^，,。；;、]{0,15}", "", goal)
    directions = [key for pattern, key in _ACTIONS if re.search(pattern, actions)]
    if len(directions) > 1:
        parts.append("逐项核对本次要求的动作，避免把多种练习一律改成同一方向。")
    else:
        # A negative instruction can rule out a default even without stating a replacement.
        fallback = prefs.get("direction") if actions == goal else None
        direction = directions[0] if directions else fallback
        if method == "language" and direction == "recognition":
            parts.append("保留原句，只问语境义或角色关系，不加反向产出。")
        else:
            parts.append(_DIRECTIONS.get(direction, ""))
    parts.append({
        "beginner": "初学者用日常词，给一个不泄题的观察入口，在答案补关键一步。",
        "familiar": "略去已会定义，围绕容易混淆的条件练习。",
        "advanced": "省去基础提示，让学习者自己选证据，优先检验边界和反例。",
    }.get(prefs.get("level"), ""))
    parts.append({
        "short": "答案直给结论与必要限定。",
        "standard": "结论在前，必要时加一句理由。",
        "detailed": "答案先给结论，解释保留关键推导，略去无关背景。",
    }.get(prefs.get("detail"), ""))
    budget = prefs.get("budget")
    if type(budget) is int and 1 <= budget <= 30:
        parts.append(f"默认最多 {budget} 张，不凑数。")
    for key, instruction in (
        ("known", "已掌握内容只作前提。"),
        ("focus", "将指定难点设为需要主动回答的部分。"),
        ("visual", "按图文偏好选图，不把图注当成已核实的读数。"),
        ("language", "按语言偏好组织题面，保留原文必要术语。"),
    ):
        if prefs.get(key):
            parts.append(instruction)
    return "".join(parts)


def _section(checks, hints, *, missing=False):
    status = "missing" if missing else "review" if hints else "no_signal" if checks else "unchecked"
    return {"status": status, "checks": checks, "hints": list(dict.fromkeys(hints))}


def assess(card: dict, method: str, goal: str) -> dict:
    """Advisory checks only. Don't copy user data or read image bytes."""
    front, back = (_normalize(card[k]) for k in ("front", "back"))
    goal = _normalize(goal)
    answer = back + "。" + _normalize(card.get("extra", ""))
    shown = front + " " + answer
    evidence = card.get("evidence", [card])
    raw_quotes = [entry.get("quote", "") for entry in evidence]
    raw_answer = card["back"] + "。" + card.get("extra", "")
    quotes = [_normalize(text) for text in raw_quotes]
    quote = "。".join(quotes)
    kinds = {entry.get("kind", "quote") for entry in evidence}

    missing = not evidence or not all(
        entry.get("locator", "").strip() and (
            bool(card.get("png") and entry.get("version")) if entry.get("kind") == "image"
            else bool(entry.get("quote", "").strip())) for entry in evidence)
    source = []
    if missing:
        source.append("缺少依据文本或定位，请补上对应段落或图中位置。")
    if "uncertain" in kinds:
        source.append("依据含待核实项，请先核对来源或保留不确定性。")
    clarity = []
    if re.search(r"^(?:它|这个|这两者|上述|前者|后者|如上|该方法|文中所说的它)", front):
        clarity.append("单独复习时能看出指代对象吗？请在题面写出名称或场景。")
    if len(back) >= 4 and back in front:
        clarity.append("题面出现完整答案，请检查是否泄题，必要时改用场景提问。")

    checks, facts = [], []
    if any(quotes):
        checks.append("绝对化措辞")
        if _ABSOLUTE.search(answer) and not _ABSOLUTE.search(quote):
            facts.append("答案用了绝对说法，请对照摘录核实范围，保留必要限定。")
        if "derived" not in kinds:
            checks.append("短句否定、角色方向、数量条件与带单位读数")
            for index, reason in signals(raw_quotes, raw_answer):
                facts.append(f"依据 {index} 与答案需对照。{reason}")
        if method == "formula" or re.search(r"仅在|只有|前提是", quote):
            checks.append("条件提示词")
            if _CONDITION.search(quote) and not (_CONDITION.search(answer) or _GIVEN.search(front)):
                facts.append("摘录含适用条件，请核对题面或答案是否保留了使用前提。")
    if card.get("png"):
        facts.append(IMAGE_ADVISORY)
        if card.get("caption"):
            checks.append("图注文字与答案的短句差异")
            if any(signals([card["caption"]], raw_answer)):
                facts.append("图注文字与答案的关系、否定或读数可能不同，请以可靠依据核对。")

    actions, hints = [], []
    if re.search(r"开放回忆|自由回忆|无提示", goal):
        actions.append("开放提取与备选提示")
        if re.search(r"还是|二选一|下列哪|选项", front):
            hints.append("目标要求开放回忆，题面可能给了选项，请核对提示强度。")
    if method == "concept" and re.search(r"区分|区别|辨析|对比|差异|\bcontrast\b", goal):
        actions.append("辨析与定义题")
        if re.search(r"^(?:什么是|何谓|请定义|what is )|是什么\??$", front):
            hints.append("目标是辨析，题面只问定义。请核对能否据此区分两个对象或作出选择。")
    elif method == "formula":
        if re.search(r"单位|\bunits?\b", goal + " " + front):
            actions.append("单位标记")
            if not _UNIT.search(answer):
                hints.append("目标或题目要求单位，请逐个标明量与单位，检查符号是否混用。")
    elif method == "language" and not re.search(
        r"只背原句|逐字背诵|原句默写|默写原句|\bverbatim\b", goal
    ):
        actions.append("孤立翻译与多解限制")
        if re.search(r"^.{1,24}(?:怎么说|怎么翻译|是什么意思|的英文是)\??$", front) and not re.search(
            r"[,。:;]|对谁|场合|语境|场景|时", front
        ):
            hints.append("题面缺少明显语境，请说明说话对象或场合，核对语气和词义。")
        if re.search(r"唯一|只能|必须用|标准答案|\bonly\b", shown) and re.search(
            r"都能|均可|也可以|或者|也可|都可|均能|\bor\b", quote
        ):
            hints.append("摘录可能允许多种表达，请说明给出一种即可，并列出可接受的替代说法。")
    elif method == "visual":
        actions.append("图像是否随卡提供及是否只问轴名")
        if not card.get("png") and re.search(r"图中|看图|读图|如图|图上", front):
            hints.append("题面依赖原图，未见随卡图片，请检查复习时能否看到图。")
        if re.search(r"关系|变化|反推|比较|增量", goal) and re.search(
            r"(?:横轴|纵轴|坐标轴).{0,12}(?:是什么|表示什么|代表什么|标什么)\??$", front
        ):
            hints.append("只问坐标轴含义可能漏练图中关系，请核对本批是否另有读图判断。")
    return {
        "source": _section(["依据文本、定位与待核实标记"] + (["随卡图片版本"] if "image" in kinds else []),
                           source, missing=missing),
        "clarity": _section(["题首指代与整段答案泄露"], clarity),
        "goal": _section(actions, hints),
        "facts": _section(checks, facts, missing=not any(quotes) and "image" not in kinds),
    }


def check(card: dict, method: str, goal: str) -> list[str]:
    """v0.17 flat advisory interface."""
    return [hint for section in assess(card, method, goal).values() for hint in section["hints"]]
