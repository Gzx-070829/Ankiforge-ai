"""Check first-use wording without a running Anki, Qt, or a live clipboard."""
import ast
from pathlib import Path
import unittest
from unittest.mock import Mock


def chat_methods():
    path = Path(__file__).resolve().parents[2] / "ankiforge_ai/ui/studio_start.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    chat = next(c for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "FromChat")
    methods = [f for f in chat.body if isinstance(f, ast.FunctionDef) and f.name in ("refresh", "_copy", "_edited", "message", "_details")]
    env = {"QApplication": Mock(), "QTimer": Mock(), "ui": lambda zh, en: zh}
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), "exec"), env)
    return env


class ChatHintsTests(unittest.TestCase):
    def test_access_does_not_confirm_message_delivery(self):
        env = chat_methods()
        dialog = Mock(route="", copied=False, received=False)
        dialog._details.side_effect = lambda: env["_details"](dialog)
        dialog.message.side_effect = lambda: env["message"](dialog)
        dialog.owner.stopped.is_set.return_value = False
        # A request from another tool is not a receipt for this prompt.
        for bridge, op, expected in (
            (None, None, "先开启本机连接"),
            (True, None, "等待工具访问"),
            (True, "capabilities", "工具已访问"),
            (True, "status", "工具已访问"),
            (None, "status", "先开启本机连接"),
        ):
            with self.subTest(bridge=bridge, op=op):
                dialog.owner.bridge, dialog.owner.last_rpc = bridge, op
                env["refresh"](dialog)
                hint = dialog.step.setText.call_args.args[0]
                self.assertIn(expected, hint)
                if bridge:
                    self.assertNotIn("等待助手回稿", hint)
                    dialog.copied = True
                    env["refresh"](dialog)
                    following = dialog.step.setText.call_args.args[0]
                    self.assertIn("原对话", following)
                    self.assertIn("粘贴并发送", following)
                    self.assertNotIn("已发送", following)
                    self.assertNotIn("已收到", following)
                    dialog.copied = False
                else:
                    self.assertNotIn("粘贴并发送", hint)
                self.assertNotIn("已发送", hint)
                self.assertNotIn("已收到助手请求", hint)

    def test_copy_only_updates_clipboard_and_button(self):
        env = chat_methods()
        dialog = Mock(route="")
        dialog._details.side_effect = lambda: env["_details"](dialog)
        dialog.message.side_effect = lambda: env["message"](dialog)
        dialog.prompt.toPlainText.return_value = "我的短句"
        env["QApplication"].clipboard().text.return_value = "我的短句"
        env["_copy"](dialog)
        env["QApplication"].clipboard().setText.assert_called_once_with("我的短句")
        env["QApplication"].clipboard().text.assert_called_once_with()
        dialog.copy.setText.assert_called_once_with("已复制，未发送")
        self.assertFalse(dialog.owner.mock_calls)
        # Feedback persists until the user changes the prompt.
        env["QTimer"].singleShot.assert_not_called()
        dialog.prompt.toPlainText.return_value = "补一个条件"
        page = Mock()
        env["_edited"](dialog, page)
        self.assertEqual(page._chat_sentence, (dialog.context, "补一个条件"))
        dialog.copy.setText.assert_called_with("复制这句话")
        env["QApplication"].clipboard().setText.assert_called_once_with("我的短句")
        self.assertFalse(dialog.owner.mock_calls)

    def test_explicit_lab_copy_uses_visible_paths_only_after_connection(self):
        env = chat_methods()
        dialog = Mock(route="本次专用工具 --link <独立路径>")
        dialog._details.side_effect = lambda: env["_details"](dialog)
        dialog.message.side_effect = lambda: env["message"](dialog)
        dialog.owner.bridge = None
        dialog.prompt.toPlainText.return_value = "只用这门课"
        clipboard = env["QApplication"].clipboard()
        env["_copy"](dialog)
        clipboard.setText.assert_not_called()
        dialog.owner.bridge = True
        dialog.include_paths.isChecked.return_value = False
        guarded = "只用这门课\n\n只用本次独立库的工具。找不到就先停。"
        self.assertEqual(dialog.message(), guarded)
        self.assertNotIn(dialog.route, dialog.message())
        dialog.include_paths.isChecked.return_value = True
        clipboard.text.return_value = guarded + "\n\n" + dialog.route
        env["_copy"](dialog)
        clipboard.setText.assert_called_once_with(clipboard.text.return_value)
        self.assertFalse(dialog.owner.mock_calls)

    def test_copy_must_match_before_showing_success(self):
        env = chat_methods()
        dialog = Mock(route="")
        dialog._details.side_effect = lambda: env["_details"](dialog)
        dialog.message.side_effect = lambda: env["message"](dialog)
        dialog.prompt.toPlainText.return_value = "我的短句"
        clip = env["QApplication"].clipboard()
        clip.text.return_value = "旧内容"
        env["_copy"](dialog)
        clip.setText.assert_called_once_with("我的短句")
        dialog.copy.setText.assert_called_once_with("复制失败，请重试")
        self.assertFalse(dialog.owner.mock_calls)
        dialog.language = "en"
        clip.text.return_value = "我的短句"
        env["_copy"](dialog)
        dialog.copy.setText.assert_called_with("Copied, not sent")
        self.assertFalse(dialog.owner.mock_calls)
