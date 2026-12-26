"""Original development cases from docs/agent-workflow.md, never holdout prompts."""

import unittest

from ankiforge_ai.agent.quality import assess, check, guidance


def draft(front, back, quote, **options):
    return dict(front=front, back=back, quote=quote, locator="原创材料第 1 段", **options)


class AgentQualityTests(unittest.TestCase):
    def test_definition_depends_on_the_goal(self):
        quote = "缓存保存可再取得的副本，备份为恢复而保留。缓存丢失可重取。缓存可重取。"
        card = draft("什么是缓存？", "保存可再取得的副本。", quote)
        self.assertEqual([], check(card, "concept", "记住定义"))
        self.assertTrue(check(card, "concept", "区分目的，排除重复"))
        better = draft("缓存和备份保留数据的目的有什么区别？",
                       "缓存保存可重取的副本，备份用于恢复。", quote)
        self.assertEqual([], check(better, "concept", "区分目的，排除重复"))

    def test_formula_conditions_and_units_are_independent(self):
        quote = "匀速直线运动中，距离 s=vt，v 单位 m/s，t 单位 s。"
        goal = "判断何时能直接套用并写出单位"
        card = draft("怎样求运动距离？", "s=vt", quote)
        initial = check(card, "formula", goal)
        self.assertEqual(2, len(initial))
        with_condition = dict(card, back="匀速直线运动时，s=vt。")
        with_units = dict(card, extra="v 用 m/s，t 用 s。")
        self.assertEqual(set(initial), set(check(with_condition, "formula", goal))
                         | set(check(with_units, "formula", goal)))
        better = dict(with_condition, extra=with_units["extra"],
                      front="用速度和时间求距离时，能直接相乘的前提及两者单位是什么？")
        self.assertEqual([], check(better, "formula", goal))
        self.assertTrue(check(dict(better, back="s=vt"), "formula", goal))
        supplied = dict(with_units, front="匀速直线运动中如何计算距离？")
        self.assertEqual([], check(supplied, "formula", goal))
        self.assertEqual([], check(card, "concept", goal))

    def test_language_context_and_alternatives(self):
        quote = "同事发来初稿。Could you take a look? 和 Could you review this? 都能请人审阅。"
        goal = "给一种礼貌表达，允许等价解"
        card = draft("请人审阅怎么说？", "唯一答案是 Could you take a look?", quote)
        self.assertEqual(2, len(check(card, "language", goal)))
        recall = dict(card, back="Could you take a look?")
        self.assertEqual([], check(recall, "language", "只背原句"))
        better = draft("给同事发初稿时，怎样用英语礼貌地请对方审阅？给一种说法即可。",
                       "Could you take a look?", quote, extra="也可说 Could you review this?")
        self.assertEqual([], check(better, "language", goal))

    def test_hints_leave_user_content_intact_and_out_of_messages(self):
        card = draft("它有何用途？", "总是保护标识 private-4973。", "有时可保护标识。")
        before = card.copy()
        hints = check(card, "concept", "记住用途")
        self.assertEqual(2, len(hints))
        self.assertNotIn("private-4973", str(hints))
        self.assertEqual(before, card)

    def test_short_answers_and_technical_literals_are_allowed(self):
        self.assertEqual([], check(draft("二加二等于几？", "4", "二加二等于 4。"), "concept", "计算"))
        self.assertEqual([], check(draft("如何输出 Jinja 变量 color？", "{{color}}",
                                        "用 {{color}} 输出变量。"), "concept", "语法"))
        self.assertTrue(check(draft("缓存保存副本，对吗？", "缓存保存副本", "缓存保存副本"),
                              "concept", "定义"))


