"""Run: python -m unittest scripts.checks.test_grammar_title"""
import ast
from pathlib import Path
import unittest
from backend.assistants.grammar_title import normalize_title_segments, GRAMMAR_TITLE_INSTRUCTIONS


class GrammarTitleTest(unittest.TestCase):
    def test_multilingual_roles_preserve_exact_text(self):
        for title, parts in [
            ('man + Modalverb + Infinitiv', [('man', 'target_form'), (' + ', 'operator'),
                ('Modalverb', 'grammar_label'), (' + ', 'operator'), ('Infinitiv', 'grammar_label')]),
            ('把 + 宾语', [('把', 'target_form'), (' + ', 'operator'), ('宾语', 'grammar_label')]),
            ('ている（進行形）', [('ている', 'expression'), ('（', 'operator'), ('進行形', 'grammar_label'), ('）', 'operator')]),
            ('nicht nur ... sondern auch', [('nicht nur', 'expression'), (' ... ', 'operator'), ('sondern auch', 'expression')]),
        ]:
            with self.subTest(title=title):
                segments = [dict(text=text, role=role) for text, role in parts]
                self.assertEqual(normalize_title_segments(title, segments), segments)

    def test_legacy_malformed_and_stale_metadata_is_optional(self):
        for segments in (None, [], 'title', [None], [{'text': 'man'}],
                         [{'text': 'man', 'role': []}], [{'text': 'man', 'role': 'unknown'}],
                         [{'text': '', 'role': 'target_form'}],
                         [{'text': 'other title', 'role': 'target_form'}]):
            with self.subTest(segments=segments):
                self.assertEqual(normalize_title_segments('man', segments), [])

    def test_prompts_request_roles_only_for_grammar(self):
        # Execute the real constructors without loading network/database dependencies.
        source = Path('backend/assistants/main_assistant_knowledge_detection.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        constructors = []
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in ('_ParagraphKnowledgeAnalyzer', '_SentenceKnowledgeAnalyzer'):
                node.body = [part for part in node.body if isinstance(part, ast.FunctionDef) and part.name == '__init__']
                constructors.append(node)
        class Capture:
            def __init__(self, **kwargs):
                self.prompt = kwargs['sys_prompt']
        scope = {'SubAssistant': Capture, 'GRAMMAR_TITLE_INSTRUCTIONS': GRAMMAR_TITLE_INSTRUCTIONS, 'LEXICAL_POLICY_INSTRUCTIONS': 'Lexical policy'}
        exec(compile(ast.Module(body=constructors, type_ignores=[]), '<analyzer constructors>', 'exec'), scope)
        self.assertIn(GRAMMAR_TITLE_INSTRUCTIONS, scope['_ParagraphKnowledgeAnalyzer']().prompt)
        self.assertIn(GRAMMAR_TITLE_INSTRUCTIONS, scope['_SentenceKnowledgeAnalyzer']('grammar').prompt)
        self.assertIn('title_segments', scope['_SentenceKnowledgeAnalyzer']('vocab').prompt)


if __name__ == '__main__':
    unittest.main()
