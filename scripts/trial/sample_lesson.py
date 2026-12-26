"""Original fixed exercises for the disposable 12·26 Windows profile and offline tour.

Only the launcher imports this file. No tool endpoint or grading. Synthetic
illustrations are stored under examples/figures in the source tree.
"""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

MAIN, IMAGE, ENGLISH, PROB = "signal_lesson", "eeg_lesson", "english_lesson", "probability_lesson"
COURSES = ("科研英语", "脑电信号分析", "信号与系统")
REPORT = ("The estimated slopes on a common scale were 0.52 in cohort A (p=.03) "
          "and 0.46 in cohort B (p=.12).")
PAPER = "No interaction test was reported in the main text."
SOURCES = {
    MAIN: ("离散卷积", "离散线性时不变系统在 n 时刻的输出为各个输入样本乘以相应平移后脉冲响应的和。"
           "只有输入下标与响应下标之和为 n 的乘积计入。"),
    IMAGE: ("事件相关电位", "两组平均电位随时间变化。横轴为事件后的时间，纵轴为平均电位。"),
    ENGLISH: ("组会回应与文献阅读", REPORT + "\n" + PAPER),
    PROB: ("随机变量的关系", "合成练习。对称离散分布、独立随机符号及协方差。另有一对中心化读数。"),
}
ART = {
    "erp.png": "a38d77569d2b0b01c3a6f094186841758a86ea9e0b04cb308052c028c70b887b",
    "pulse.png": "9e342e0baa2eca1e7a0aeb37c3f8f8f36bade3ce8616b0efb36911f6740ff6f7",
}
TASKS = {
    MAIN: ("formula", ("S1", "D1")),
    IMAGE: ("visual", ("R1", "P1")),
    ENGLISH: ("language", ("E1", "E3")),
    PROB: ("concept", ("F2", "F1")),
}
# Only on the back are we allowed to state what changed.
OPTIONS = {"S1": ("S2", "S3"), "D1": ("D2", "D3"), "R1": ("R2", "R3"),
           "P1": ("P4", "P3"), "E1": ("E4", "E5"), "E3": ("E6", "E2"),
           "F2": ("F3", "F4"), "F1": ("F6", "F5")}
PLOTS = {"R": "erp.png", "P": "pulse.png"}


def card(front, back, why=""):
    return dict(front=front, back=back, explanation=why)


def pair_prompt(first="x"):
    return f"列出乘积不为零的下标对（{first} 在前），写出各项乘积和总和。"


def convolution(middle):
    return (r"求线性卷积 \((x \ast h)[1]\)。"
            "\n" r"\(x[-2]=1\)，\(x[0]=2\)，\(x[3]=4\)"
            "\n" r"\(h[1]=1\)，\(h[%d]=4\)，\(h[3]=3\)" % middle
            + "\n其余样本为零。\n" + pair_prompt())


def sparse(n, y, *, transfer=False):
    x = r"\(x[-3]=-2\)，\(x[-1]=3\)，\(x[0]=5\)，\(x[2]=4\)"
    h = r"\(h[-1]=2\)，\(h[0]=-3\)，\(h[%d]=1\)，\(h[4]=5\)" % y
    prompt = (r"记录器在 \(n=%d\) 时读到的输出是多少？" if transfer else
              r"离散卷积的 \(y[%d]\) 是多少？") % n
    if transfer:
        prompt += "\n离散线性时不变系统的输入为 x，单位脉冲响应为 h。"
    return prompt + "\n" + x + "\n" + h + "\n其余样本为零。\n" + pair_prompt()


def eeg(ms, op="A − B"):
    return f"{ms} ms 处，{op} 是多少？\n指出两个标记，写出各自的读数、带符号的差和单位。"


def signs(support):
    return ("X 在 " + support + " 上等可能取值。R 独立于 X，等可能取 +1 或 −1。令 Y = RX。"
            "\n是否同分布？比较联合概率和边缘概率的乘积，判断 X、Y 是否独立。"
            "\n求协方差。计算 " r"\(\mathrm{Var}(2X-Y)\)" " 时，先写展开式，再代数值。")


