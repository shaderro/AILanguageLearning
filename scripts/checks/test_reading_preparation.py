import unittest
import ast
import re
import json
from pathlib import Path
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from backend.assistants.explanation_language import explanation_language_contract
from backend.assistants.lexical_policy import normalize_lexical_item, normalize_context, serialize_analysis_offsets
from backend.assistants.grammar_title import normalize_title_segments
from backend.services.reading_preparation import preparation_candidates, validate_plan
from backend.preprocessing.article_processor import process_article

FIXTURES = json.loads(Path('scripts/checks/fixtures/reading_preparation.json').read_text(encoding='utf-8'))


def expected_partition(case, merge=True):
    candidates=preparation_candidates(case['text'],case['language'])
    blocks=[]
    for c in candidates:
        noise=any(c['text'] in fragment for fragment in case['noise'])
        block=dict(first=c['id'],last=c['id'],kind='noise' if noise else 'body',
                   reason='navigation' if noise else 'body',confidence=.99)
        if (merge and not noise and blocks and blocks[-1]['kind']=='body'
            and candidates[blocks[-1]['first']-1]['paragraph']==c['paragraph']
            and c['id']-blocks[-1]['first']<3
            and len(candidates[blocks[-1]['first']-1]['text'])<30
            and len(case['text'][candidates[blocks[-1]['first']-1]['start']:c['end']])<120):
            blocks[-1]['last']=c['id'];blocks[-1]['reason']='reading_unit'
        else: blocks.append(block)
    return candidates,dict(language=case['language'],issues=[],blocks=blocks)


