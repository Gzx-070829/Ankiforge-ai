"""Offline import contracts. The Qt integration run lives in check_sources_020.py."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from ankiforge_ai.document.learning_source import from_file, from_text


class LearningSources(unittest.TestCase):
    def test_outline_points_are_grounded_within_each_section(self):
        source = from_text("# 系统\n## 定义\n系统是指相互关联的部件。\n## 对比\n对比两种连接方式。")
        first, second = source["sections"]
        self.assertEqual(first["outline"][0]["type"], "definition")
        self.assertEqual(second["outline"][0]["type"], "comparison")
        for section in (first, second):
            self.assertLessEqual(len(section["outline"]), 3)
            for point in section["outline"]:
                self.assertIn(point["title"], section["text"])
                self.assertIn(point["priority"], ("essential", "important", "optional"))

    def test_chapters_keep_verbatim_evidence_and_stable_identity(self):
        text = "# 采样\n## 目录\n1. 系统\n## 采样率\n- 频率 8 Hz\n- 周期 0.125 s\n```\n# 示例注释\n```"
        source = from_text(text)
        self.assertEqual(source["title"], "采样")
        self.assertEqual(source["version"], hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual(json.loads(json.dumps(source)), source)
        toc, lesson = source["sections"]
        self.assertFalse(toc["selected"])
        self.assertIn("目录", toc["reason"])
        self.assertIn("- 频率 8 Hz", lesson["text"])
        self.assertIn("# 示例注释", lesson["text"])
        self.assertIn("4", lesson["locator"])
        self.assertTrue(lesson["selected"])
        more = from_text(text + "\n## 参考文献\n[1] 教材")
        self.assertEqual(more["sections"][:2], [toc, lesson])
        self.assertFalse(more["sections"][-1]["selected"])
        changed = from_text(text.replace("8 Hz", "9 Hz"))
        self.assertNotEqual(changed["sections"][1]["id"], lesson["id"])

    def test_long_unbroken_text_has_no_gaps(self):
        raw = "理论。边界条件；例题一。" * 1250
        parts = from_text(raw, title="课堂")["sections"]
        self.assertEqual("".join(p["text"] for p in parts), raw)
        self.assertTrue(all(0 < len(p["text"]) <= 5000 for p in parts))
        self.assertEqual(len({p["id"] for p in parts}), len(parts))

    def test_plain_headings_and_duplicate_suggestions(self):
        section = "第一章 速度\n平均速度等于总位移除以总时间。"
        a, b, c = from_text(section + "\n第二章 方向\n用正负号区分方向。\n" + section)["sections"]
        self.assertTrue(a["selected"] and b["selected"])
        self.assertNotEqual(a["id"], c["id"])
        self.assertFalse(c["selected"])
        self.assertIn("重复", c["reason"])

    def test_bad_or_excessive_input_never_yields_partial_sources(self):
        for invalid in ("", "  ", "ab\x00c", "\udfff", "字" * 300001, "# A\nx\n" * 301):
            with self.assertRaises(ValueError):
                from_text(invalid)

    def test_utf16_markdown_frontmatter_and_link_are_inert(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "class.md"
            path.write_text("---\ntitle: 声波\nprivate: omit-me\n---\n# 振动\n![示例](file:///absent.png)", encoding="utf-16")
            source = from_file(path)
            self.assertEqual(source["version"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(source["title"], "声波")
            self.assertNotIn("omit-me", str(source))
            self.assertNotIn(tmp, str(source))
            self.assertNotIn("image", source["sections"][0])
            self.assertIn("图片", str(source["warnings"]))

    def test_existing_office_ir_preserves_table_slide_order_and_no_external_target(self):
        folder = Path(__file__).parents[1] / "fixtures" / "documents"
        doc = from_file(folder / "lesson.docx")
        self.assertIn("List item", doc["sections"][0]["text"])
        self.assertIn("A\tB", doc["sections"][0]["text"])
        self.assertNotIn("example.invalid", str(doc))
        slides = from_file(folder / "slides.pptx")
        self.assertEqual([s["title"] for s in slides["sections"]], ["First Slide", "Second Slide"])
        self.assertEqual([s["locator"] for s in slides["sections"]], ["幻灯片 1", "幻灯片 2"])
        self.assertIn("公式", str(slides["warnings"]))

    def test_bad_archive_wrong_type_and_oversized_file_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doc = root / "untrusted.docx"
            with ZipFile(doc, "w") as archive:
                archive.writestr("word/vbaProject.bin", b"abc")
                archive.writestr("[Content_Types].xml", b"abc")
            large = root / "large.pdf"
            with large.open("wb") as stream:
                stream.truncate(10 * 1024 * 1024 + 1)
            for path in (doc, large, root, root / "absent.md", root / "unknown.exe"):
                with self.assertRaises(ValueError) as caught:
                    from_file(path)
                self.assertNotIn(tmp, str(caught.exception))

    def test_cropped_slide_media_does_not_expose_hidden_pixels(self):
        with ZipFile(Path(__file__).parents[1] / "fixtures" / "documents" / "slides.pptx") as src:
            parts = {k: src.read(k) for k in src.namelist()}
        presentation = "ppt/presentation.xml"
        parts[presentation] = parts[presentation].replace(b"r:id='rId1'", b"r:id='rId1' id='256'")
        slide = "ppt/slides/slide1.xml"
        parts[slide] = parts[slide].replace(
            b"</p:spTree>",
            b'<p:pic><p:blipFill><a:blip/><a:srcRect l="24000"/></p:blipFill></p:pic></p:spTree>')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "slides.pptx"
            with ZipFile(path, "w") as dest:
                for key, data in parts.items():
                    dest.writestr(key, data)
            result = from_file(path)
        self.assertNotIn("image", result["sections"][0])
        self.assertTrue(any("幻灯片 1" in w and "裁剪" in w for w in result["warnings"]))

    def test_no_open_attempt_for_network_or_device_paths(self):
        with patch.object(Path, "stat", side_effect=AssertionError("unexpected access")):
            for path in ("//server/course.txt", r"\\.\device.txt", "https://example.invalid/lesson.txt"):
                with self.assertRaises(ValueError):
                    from_file(path)
