import unittest
from backend.preprocessing.sentence_processor import split_sentences, group_short_reading_sentences


class ReadingSentencesTest(unittest.TestCase):
    def test_quotes_and_punctuation_runs_stay_with_sentence(self):
        cases = [
            ('zh', '他说：“你好！”她回答：“好。”', ['他说：“你好！”', '她回答：“好。”']),
            ('ja', '「本当！？」次の話です。', ['「本当！？」', '次の話です。']),
            ('en', 'He shouted "Stop!" Then he left.', ['He shouted "Stop!"', 'Then he left.']),
            ('en', '“Go!” she said. Then we left.', ['“Go!” she said.', 'Then we left.']),
            ('de', '„Los!“, sagte sie. Dann ging sie.', ['„Los!“, sagte sie.', 'Dann ging sie.']),
            ('en', 'Really?! Yes!!', ['Really?!', 'Yes!!']),
            ('ar', 'مرحبا؟ نعم!', ['مرحبا؟', 'نعم!']),
        ]
        for language, text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(split_sentences(text, language), expected)

    def test_abbreviations_numbers_and_ellipsis(self):
        self.assertEqual(split_sentences('Dr. Smith paid 3.14 euros. Then left.', 'en'),
                         ['Dr. Smith paid 3.14 euros.', 'Then left.'])
        self.assertEqual(split_sentences('Wait... Really?', 'en'), ['Wait...', 'Really?'])

    def test_orphan_mark_on_next_line_preserves_exact_source(self):
        text = '他说：“你好！\n”\n这是下一句。'
        self.assertEqual(split_sentences(text, 'zh'), ['他说：“你好！\n”', '这是下一句。'])
        self.assertEqual(split_sentences('？！', 'zh'), [])

    def test_short_reading_groups_keep_exact_offsets_and_paragraphs(self):
        text = 'Ja.  Er ging nach Hause.\nNein.\n\nEin neuer Absatz.'
        result = group_short_reading_sentences(text, split_sentences(text, 'de'), 'de')
        self.assertEqual(result, ['Ja.  Er ging nach Hause.', 'Nein.', 'Ein neuer Absatz.'])
        cursor = 0
        for sentence in result:
            start = text.find(sentence, cursor)
            self.assertGreaterEqual(start, cursor)
            cursor = start+len(sentence)


if __name__ == '__main__':
    unittest.main()
