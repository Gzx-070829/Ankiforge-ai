"""Keep the fields, both sides and styling of every released note type intact."""

from hashlib import sha256
import json
import unittest

from ankiforge_ai.agent.card_faces import LAYOUTS, for_model


# From the saved 0.26.0 layouts, before grouping them by note type.
# A revised design must get a new layout number. Existing notes may use any of these.
SAVED_LAYOUTS = {
    "AnkiForge 学习卡": "e3ac3b259592ab4ce1ed131302296be8bf8b3dd77f1d237e8fc2ea3fdd92289c",
    "AnkiForge 学习卡 2": "89d57a696509a1b546531cdf9bf13f30311ec906d40b992e4f9ad4598b24f0cd",
    "AnkiForge 学习卡 3": "18d5fdc06d80b45dcd91b0c2a1758501ac93c8f4a8e7912af28eb5011d0990e2",
    "AnkiForge 随身卡 4": "a9a606357940485e8e769cc53e7cc1b8cb26d98bc8e80cacaeb8923ee652beec",
    "AnkiForge 随身卡 5": "b372d8cd13fdbbab702b67a64d608199046dd513a7e45db5def1f14d81928c24",
    "AnkiForge 随身卡 6": "3c99735d236f5940fbbd2fa7330fc6c2a073502fc3444913643859a8aa43ca00",
    "AnkiForge 随身卡 7": "295bfa5888d6643abb4b8dcfc1cf79198f2dda77867dd7c7fe236ebd4fbb7055",
    "AnkiForge 随身卡 8": "67407d7715cbc81517dd91cbbdfb11f2c7477dedc61126df33bfb9bd06137565"
}


class SavedLayoutsTest(unittest.TestCase):
    def test_released_layouts_keep_their_contents(self):
        by_name = {layout.face.NAME: layout for layout in LAYOUTS.values()}
        for name, expected in SAVED_LAYOUTS.items():
            with self.subTest(name=name):
                layout = by_name[name]
                face = layout.face
                content = json.dumps(
                    [name, layout.fields, face.QUESTION, face.ANSWER, face.CSS],
                    ensure_ascii=False, separators=(",", ":"),
                )
                self.assertEqual(sha256(content.encode()).hexdigest(), expected)

    def test_a_users_template_edit_disables_exact_match(self):
        for number, layout in LAYOUTS.items():
            with self.subTest(number=number):
                face = layout.face
                model = {
                    "name": face.NAME, "type": 0, "css": face.CSS,
                    "flds": [{"name": field} for field in layout.fields],
                    "tmpls": [{"qfmt": face.QUESTION, "afmt": face.ANSWER}],
                    "req": [[0, "any", [0]]],
                }
                self.assertIs(for_model(model), layout)
                model["tmpls"][0]["afmt"] += "<p>My own hint</p>"
                self.assertIsNone(for_model(model))