CARDS = {
    "S1": card(convolution(-2),
               "21\n" r"\((-2, 3)\to 3\) \((0, 1)\to 2\) \((3, -2)\to 16\)\[3+2+16=21\]" "\n"
               r"\(1\times3=3\)，\(2\times1=2\)，\(4\times4=16\)。"
               "\n自查　按列算 1×1 + 2×4 + 4×3 也得 21，但三对下标的和都不是 1。"),
    "S2": card(convolution(-1),
               "5\n" r"\((-2, 3)\to 3\) \((0, 1)\to 2\)\[3+2=5\]" "\n"
               r"自查　\(1\times3=3\)，\(2\times1=2\)。",
               "4 从 h[−2] 移到 h[−1]。x[3] 需要的 h[−2] 现在为零。照书写顺序算仍会得到 21。"),
    "S3": card(r"计算滤波输出 \((g \ast z)[0]\)。"
               "\n" r"\(g[-1]=2\)，\(g[4]=-3\)，\(g[0]=1\)"
               "\n" r"\(z[1]=-5\)，\(z[-4]=2\)，\(z[2]=-2\)"
               "\n其余为零。\n" + pair_prompt("g"),
               "−16\n" r"\((-1, 1)\to -10\) \((4, -4)\to -6\)\[-10-6=-16\]" "\n"
               r"自查　\(2\times(-5)=-10\)，\((-3)\times2=-6\)。",
               "滤波输出改在 0 时刻读取。g[0] 需要的 z[0] 为零。"),
    "D1": card(sparse(1, 2),
               "1\n" r"\((-3, 4)\to -10\) \((-1, 2)\to 3\) \((2, -1)\to 8\)\[-10+3+8=1\]" "\n"
               r"自查　\((-2)\times5=-10\)，\(3\times1=3\)，\(4\times2=8\)。"),
    "D2": card(sparse(1, 3),
               "−2\n" r"\((-3, 4)\to -10\) \((2, -1)\to 8\)\[-10+8=-2\]" "\n"
               r"自查　\((-2)\times5=-10\)，\(4\times2=8\)。",
               "响应的 1 现在出现在 h[3]，它需要和 x[−2] 配对，而该项为零。"),
    "D3": card(sparse(2, 3, transfer=True),
               "−9\n" r"\((-1, 3)\to 3\) \((2, 0)\to -12\)\[3-12=-9\]" "\n"
               r"自查　\(3\times1=3\)，\(4\times(-3)=-12\)。",
               "把每个输入视作一次脉冲，读出平移后落在 n = 2 的响应，只有两项有贡献。"),
    "R1": card(eeg(160), "+4 μV\n实心圆 A 为 5 μV，空心方块 B 为 1 μV。\n5 − 1 = 4。读标记中心，误差线表示均值 ± 1 个标准误。"),
    "R2": card(eeg(320), "−6 μV\n实心圆 A 为 −2 μV，空心方块 B 为 4 μV。\n−2 − 4 = −6。",
               "时刻变了，相减顺序没变。A 在零线下方，按高减低会把符号算反。"),
    "R3": card("仪器显示的是 B − A。\n刺激后 240 ms 处应显示多少？请写出两个标记、读数、算式和单位。",
               "−4 μV\n空心方块 B 为 −1 μV，实心圆 A 为 3 μV。−1 − 3 = −4。",
               "仪器换了相减顺序。240 ms 处 B 在零线下方。"),
    "P1": card("240 ms 处，C1′ − C1 是多少？\n写出图例标记、两项读数、带符号的差和单位。",
               "−3 μV\n空心菱形 C1′ 为 −1 μV，实心圆 C1 为 2 μV。−1 − 2 = −3。"),
    "P4": card("240 ms 处，C1 − C1′ 是多少？\n写出图例标记、两项读数、带符号的差和单位。",
               "+3 μV\n实心圆 C1 为 2 μV，空心菱形 C1′ 为 −1 μV。2 − (−1) = 3。",
               "这次只调换相减顺序。同一对读数，差值的符号相反。"),
    "P3": card("表里缺了 480 ms 的一列。能直接填入 420 ms 的数据吗？\n分别列出 C1、C1′ 及 C1 − C1′，写出单位。",
               "不能。两列的差都是 +4 μV。\n420 ms 时，实心圆、空心菱形分别为 5、1 μV。"
               "\n480 ms 时，分别为 3、−1 μV。", "差值相同，原始读数各自下降了 2 μV。"),
    "F2": card(signs("−1、0、1"),
               "同分布，不独立。\n"
               r"\(P(X=0,Y=0)=1/3\)，而 \(P(X=0)P(Y=0)=1/9\)。"
               "\nX 为零时，Y 必为零。随机变号保持对称分布，两者均值都是 0，方差都是 2/3。"
               "\n" r"\(\mathrm{Cov}(X,Y)=E[R]E[X^2]=0\)。"
               "\n" r"\(\mathrm{Var}(2X-Y)\) \(=4\mathrm{Var}(X)+\mathrm{Var}(Y)\) \(-4\mathrm{Cov}(X,Y)\)"
               "\n" r"\(=(4+1)\times 2/3-4\times0=10/3\)。"
               "\n自查　误判为独立也能算出这个数。交叉项为零只用到了不相关。"),
    "F3": card(signs("−1、1"),
               "同分布，独立，不相关。方差为 5。\n"
               "给定任一 X，Y 仍等可能为 ±1。四个组合的联合概率都是 1/4，都等于 1/2 × 1/2。"
               "\n两者方差都为 1，独立使协方差为 0。"
               "\n" r"\(\mathrm{Var}(2X-Y)\) \(=4\mathrm{Var}(X)+\mathrm{Var}(Y)\) \(-4\mathrm{Cov}(X,Y)\)"
               "\n" r"\(=4+1-4\times0=5\)。",
               "去掉 0 后，观察 Y 不能再从绝对值推断 X 的取值。"),
    "F4": card("U 等可能为 ±1，V = −U。有人认为两者同分布，所以独立。\n"
               "能否用一对事件推翻这个判断？写出联合概率及边缘概率的乘积。无需计算方差。",
               "可以。U 和 V 不独立。\n"
               "例如 U = 1 与 V = 1 不可能同时发生，联合概率为 0。边缘概率的乘积为 1/2 × 1/2 = 1/4。"
               "\n自查　也可选 U = 1 与 V = −1，得到 1/2 与 1/4。",
               "换成一对互为相反数的变量。本题只检验事件反证。"),
    "F1": card("两只传感器的中心化读数 U、V 方差各为 4，协方差为 1。\n差值 U − V 的方差是多少？",
               "6\n4 + 4 − 2 × 1 = 6。两个读数的变化会部分抵消。"),
    "F6": card("两只传感器的中心化读数 U、V 方差各为 4，协方差为 −1。\n差值 U − V 的方差是多少？",
               "10\n4 + 4 − 2 × (−1) = 10。", "协方差改为负值，差值的方差增大。"),
    "F5": card("两只传感器的中心化读数 U、V 方差各为 4，协方差为 1。\n平均读数的方差是多少？",
               "2.5\n(4 + 4 + 2 × 1) ÷ 4 = 2.5。", "平均时权重均为 1/2，整项的方差要乘 1/4。"),
    "E1": card("主持人问 “Is the slope higher in cohort A?” 用一两句英语回应。\n" + REPORT,
               "A’s estimated slope is slightly higher. We’d need a direct comparison to tell whether the slopes differ."
               "\n自查　两组各自的 p 值无法说明组间差异。这段材料没有报告直接比较，也无法判断是否做过。"),
    "E4": card("主持人问 “Is the slope higher in cohort A?” 用一两句英语回应。\n"
               "In a new study, the difference in slopes (A minus B, on the same scale) was 0.29 "
               "with a 95% CI of 0.10 to 0.48.",
               "Yes. A’s estimated slope is 0.29 higher, and the 95% confidence interval for the difference is entirely above zero."
               "\n自查　这次直接比较了斜率。A 减 B 的置信区间为 0.10 到 0.48，整个区间都大于零。",
               "直接比较给出了斜率差的方向。若要比较绝对值，还需核对两条斜率的符号或数值。"),
    "E5": card("同事说 “They didn’t test the difference, but the effect is clearly bigger in small schools.” 请用英语回应这两点。\n"
               "The fitted slopes were 0.7 (p=.02) in small schools and 0.6 (p=.09) in large schools. "
               "No direct comparison was reported.",
               "The estimate is a bit higher in small schools, but these results don’t establish a difference. "
               "We don’t know whether they tested it."
               "\n自查　区分斜率估计和统计证据，也要区分未报告和未检验。",
               "换了研究场景。同事的断言同时超出了两处证据。"),
    "E3": card("读这句原文，用中文说明能确定什么、还不能确定什么。\n" + PAPER,
               "正文没有报告交互作用检验。\n无法确定是否做过检验、其他地方是否报告或结果如何。"),
    "E6": card("读这句原文，用中文说明能确定什么、还不能确定什么。\nNo interaction test was performed.",
               "研究者没有做交互作用检验。\n这句话不能说明交互作用是否存在。",
               "performed 说明检验本身有没有做。reported 只说明是否报告。"),
    "E2": card("同学说模型已经证明两组等效。用中文说明原文是否支持。\n"
               "The confidence interval for the difference was −0.8 to 0.9. No equivalence margin was specified.",
               "不支持。区间跨零，且没有给出等效界值。\n不能由区间包含零推出等效。",
               "阅读时先找作者的判定标准。区间包含零与落在预定等效范围内是两个条件。"),
}


