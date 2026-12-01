import ast
import copy
import re
import unittest
from backend.assistants.explanation_language import explanation_language_contract
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from backend.assistants.lexical_policy import (
    normalize_lexical_item, normalize_context, lexical_identity, serialize_analysis_offsets,
    LEXICAL_POLICY_INSTRUCTIONS,
)
from backend.assistants.grammar_title import normalize_title_segments
from backend.preprocessing.token_processor import split_tokens


class LexicalPolicyTest(unittest.TestCase):
    def test_semantic_types_not_whitespace(self):
        for label, subtype, basis in [('sich erinnern', 'word', 'lexical_unit'),
            ('die Wohnung', 'word', 'lexical_unit'), ('auf jeden Fall', 'expression', 'fixed_expression'),
            ('気に入る', 'expression', 'idiom'), ('不管怎样', 'expression', 'fixed_expression')]:
            value = normalize_lexical_item(dict(vocab_body=label, lexical_type=subtype, selection_basis=basis), 'de', strict=True)
            self.assertEqual(value['lexical_type'], subtype)
        self.assertIsNone(normalize_lexical_item(dict(vocab_body='ein schönes Haus', lexical_type='expression', selection_basis='free_combination'), 'de', strict=True))
        self.assertIsNone(normalize_lexical_item(dict(vocab_body='word'), 'en', strict=True))
        self.assertEqual(normalize_lexical_item(dict(vocab_body='two words'), 'en')['lexical_type'], 'unknown')

    def test_context_value_and_grounding(self):
        sentence='Es ist nicht unbedingt nötig.'
        valid=dict(context_reason='usage_difference', context_explanation='nicht unbedingt = not necessarily', context_evidence=['nicht unbedingt'])
        self.assertTrue(normalize_context(valid, 'absolutely; necessarily', sentence)['context_explanation'])
        for value in [dict(valid, context_reason=None), dict(valid, context_evidence=['not in source']),
            dict(valid, context_explanation='- Absolutely; necessarily!'), dict(context_explanation='A legacy note')]:
            self.assertIsNone(normalize_context(value, 'absolutely; necessarily', sentence)['context_explanation'])

    def test_identity_language_pos_sense_and_unicode(self):
        word={'vocab_body':'bank', 'part_of_speech':'NOUN', 'sense_key':'finance'}
        key=lexical_identity(word,'en')
        self.assertNotEqual(key,lexical_identity(word,'de'))
        self.assertNotEqual(key,lexical_identity(dict(word,part_of_speech='VERB'),'en'))
        self.assertNotEqual(key,lexical_identity(dict(word,sense_key='river'),'en'))
        self.assertEqual(lexical_identity({'vocab_body':'café'},'fr'),lexical_identity({'vocab_body':'cafe\u0301'},'fr'))
        self.assertNotEqual(lexical_identity({'vocab_body':'Laut'},'de'),lexical_identity({'vocab_body':'laut'},'de'))

    def test_semantic_audit_fails_closed_and_keeps_approved_mapping(self):
        tree=ast.parse(Path('backend/assistants/main_assistant_knowledge_detection.py').read_text(encoding='utf-8'))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MainAssistant')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_review_analysis_lexical_contexts')
        scope={};exec(compile(ast.Module(body=[method],type_ignores=[]),'<actual context audit>','exec'),scope)
        run=scope['_review_analysis_lexical_contexts']
        key='1:1:0'
        for response,keep in [({'decisions':[{'id':key,'keep':True}]},True),
            ({'decisions':[{'id':key,'keep':False}]},False),({'decisions':[]},False),
            ({'decisions':[{'id':key,'keep':True},{'id':key,'keep':True}]},False),({},False)]:
            example=dict(sentence_id=1,sentence_body='Er nahm es an.',context_explanation='Separated past form',context_reason='form_mapping',context_evidence=['nahm','an'])
            article={'vocab_knowledge_points':[dict(vocab_id=1,vocab_body='annehmen',explanation='To accept',examples=[example])]}
            assistant=SimpleNamespace(_text_lexical_context_reviewer=SimpleNamespace(run=lambda **kwargs:response),_user_id=None,_db_session=None)
            run(assistant,article,[])
            self.assertEqual(bool(example['context_explanation']),keep)
            if keep:self.assertTrue(example['context_quality_checked'])
        self.assertIsNone(normalize_context(dict(context_reason='form_mapping',context_explanation='A note',context_evidence=['nahm']), 'To accept','Er nahm es an.',require_reviewed=True)['context_explanation'])

    def test_real_paragraph_postprocessing(self):
        # Execute the actual selector/anchor pipeline without constructing network clients.
        tree=ast.parse(Path('backend/assistants/main_assistant_knowledge_detection.py').read_text(encoding='utf-8'))
        names={'_paragraph_knowledge_budget','_map_exact_anchors_to_tokens'}
        parts=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MainAssistant')
        cls.body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in {'_analyze_text_paragraph','_fill_analysis_grammar_examples','_review_analysis_lexical_contexts'}]
        parts.append(cls)
        scope=dict(re=re,Any=Any,Dict=Dict,List=List,Optional=Optional,explanation_language_contract=explanation_language_contract,normalize_lexical_item=normalize_lexical_item,
                   normalize_context=normalize_context,serialize_analysis_offsets=serialize_analysis_offsets,
                   normalize_title_segments=normalize_title_segments)
        exec(compile(ast.Module(body=parts,type_ignores=[]),'<real paragraph pipeline>','exec'),scope)
        for text,language,word in [('🙂 Es ist nicht unbedingt nötig.','de','unbedingt'),('🙂这件事不管怎样都要完成。','zh','不管怎样')]:
            tokens=split_tokens(text,is_non_whitespace=language=='zh')
            for i,token in enumerate(tokens,1):token['sentence_token_id']=i
            article={'sentences':[{'sentence_id':1,'sentence_body':text,'tokens':tokens}], '_offset_source':text}
            item=dict(kind='vocab',vocab_body=word,lexical_type='word' if language=='de' else 'expression',
                selection_basis='lexical_unit' if language=='de' else 'fixed_expression',explanation='General meaning',
                examples=[dict(sentence_id=1,anchors=[{'anchor_text':word}],context_reason='usage_difference',
                               context_explanation='A contextual nuance',context_evidence=[word])])
            dirty=dict(item,vocab_body='free combination',selection_basis='free_combination')
            assistant=scope['MainAssistant'].__new__(scope['MainAssistant'])
            assistant._text_paragraph_analyzer=SimpleNamespace(run=lambda **kw:{'knowledge_points':[item,dirty]})
            assistant._text_lexical_context_reviewer=SimpleNamespace(run=lambda candidates, **kw: {'decisions':[{'id':c['id'],'keep':True} for c in candidates]})
            assistant._user_id=None;assistant._db_session=None
            result=assistant._analyze_text_paragraph(article,text,language,'English','B1')
            self.assertEqual(len(result['vocab_knowledge_points']),1)
            point=result['vocab_knowledge_points'][0];example=point['examples'][0]
            self.assertEqual(point['lexical_type'],item['lexical_type'])
            self.assertTrue(example['context_explanation'])
            anchor=example['anchors'][0]
            encoded=text.encode('utf-16-le')
            self.assertEqual(encoded[anchor['char_start']*2:anchor['char_end']*2].decode('utf-16-le'),word)
            self.assertEqual(result['offset_encoding'],'utf-16')
            before=copy.deepcopy(result);self.assertEqual(serialize_analysis_offsets(result),before)


if __name__=='__main__':unittest.main()
