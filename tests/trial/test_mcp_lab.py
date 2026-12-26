"""The lab only works on an explicitly created, disposable profile."""
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "compat"))
try:
    import mcp_lab as console
finally:
    sys.path.pop(0)


class LabTests(unittest.TestCase):
    def test_sensitive_values_do_not_reach_logs(self):
        result = console.safe(dict(link="link-secret", session="real-value", comparison="@comparison1",
                                   nested=[dict(token="another", error="cannot open C:\\Private\\session.txt")]))
        self.assertEqual(result["comparison"], "@comparison1")
        for token in ("real-value", "link-secret", "another", "Private"):
            self.assertNotIn(token, str(result))
        self.assertGreater(console.measure({"字": 1})["bytes"], console.measure({"字": 1})["chars"])

    def test_discovery_aliases_and_image_delivery(self):
        raw = b"\x89PNG\r\n\x1a\n" + b"simulated"
        class Session:
            async def call_tool(self, name, arguments):
                if name == "capabilities":
                    data = dict(session="mock-secret")
                    blocks = []
                else:
                    self.args = arguments
                    data = dict(phase="image", image_version=hashlib.sha256(raw).hexdigest())
                    blocks = [SimpleNamespace(type="image", mimeType="image/png", data=base64.b64encode(raw))]
                return SimpleNamespace(structuredContent=data, isError=False,
                                       content=[SimpleNamespace(text=json.dumps(data))] + blocks)
        with TemporaryDirectory() as root:
            session = Session()
            client = console.Client(session, Path(root))
            caps = asyncio.run(client.run(dict(name="capabilities", arguments={}), 1))
            self.assertNotIn("mock-secret", str(caps))
            self.assertTrue(caps["data"]["session"].startswith("@"))
            result = asyncio.run(client.run(dict(name="project", arguments=dict(session="@session")), 2))
            self.assertEqual(session.args["session"], "mock-secret")
            self.assertEqual((Path(root) / result["attachment"]).read_bytes(), raw)
            self.assertNotIn("mock-secret", str(result))

    def test_missing_guards_refuse_any_command(self):
        with TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                console.check(Path(root))

    def test_redaction_keeps_multiline_equations_and_schema_patterns(self):
        equation = r"\(\begin{matrix}a&b\\c&d\end{matrix}\)"
        schema = r"^(?:[^/\\]+)$"
        self.assertEqual(console.safe([equation, schema]), [equation, schema])
        self.assertEqual(console.safe(r"file \\host\private\asset.png"), "file [local path]")
