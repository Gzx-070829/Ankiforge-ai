"""Offline contracts for the writer's fields, not UI or physical-device tests."""
import unittest

from ankiforge_ai.agent.card_faces import pocket_4 as face


class PortableContent(unittest.TestCase):
    def test_question_and_answer(self):
        self.assertNotIn('放大原图', face.QUESTION)
        self.assertNotIn('图中原有问题', face.CSS)
        self.assertIn('放大题图', face.QUESTION)
        self.assertLess(face.ANSWER.index('{{Back}}'), face.ANSWER.index('{{Extra}}'))
        self.assertLess(face.ANSWER.index('{{Back}}'), face.ANSWER.index('{{Source}}'))
        self.assertNotIn('.afs-line:not(:has(.afs-original[open]))', face.CSS)

    def test_allowed(self):
        from ankiforge_ai.agent.portable_fields import validate_fields, validate_text
        for text in (r'\(x/y = \frac{1}{2}\)', r'\[A\\B\]', '1/2 + 3/4', '1 / 2',
                     '题干中的 token 表示一个单词', 'https://example.org/home/reading',
                     'The file is in chapter 2.', r'\(\int_0^1 f(x)\,dx\)'):
            validate_text(text)
        validate_fields(['<div class="af-front">a &lt; b<br>c</div>',
                         '<img src="ankiforge-' + 'a' * 64 + '.png" style="max-width:100%;height:auto">'])

    def test_denied_without_echo(self):
        from ankiforge_ai.agent.portable_fields import PortableError, validate_fields, validate_text
        for text in (r'C:\Users\Alice\doc.pdf', '请看 D:/课件/实验.pdf', r'\\server\folder\a.png',
                     '/Users/Alice/Desktop/x', '/home/me/a', 'file:///private/a', '/tmp/x',
                     '来源/Users/姓名/讲义.pdf', '~/资料/图.png', '/repo/demo/a.pdf',
                     'https://example.org/?token=abcdefghijkl', 'session="1234567890abcdef"',
                     'sk-proj-' + 'x' * 36, 'Bearer ' + 'a' * 32, 'access_token=abcdefghijklmn',
                     'data:image/png;base64,ABC', '[sound:https://example.org/a]',
                     r'\(\href{https://example.org}{z}\)', 'http://127.0.0.1:1234/api'):
            with self.subTest(sample=text[:2]), self.assertRaises(PortableError) as error:
                validate_text(text)
            self.assertNotIn(text, str(error.exception))
        for field in ('<img src="https://example.org/p.png">', '<img src="//example.org/p">',
                      '<img src="file:///x">', '<img src="a.png" onerror="window.close()">',
                      '<div style="background:url(//host)">x</div>', '<script>1</script>',
                      '<link rel="stylesheet" href="bad">', '<img src="a" src="b">',
                      '<div>file&#58;///tmp/x</div>', '<div>sk-proj-<b>' + 'x' * 36 + '</b></div>'):
            with self.subTest(sample=field[:5]), self.assertRaises(PortableError):
                validate_fields([field])
