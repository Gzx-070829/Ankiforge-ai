"""Language choice must never change the author's output settings or content."""
import ast
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tests.pipeline.test_desktop_mac import dialog_methods
from ankiforge_ai.ui import ui_locale
from ankiforge_ai.ui.workbench_preferences_adapter import WorkbenchPreferencesAdapter
from ankiforge_ai.workbench.preferences import WorkbenchPreferences


class LocaleTests(unittest.TestCase):
    def setUp(self):
        language = patch.object(ui_locale, "_language", None)
        language.start()
        self.addCleanup(language.stop)

    def test_review_titles_translate_without_touching_notes_or_status_codes(self):
        from ankiforge_ai.ui.review_content import preview, skip_reason, item_title
        from copy import deepcopy
        ui_locale.activate_language("en")
        raw = "已写入，答案，参考答案。<A>"
        item = dict(front=raw, back="已写入", selected=False, duplicate=True,
                    evidence=[dict(kind="quote", quote=raw, locator="题面")], status="skipped")
        original = deepcopy(item)
        html = preview(item, 1, True, lambda n: "card",
                       [dict(direction="forward", ord=0, question="问题", answer="答案")])
        self.assertIn("Duplicate · Skip", html)
        self.assertIn("Quote · 题面", html)
        self.assertIn("已写入，答案，参考答案。&lt;A&gt;", html)
        self.assertIn("Skipped · Duplicate", item_title(item, False))
        self.assertEqual(skip_reason(item), "重复跳过")
        self.assertEqual(original, item)
        ui_locale.activate_language("zh")
        self.assertEqual(item_title(item, True), "重复，将跳过")

    def test_cannot_overwrite_unreadable_preferences_with_defaults(self):
        methods = dialog_methods()
        with TemporaryDirectory() as directory:
            adapter = WorkbenchPreferencesAdapter(Path(directory) / "user_files/preferences.json")
            original = WorkbenchPreferences(output_language="en")
            adapter.save(original)
            dialog = Mock(ui_language="zh", _classic_panel=None, _preferences=original,
                          _preferences_adapter=adapter)
            dialog._save_preferences.side_effect = lambda value: methods["_save_preferences"](dialog, value)
            adapter.path.write_bytes(b"partial")
            warning = Mock()
            with patch.dict("sys.modules", {"aqt.utils": Mock(showWarning=warning)}):
                methods["toggle_language"](dialog, "system")
            self.assertEqual(adapter.path.read_bytes(), b"partial")
            self.assertEqual(dialog._preferences, original.with_updates(ui_language="system"))
            warning.assert_called_once()

    def test_opening_connection_first_resolves_saved_choice_once(self):
        with patch.object(WorkbenchPreferencesAdapter, "load", return_value=WorkbenchPreferences(ui_language="en")) as load:
            self.assertEqual(ui_locale.ui("撤销", "Undo"), "Undo")
            self.assertEqual(ui_locale.ui("撤销", ""), "撤销")
            load.assert_called_once()
        self.assertEqual(ui_locale.activate_language("zh"), "zh")
        self.assertEqual(ui_locale.ui("撤销", "Undo"), "撤销")

    def test_only_known_messages_and_display_labels_are_localized(self):
        from ankiforge_ai.ui.trial import Face
        from ankiforge_ai.ui.batch_logic import card_receipt, omission, request_status
        face = Face(0, 0, "a", 1, "cloze")
        user = "连接已关闭。  Show answer"
        original = [{"status": "created", "card_ids": [1]}, {"status": "updated", "card_ids": [2]}]
        for lang in ("zh", "en"):
            ui_locale.activate_language(lang)
            self.assertEqual(omission({"selected": False, "duplicate": True}), "重复跳过")
            self.assertEqual(face.label, "挖空 c2")
            self.assertEqual(ui_locale.problem_text(user), user)
            self.assertIn("连接已关闭。", request_status({"feedback": {"count": 1, "reason": "连接已关闭。"}}))
            if lang == "en":
                self.assertEqual(ui_locale.problem_text("连接已关闭。"), "The connection has closed.")
                self.assertEqual(face.display_label, "Cloze c2")
                self.assertIn("Retained in place 1", card_receipt(original))
            else:
                self.assertEqual(face.display_label, face.label)
                self.assertIn("原位保留 1", card_receipt(original))

    def test_short_prompt_and_deadline_preserve_identifiers_in_both_languages(self):
        # Load the pure presenters without importing aqt or accessing a clipboard.
        source = Path(ui_locale.__file__).with_name("learning_handoff.py")
        tree = ast.parse(source.read_text(encoding="utf-8"))
        tree.body = [
            fn for fn in tree.body
            if isinstance(fn, ast.FunctionDef) and fn.name in ("short_prompt", "deadline")
        ]
        from datetime import datetime
        namespace = {"ui": ui_locale.ui, "datetime": datetime}
        exec(compile(tree, str(source), "exec"), namespace)
        for lang in ("en", "zh"):
            ui_locale.activate_language(lang)
            for kind in ("review", "feedback", "project", "selection"):
                handoff = dict(kind=kind, code="H1P2X3", discover=False,
                               expires_at="2026-01-01T12:00:00+00:00")
                prompt = namespace["short_prompt"](handoff)
                self.assertIn(handoff["code"], prompt)
                self.assertIn(handoff["code"], namespace["deadline"](handoff))
                self.assertEqual(prompt.isascii(), lang == "en")
                self.assertNotIn(handoff["code"], namespace["short_prompt"](dict(handoff, discover=True)))

    def test_system_choice_is_persistent_but_resolution_is_local(self):
        original = WorkbenchPreferences(ui_language="system", output_language="zh")
        from ankiforge_ai.ui.ui_locale import resolve_language
        with TemporaryDirectory() as directory:
            adapter = WorkbenchPreferencesAdapter(Path(directory) / "user_files/preferences.json")
            adapter.save(original)
            self.assertEqual(adapter.load(), original)
        for locale, expected in (("zh_CN", "zh"), ("zh-Hant-TW", "zh"), ("en_US", "en"),
                                 ("es_ES", "en"), ("", "en")):
            self.assertEqual(resolve_language("system", locale), expected)
            self.assertEqual(resolve_language("zh", locale), "zh")
            self.assertEqual(resolve_language("en", locale), "en")

    def test_failed_save_keeps_session_and_warns_with_or_without_classic(self):
        methods = dialog_methods()
        original = WorkbenchPreferences(output_language="zh")
        for loaded in (False, True):
            adapter = Mock(load=Mock(return_value=original), save=Mock(side_effect=OSError()))
            adapter.activate_language.return_value = "en"
            dialog = Mock(ui_language="zh", _classic_panel=Mock() if loaded else None,
                          _preferences=original, _preferences_adapter=adapter)
            dialog._save_preferences.side_effect = lambda pref: methods["_save_preferences"](dialog, pref)
            warning = Mock()
            with patch.dict("sys.modules", {"aqt.utils": Mock(showWarning=warning)}):
                methods["toggle_language"](dialog)
            warning.assert_called_once()
            self.assertIn("could not be saved", warning.call_args.args[0])
            self.assertEqual(dialog._preferences, original.with_updates(ui_language="en"))
            dialog.learning.set_language.assert_called_once_with("en")
            if loaded:
                dialog.card_maker_panel.set_language.assert_called_once()
            else:
                dialog.card_maker_panel.set_language.assert_not_called()