class ReadingPreparationTest(unittest.TestCase):
    def test_actual_analyzer_keeps_highlight_offsets_after_noise_exclusion(self):
        # Use the real preprocessing and anchor pipeline, with only the model
        # selection stubbed. An emoji before the body exercises UTF-16 offsets.
        tree=ast.parse(Path('backend/assistants/main_assistant_knowledge_detection.py').read_text(encoding='utf-8'))
        parts=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in {'_paragraph_knowledge_budget','_map_exact_anchors_to_tokens'}]
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MainAssistant')
        cls.body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in {'_analyze_text_paragraph','_fill_analysis_grammar_examples','_review_analysis_lexical_contexts'}]
        parts.append(cls)
        scope=dict(re=re,Any=Any,Dict=Dict,List=List,Optional=Optional,explanation_language_contract=explanation_language_contract,
            normalize_lexical_item=normalize_lexical_item,normalize_context=normalize_context,
            serialize_analysis_offsets=serialize_analysis_offsets,normalize_title_segments=normalize_title_segments)
        exec(compile(ast.Module(body=parts,type_ignores=[]),'<actual prepared anchor pipeline>','exec'),scope)
        MainAssistant=scope['MainAssistant']
        case=deepcopy(FIXTURES[0]);case['text']='🙂 '+case['text']
        case['noise'][0]='🙂 '+case['noise'][0]
        candidates,response=expected_partition(case)
        plan=validate_plan(case['text'],candidates,response,'de')
        selected=[u['text'] for u in plan['units']]
        sid=next(i+1 for i,text in enumerate(selected) if 'Bahnhof' in text)
        point=dict(kind='vocab',vocab_body='Bahnhof',canonical_form='Bahnhof',lexical_type='word',
            selection_basis='lexical_unit',part_of_speech='NOUN',explanation='A railway station.',
            simple_example='Der **Bahnhof** ist hier.',examples=[dict(sentence_id=sid,
            anchors=[dict(anchor_text='Bahnhof')],context_reason=None,context_explanation=None,context_evidence=[])])
        assistant=MainAssistant.__new__(MainAssistant)
        assistant._user_id=None;assistant._db_session=None
        assistant._text_paragraph_analyzer=SimpleNamespace(run=lambda **kwargs:{'knowledge_points':[point]})
        with redirect_stdout(StringIO()):
            article=process_article(case['text'],language='de',prepared_sentences=selected)
            article['_offset_source']=case['text']
            result=assistant._analyze_text_paragraph(article,case['text'],'de','English','B1')
        self.assertEqual([s['sentence_body'] for s in result['sentences']],selected)
        anchor=result['vocab_knowledge_points'][0]['examples'][0]['anchors'][0]
        original_index=case['text'].index('Bahnhof')
        self.assertEqual(anchor['source_char_start'],len(case['text'][:original_index].encode('utf-16-le'))//2)
        self.assertEqual(result['offset_encoding'],'utf-16')

    def test_three_languages_remove_only_labeled_noise_and_preserve_source(self):
        for case in FIXTURES:
            with self.subTest(name=case['name']):
                candidates,response=expected_partition(case)
                plan=validate_plan(case['text'],candidates,response,case['language'])
                for fragment in case['body']:self.assertIn(fragment,plan['prepared_text'])
                for fragment in case['noise']:self.assertNotIn(fragment,plan['prepared_text'])
                for span in plan['units']+plan['excluded']:
                    self.assertEqual(span['text'],case['text'][span['start']:span['end']])
                self.assertLess(plan['unit_count'],len(candidates)-len(case['noise']))
                with redirect_stdout(StringIO()):
                    article=process_article(case['text'],language=case['language'],
                        prepared_sentences=[u['text'] for u in plan['units']])
                self.assertEqual([s['sentence_body'] for s in article['sentences']],[u['text'] for u in plan['units']])
                self.assertEqual([s['sentence_id'] for s in article['sentences']],list(range(1,len(plan['units'])+1)))

    def test_reject_omissions_overlap_reordering_out_of_range_and_all_noise(self):
        case=FIXTURES[0];candidates,response=expected_partition(case,False)
        invalid=[]
        missing=deepcopy(response);missing['blocks'].pop();invalid.append(missing)
        overlap=deepcopy(response);overlap['blocks'][1]['first']=1;invalid.append(overlap)
        order=deepcopy(response);order['blocks'].reverse();invalid.append(order)
        outside=deepcopy(response);outside['blocks'][-1]['last']=999;invalid.append(outside)
        empty=deepcopy(response)
        for block in empty['blocks']:block.update(kind='noise',reason='navigation')
        invalid.append(empty)
        for value in invalid:
            with self.assertRaises(ValueError):validate_plan(case['text'],candidates,value,'de')

    def test_uncertain_noise_kept_and_poem_lines_not_merged(self):
        case=FIXTURES[0];candidates,response=expected_partition(case,False)
        response['blocks'][0]['confidence']=.6
        plan=validate_plan(case['text'],candidates,response,'de')
        self.assertIn(case['noise'][0],plan['prepared_text'])
        self.assertIn('uncertain_content_retained',plan['warnings'])
        raw='First line\nSecond line'
        candidates=preparation_candidates(raw,'en','line')
        with self.assertRaises(ValueError):
            validate_plan(raw,candidates,dict(language='en',issues=[],blocks=[dict(first=1,last=2,kind='body',reason='reading_unit',confidence=1)]),'en','line')

    def test_paragraph_boundaries_unicode_and_injected_replacement_text(self):
        raw='🙂 Hi!\n\nHallo.'
        candidates=preparation_candidates(raw,'de')
        response=dict(language='de',issues=[],blocks=[dict(first=1,last=2,kind='body',reason='reading_unit',confidence=1)])
        with self.assertRaises(ValueError):validate_plan(raw,candidates,response,'de')
        response['blocks']=[dict(first=c['id'],last=c['id'],kind='body',reason='body',confidence=1,text='REWRITE') for c in candidates]
        plan=validate_plan(raw,candidates,response,'de')
        self.assertIn('🙂 Hi!',plan['prepared_text']);self.assertNotIn('REWRITE',plan['prepared_text'])


if __name__=='__main__':unittest.main()