def checked_plots():
    """Read immutable exercise inputs without importing Qt or starting Anki."""
    root = Path(__file__).resolve().parent
    images = root / "lesson"
    result = {}
    for name, expected in ART.items():
        base = images if images.exists() else root.parents[1] / "examples" / "figures"
        try:
            data = (base / name).read_bytes()
        except OSError as exc:
            raise ValueError("题图未找到或无法读取，请完整解压体验包。") from exc
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("原图不匹配，请重新解压体验包。")
        result[name] = data
    return result


def load_plots():
    from ankiforge_ai.agent.images import normalize_image
    return {name: normalize_image(base64.b64encode(data).decode("ascii"))
            for name, data in checked_plots().items()}


def lesson(service, key, deck_id, model, pictures):
    def request(op, **kw):
        if op != "capabilities":
            kw["session"] = service.session
        return service.request(dict(op=op, **kw))

    method, ids = TASKS[key]
    goal, source = SOURCES[key]
    kwargs = {}
    if key != PROB:
        name = COURSES[(ENGLISH, IMAGE, MAIN).index(key)]
        course = service.learning_library("save", course=None, name=name, enabled=True,
                                          options=dict(method=method, goal=goal))
        binding = dict(deck_id=deck_id, course=course["id"], enabled=True)
        service.learning_library("bind", **binding, share=True)
        info = request("capabilities", prepare=dict(deck_id=deck_id, method=method))["guidance"]
        assert info["course_applied"]
        kwargs["use"] = info["use"]
    rows = []
    for ident in ids:
        current = CARDS[ident]
        row = dict(id=ident, front=current["front"], back=current["back"])
        if ident[0] in PLOTS:
            plot = PLOTS[ident[0]]
            row.update(png=pictures[plot], evidence=[dict(kind="image", locator="合成记录 · " + plot)])
        else:
            quote = source
            if key == ENGLISH:
                quote = REPORT if ident == "E1" else PAPER
            row.update(quote=quote, locator=goal + " · 合成练习")
        rows.append(row)
    result = request("submit", id=key, source=source, method=method, deck_id=deck_id,
                     model_id=model, goal=goal, items=rows, **kwargs)
    if key != PROB:
        service.learning_library("bind", **binding, share=False)
    return result


