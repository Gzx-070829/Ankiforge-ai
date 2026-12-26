"""Bounded clause comparisons for reviewer hints. No dictionary of world facts."""

import re
import unicodedata
from fractions import Fraction

# Match small, complete clauses. Comparing free words across unrelated sentences
# creates spurious polarity and role changes. Evidence indices start at one.
_CLAUSE = re.compile(r"[,;。!?、\n]|(?<!\d)\.|\.(?!\d)")
_ROLE = re.compile(r"(.{1,24}?)(负责|管理|保管|承担|提供|交给|借给|赠给|属于|位于|导致|引起|造成|触发)(.{1,32})")
_NEG = re.compile(r"不|未|无|没(?:有)?|并非|\bnot\s+")
_ALIAS = re.compile(r"([\w·-]{1,16})(?:又名|别名为?|亦称|又称|也叫|也称|又叫)([\w·-]{1,16})")
# The integer factors use a fixed common unit *within* each dimension.
# Keep the case of all symbols (e.g. mPa and MPa).
_UNITS = {
    alias: (dimension, factor)
    for dimension, values in {
        "length": {"μm 微米": 1, "mm 毫米": 1000, "cm 厘米": 10_000, "m 米": 10**6, "km 千米 公里": 10**9},
        "time": {"μs 微秒": 1, "ms 毫秒": 1000, "s 秒": 10**6, "min 分钟": 60*10**6, "h 小时": 3600*10**6},
        "mass": {"mg 毫克": 1, "g 克": 1000, "kg 千克 公斤": 10**6},
        "volume": {"mL ml 毫升": 1, "L l 升": 1000},
        "pressure": {"mPa 毫帕": 1, "Pa 帕 帕斯卡": 1000, "kPa 千帕": 10**6, "MPa 兆帕": 10**9},
        "current": {"mA 毫安": 1, "A 安培": 1000},
        "voltage": {"mV 毫伏": 1, "V 伏 伏特": 1000},
        "power": {"W 瓦": 1, "kW 千瓦": 1000},
        "pixel": {"像素 px": 1},
    }.items() for names, factor in values.items() for alias in names.split()
}
_AMOUNT = re.compile(
    r"(.{1,24}?)(?:为|是|等于|=|:)?\s*(?<![0-9.+-])([+-]?[0-9]{1,18}(?:\.[0-9]{1,18})?)\s*"
    r"([a-zA-ZμΩ°]{1,10}(?:/[a-zA-Z]{1,8})?|%|百分点|百分比|" + "|".join(_UNITS) + r")"
)
_BOUNDS = {"至少": ">=", "不少于": ">=", "不低于": ">=", "至多": "<=", "不超过": "<=",
           "不多于": "<=", "不高于": "<=", "超过": ">", "大于": ">", "高于": ">",
           "多于": ">", "低于": "<", "小于": "<", "少于": "<"}
_COUNT = re.compile(
    r"(" + "|".join(_BOUNDS) + r")?\s*([0-9]{1,9}|[一二三四五六七八九两]?十[一二三四五六七八九]?|[零一二三四五六七八九两])"
    r"\s*(?=[人个次件枚份组本张名项天日周位段条台页节轮块杯颗分])"
)
_CORE = re.compile(r"仅在|若|当|只有|才|方可|必须|须|需要|时")
_DIGITS = {symbol: i for i, symbol in enumerate("零一二三四五六七八九")}
_DIGITS["两"] = 2


def _count(part):
    if len(part) > 80:
        return
    matches = list(_COUNT.finditer(part))
    if len(matches) != 1:
        return
    m, = matches
    if not m[1] and not _CORE.search(part):
        return
    if m.start() and part[m.start() - 1] in "零一二三四五六七八九十百千万两.0123456789-":
        return
    if "十" in m[2]:
        tens, ones = m[2].split("十")
        n = _DIGITS.get(tens, 1) * 10 + _DIGITS.get(ones, 0)
    else:
        n = int(m[2]) if m[2].isascii() else _DIGITS[m[2]]
    return (part[:m.start()].strip(), part[m.end():]), (_BOUNDS.get(m[1], "="), n)


def _quantity(part):
    if len(part) <= 80 and (m := _AMOUNT.fullmatch(part)):
        unit, scale = _UNITS.get(m[3], (m[3], 1))
        return m[1].strip().casefold(), (unit, Fraction(m[2]) * scale)


def _clauses(value):
    for part in _CLAUSE.split(unicodedata.normalize("NFKC", value)):
        part = " ".join(part.split())
        if part:
            yield part


def signals(quotes, answer):
    # Index evidence before matching. A matching alternative in any excerpt
    # takes precedence, without guessing transitive aliases or conversions.
    supported, positive, relations, actors = {}, {}, {}, {}
    aliases, amounts, conditions = set(), {}, {}
    for index, quote in enumerate(quotes, 1):
        for raw in _clauses(quote):
            part = raw.casefold()
            supported[part] = index
            if _NEG.search(part):
                positive[_NEG.sub("", part, count=1)] = index
            if alias := _ALIAS.fullmatch(part):
                aliases.update(((alias[1], alias[2]), (alias[2], alias[1])))
            if rel := _ROLE.fullmatch(part):
                relations[rel.groups()] = index
                actors.setdefault((rel[2], rel[3]), {})[rel[1]] = index
            if value := _quantity(raw):
                amounts.setdefault(value[0], {})[value[1]] = index
            if bound := _count(part):
                conditions.setdefault(bound[0], {})[bound[1]] = index

    for raw in _clauses(answer):
        claim = raw.casefold()
        if value := _quantity(raw):
            candidates = amounts.get(value[0])
            if candidates and value[1] not in candidates:
                yield next(iter(candidates.values())), "同一量的数值或单位与摘录不同，请核对对应关系和换算。"
                continue
        if claim in supported:
            continue
        if bound := _count(claim):
            candidates = conditions.get(bound[0])
            if candidates:
                if bound[1] not in candidates:
                    yield next(iter(candidates.values())), "适用条件中的数量或上下限有变化，请核对边界。"
                continue
        index = positive.get(claim) or supported.get(_NEG.sub("", claim, count=1))
        if index:
            yield index, "同一短句的否定词有变化，请核对肯定与否定。"
            continue
        if rel := _ROLE.fullmatch(claim):
            index = relations.get((rel[3], rel[2], rel[1]))
            if index:
                yield index, "同一关系的两端交换了，请核对主体、对象或因果方向。"
                continue
            known = actors.get((rel[2], rel[3]), {})
            if known and not any(actor in rel[1] or rel[1] in actor or (actor, rel[1]) in aliases
                                 for actor in known):
                yield next(iter(known.values())), "同一动作和对象对应了不同主体，请核对分工。"