class EvidenceTests(unittest.TestCase):
    def test_identifiable_changes_with_positive_controls(self):
        variants = (
            ("值班员负责登记，出纳负责报销。", "出纳负责登记。", "主体", "值班员负责登记。"),
            ("红队交给蓝队。", "蓝队交给红队。", "对象", "红队交给蓝队。"),
            ("访客不能入内。", "访客能入内。", "否定", "访客不得进入。"),
            ("降温导致凝结。", "凝结导致降温。", "因果", "凝结由降温引起。"),
            ("车程为45分钟。", "车程为54分钟。", "数值", "车程为45分钟。"),
            ("电流为2.5 mA。", "电流为2.5 A。", "单位", "电流为2.5 mA。"),
            ("仅在满员时开班。", "开班。", "前提", "仅在满员时开班。"),
        )
        for source, changed, token, valid in variants:
            with self.subTest(changed=changed):
                item = draft("按规定会怎样？", changed, source)
                self.assertIn(token, str(check(item, "concept", "应用")))
                self.assertEqual([], check(dict(item, back=valid), "concept", "应用"))

    def test_short_clause_units_and_aliases(self):
        for source, valid, invalid in (
            ("厚度为0.002千米。", "厚度为2000 mm。", "厚度为200 mm。"),
            ("时长为1.5 min。", "时长等于90000毫秒。", "时长为90分钟。"),
            ("压力为7 MPa。", "压力为7000 kPa。", "压力为7 mPa。"),
            ("电流为0.03 A。", "电流为30 mA。", "电流为30 mV。"),
            ("体积为75毫升。", "体积为0.075 L。", "体积为0.75 L。"),
            ("余量为-3.5克。", "余量为-3500mg。", "余量为3500mg。"),
            ("小宋也称小白。小宋负责收件。", "小白负责收件。", "小林负责收件。"),
            ("红队负责报时。蓝队负责报时。蓝队又称蓝组。", "蓝组负责报时。", "绿组负责报时。"),
        ):
            with self.subTest(invalid=invalid):
                good = draft("该怎么记录？", valid, source)
                self.assertFalse(check(good, "concept", "记录"))
                self.assertTrue(check(dict(good, back=invalid), "concept", "记录"))

    def test_changed_count_and_boundary_in_the_same_condition(self):
        for source, valid, invalid in (
            ("至少四人报名才开课。", "不少于4人报名才开课。", "超过4人报名才开课。"),
            ("仅在累计十二次时结算。", "仅在累计12次时结算。", "仅在累计两次时结算。"),
            ("不超过15人可入场。", "至多15人可入场。", "少于15人可入场。"),
            ("仅在装入三件时启动。", "仅在装入3件时启动。", "仅在装入四件时启动。"),
        ):
            with self.subTest(invalid=invalid):
                good = draft("限制是什么？", valid, source)
                self.assertFalse(check(good, "concept", "限制"))
                self.assertIn("适用条件", str(check(dict(good, back=invalid), "concept", "限制")))
        # No reasoning across different conclusions or unrelated subjects.
        item = draft("有什么规定？", "至多三组可预约讨论室。", "至多五组可预约排练室。")
        self.assertFalse(check(item, "concept", "规定"))

    def test_multiple_excerpts_and_inference(self):
        first = dict(quote="白班负责清点。", locator="表一", kind="quote")
        second = dict(quote="夜班负责清点。", locator="表二", kind="summary")
        item = dict(front="表二如何安排？", back="夜班负责清点。", evidence=[first, second])
        self.assertEqual([], check(item, "concept", "职责"))
        item["back"] = "夜班不负责清点。"
        self.assertIn("依据 2", str(check(item, "concept", "职责")))
        derived = dict(front="两次加工合计耗时？", back="耗时为6秒。", extra="3×2=6。",
                       evidence=[dict(first, quote="耗时为3秒。"),
                                 dict(second, kind="derived", quote="两次加工耗时相同。")])
        result = assess(derived, "formula", "推导")
        self.assertFalse(result["facts"]["hints"])
        self.assertNotIn("读数", str(result["facts"]["checks"]))

    def test_image_checks_cover_text_only(self):
        item = draft("看图说明趋势。", "终点为8米。", "数据见附图。", png=object(), caption="终点为7米。")
        report = assess(item, "visual", "读图")
        self.assertEqual("review", report["facts"]["status"])
        self.assertIn("未检查图像内容", str(report))
        self.assertIn("图注文字与答案的关系", str(report))
        del item["png"]
        self.assertIn("未见随卡图片", str(check(item, "visual", "读图")))
        axes = draft("横轴表示什么？", "时间。", "横轴为时间。")
        self.assertTrue(check(axes, "visual", "比较变化"))
        self.assertFalse(check(axes, "visual", "记住坐标轴名称"))

    def test_distinct_status_and_legacy_flat_output(self):
        item = dict(front="它做什么？", back="记录。", evidence=[])
        report = assess(item, "concept", "记住用途")
        self.assertEqual(["missing", "review", "unchecked", "missing"],
                         [part["status"] for part in report.values()])
        item.update(front="记录员做什么？", evidence=[dict(kind="uncertain", locator="一", quote="记录。")])
        report = assess(item, "concept", "记住用途")
        self.assertEqual("review", report["source"]["status"])
        self.assertEqual("no_signal", report["clarity"]["status"])
        self.assertEqual(check(item, "concept", "记住用途"), report["source"]["hints"])

    def test_cue_strength_depends_on_retrieval_goal(self):
        item = draft("开会需要蓝卡还是绿卡？", "蓝卡。", "参加会议需蓝卡。")
        self.assertFalse(check(item, "concept", "识别"))
        self.assertTrue(check(item, "concept", "开放回忆"))


class GuidanceTests(unittest.TestCase):
    def test_mixed_goals_and_negative_instructions(self):
        prefs = dict(direction="recognition")
        self.assertIn("自己说完整句", guidance("language", "用法语礼貌邀请朋友", prefs))
        self.assertIn("不加反向产出", guidance("language", "识别双方关系", prefs))
        self.assertNotIn("不加反向产出", guidance("language", "不练识别", prefs))
        self.assertIn("逐项核对", guidance("formula", "回忆定义并求出新值", prefs))

    def test_preferences_are_data_and_explicit_goal_changes_direction(self):
        prefs = dict(known="private-1", focus="private-2", level="beginner", language="private-3",
                     visual="private-4", direction="expression", budget=2, detail="short")
        text = guidance("concept", "private-5 开放回忆", prefs)
        self.assertNotIn("private-", text)
        self.assertIn("最多 2 张", text)
        self.assertIn("开放提问", text)
        self.assertNotIn("交际情境", text)
        self.assertIn("日常词", text)
        self.assertIn("自己选证据", guidance("concept", "开放回忆", dict(prefs, level="advanced")))
        self.assertIn("自己说完整句", guidance("language", "邮件", prefs))
        self.assertNotIn("最多", guidance("visual", "看图", dict(budget=True)))