class Rehearsal:
    """An in-process fixed exercise source. No session grant or message is created."""

    def __init__(self, pictures):
        self.pictures = pictures

    def supports(self, view):
        ident = view.get("item_id")
        return (view.get("origin") == "draft" and view.get("state") == "local"
                and ident in OPTIONS and ident in TASKS.get(view.get("task_id"), ("", ()))[1]
                and view.get("original") == {k: CARDS[ident][k] for k in ("front", "back")})

    def open(self, service, ident, index):
        from ankiforge_ai.agent import variations as v
        from ankiforge_ai.agent.collection import Problem
        from ankiforge_ai.agent.inputs import _text
        from ankiforge_ai.ui.variation import local_view
        with service._transaction() as db:
            record = v._load(db, service, ident)
            if index not in (0, 1) or not self.supports(v._detail(service, db, record)):
                raise Problem("固定练习与原题不匹配，请返回核对。")
            task, item, _ = v._source(service, db, record)
            key = record["item_id"]
            if self.pictures.get(PLOTS.get(key[0]), "") != (item.get("png") or ""):
                raise Problem("原图已改变，这组固定练习不再适用。")
            answer = CARDS[OPTIONS[key][index]]
            record.update(reply={k: _text(k, answer[k]) for k in ("front", "back")},
                          explanation=_text("goal", answer["explanation"]), state="ready",
                          version=record["version"] + 1, methods=False, media=False)
            service._view(v._practice(service, db, record, task, item, {}), db=db)
            v._save(db, record)
        return local_view(service, "get", id=ident)
