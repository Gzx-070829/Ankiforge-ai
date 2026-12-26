"""View-only routing for the write list. No Qt, collection or user settings."""
from copy import deepcopy
import unittest

from ankiforge_ai.ui.batch_logic import omission, write_alerts


class WriteAlerts(unittest.TestCase):
    def test_group_by_selected_note_without_mutating_or_double_counting(self):
        rows = [
            dict(selected=True, warnings=["核对条件", "核对单位"]),
            dict(selected=True, duplicate=True, warnings=["重复项不计入"]),
            dict(selected=False, review=dict(state="stale", reasons=["已改题"])),
            dict(selected=True, conflict="原卡已变", warnings=["不要重复计数"]),
            dict(selected=False, conflict="未授权"),
        ]
        original = deepcopy(rows)
        self.assertEqual(write_alerts(rows), dict(selected={0: "核对条件 · 核对单位"},
                                                excluded={2: "已改题", 4: "未授权"},
                                                blocked={3: "原卡已变"}))
        self.assertEqual(rows, original)

    def test_current_review_precedes_light_check(self):
        old = dict(decision="revise", reason="旧提醒")
        new = dict(decision="keep", uncovered="原图")
        rows = [dict(selected=True, review=dict(state="recorded", record=new), check=old),
                dict(selected=True, check=old)]
        self.assertEqual(write_alerts(rows)["selected"], {0: "未核实：原图", 1: "旧提醒"})

    def test_ordinal_change_is_blocking_only_while_kept(self):
        row = dict(selected=True, edit_target=dict(ords=[0]), faces=[dict(ord=1, direction="cloze")])
        self.assertIn("结构变更", write_alerts([row])["blocked"][0])
        row["selected"] = False
        self.assertFalse(write_alerts([row])["blocked"])

    def test_matched_exclusions_are_not_presented_as_manual(self):
        for decision, text in [("pending", "待确认"), ("covered", "已覆盖"), ("other", "已排除")]:
            row = dict(selected=False, match=dict(decision=decision))
            self.assertEqual(omission(row), text)
            self.assertEqual(omission(dict(row, selected=True)), "")
