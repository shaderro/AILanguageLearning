import unittest
from types import SimpleNamespace
from backend.assistants.explanation_language import explanation_language_name, explanation_language_contract
from backend.assistants.sub_assistants.sub_assistant import SubAssistant


class ExplanationLanguageTest(unittest.TestCase):
    def test_contract_is_per_request_and_not_the_content_language(self):
        calls = []
        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"explanation":"Example"}'))])
        assistant = SubAssistant.__new__(SubAssistant)
        assistant.sys_prompt = 'Base analyzer'
        assistant.build_prompt = lambda **kwargs: 'Learning language: de'
        assistant.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        assistant.model='test';assistant.max_tokens=50;assistant.max_retries=1;assistant.parse_json=False
        for ui in ['en', 'zh-CN']:
            assistant.run(system_prompt_suffix=explanation_language_contract(ui))
        self.assertIn('EXPLANATION_LANGUAGE = English', calls[0]['messages'][0]['content'])
        self.assertIn('EXPLANATION_LANGUAGE = Chinese', calls[1]['messages'][0]['content'])
        self.assertNotIn('EXPLANATION_LANGUAGE = English', calls[1]['messages'][0]['content'])
        self.assertEqual(assistant.sys_prompt, 'Base analyzer')
        self.assertEqual(explanation_language_name('中文'), 'Chinese')


if __name__ == '__main__':
    unittest.main()
