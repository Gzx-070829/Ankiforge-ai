"""Exercise the lazy desktop and CLI without Anki, Qt, a socket or user data."""
import ast
import base64
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from ankiforge_ai.ui.workbench_preferences_adapter import WorkbenchPreferencesAdapter
from ankiforge_ai.workbench.preferences import WorkbenchPreferences
from skills.ankiforge.scripts import forge
from tests.cards.test_agent_images import png


ROOT = Path(__file__).resolve().parents[2]


def dialog_methods():
    # Execute only the controller methods. Leave Qt, Anki, and GUI construction unloaded.
    path = ROOT / "ankiforge_ai/ui/main_dialog.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    dialog = next(c for c in tree.body if isinstance(c, ast.ClassDef) and c.name == "MainDialog")
    methods = [f for f in dialog.body if isinstance(f, ast.FunctionDef)
               and f.name in ("toggle_language", "_save_preferences")]
    namespace = {"WorkbenchPreferences": WorkbenchPreferences}
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


class DesktopTests(unittest.TestCase):
    def test_home_language_survives_lazy_panel_and_restart(self):
        methods = dialog_methods()
        with TemporaryDirectory() as tmp:
            adapter = WorkbenchPreferencesAdapter(Path(tmp) / "user_files" / "preferences.json")
            original = WorkbenchPreferences(output_language="en")
            adapter.save(original)
            dialog = Mock(ui_language="zh", _classic_panel=None,
                          _preferences=adapter.load(), _preferences_adapter=adapter)
            dialog._save_preferences.side_effect = lambda value: methods["_save_preferences"](dialog, value)
            # Another settings surface may have saved a new output language.
            original = original.with_updates(output_language="zh")
            adapter.save(original)
            for language in ("en", "zh"):
                methods["toggle_language"](dialog)
                expected = original.with_updates(ui_language=language)
                self.assertEqual(dialog._preferences, expected)
                self.assertEqual(adapter.load(), expected)
                self.assertIsNone(dialog._classic_panel)
                dialog.card_maker_panel.set_language.assert_not_called()

    def test_images_option_expands_quoted_home_with_spaces(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "课堂 图片"
            folder.mkdir()
            data = png()
            (folder / "练习.png").write_bytes(data)
            payload = {"op": "submit", "items": [{"image_file": "练习.png"}]}
            stdin = Mock(buffer=io.BytesIO(json.dumps(payload).encode()))
            with patch.dict("os.environ", HOME=tmp, USERPROFILE=tmp), \
                    patch("sys.argv", ["forge.py", "--images", "~/课堂 图片"]), \
                    patch("sys.stdin", stdin), patch("sys.stdout", Mock(buffer=io.BytesIO())), \
                    patch.object(forge, "invoke", return_value={}) as invoke:
                self.assertEqual(forge.main(), 0)
            self.assertEqual(invoke.call_args.args[1]["items"],
                             [{"image": base64.b64encode(data).decode("ascii")}])
