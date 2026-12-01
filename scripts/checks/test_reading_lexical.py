from copy import deepcopy
from scripts.checks.test_reading_persistence import ReadingPersistenceTest
from backend.api.reading_routes import save_result, article_result, progress, ProgressRequest, knowledge_points
from database_system.business_logic.models import OriginalText, ReadingArticle, ReadingAnalysis, ArticleKnowledgePoint, UserKnowledgeProgress


class ReadingLexicalTest(ReadingPersistenceTest):
    def test_source_sentences_are_scoped_by_article_even_with_equal_titles_and_sentence_ids(self):
        texts=['Wir schlendern durch die Stadt.', 'Am Fluss schlendern wir langsam.']
        runs=[self.run,self.other_article(self.a)]
        for run,body in zip(runs,texts):
            self.db.get(ReadingArticle,run.text_id).raw_text=body
            self.db.get(OriginalText,run.text_id).text_title='German reading'
            data=self.lexical_result();data['sentences'][0]['sentence_body']=body
            data['vocab_knowledge_points'][0].update(vocab_body='schlendern',canonical_form='schlendern',part_of_speech='VERB')
            save_result(self.db,run,data)
        catalog=knowledge_points(user=self.a,session=self.db)['knowledge_points']
        self.assertEqual(len(catalog),1)
        by_id={source['text_id']:source for source in catalog[0]['sources']}
        for run,body in zip(runs,texts):
            source=by_id[run.text_id]
            self.assertEqual(source['title'],'German reading')
            self.assertEqual(source['preview'],body)
            self.assertEqual(source['examples'][0]['sentence_body'],body)
            self.assertEqual(source['examples'][0]['text_id'],run.text_id)
        # A stale body must be replaced by this article's sentence; its old note
        # was audited against a different sentence and must not be reused.
        point=self.db.query(ArticleKnowledgePoint).filter_by(text_id=runs[1].text_id).one()
        payload=deepcopy(point.payload)
        payload['examples'][0].update(sentence_body=texts[0],context_explanation='An old note',context_reason='usage_difference',context_quality_checked=True,context_evidence=['schlendern'])
        point.payload=payload;self.db.commit()
        source=next(s for s in knowledge_points(user=self.a,session=self.db)['knowledge_points'][0]['sources'] if s['text_id']==runs[1].text_id)
        self.assertEqual(source['examples'][0]['sentence_body'],texts[1])
        self.assertIsNone(source['examples'][0]['context_explanation'])
        # Unresolvable IDs cannot borrow a cached sentence from another article.
        payload=deepcopy(point.payload);payload['examples'][0]['sentence_id']=999
        point.payload=payload;self.db.commit()
        source=next(s for s in knowledge_points(user=self.a,session=self.db)['knowledge_points'][0]['sources'] if s['text_id']==runs[1].text_id)
        self.assertEqual(source['examples'],[])

    def lexical_result(self,language='de',sense=None):
        data=self.result();data['content_language']=language
        p=data['vocab_knowledge_points'][0]
        p.update(vocab_body='unbedingt',canonical_form='unbedingt',lexical_type='word',selection_basis='lexical_unit',part_of_speech='ADV',sense_key=sense)
        return data

    def other_article(self,user,language='de'):
        text=OriginalText(user_id=user.user_id,text_title='Another article',language=language)
        self.db.add(text);self.db.flush()
        self.db.add(ReadingArticle(text_id=text.text_id,visibility='private',raw_text='Hallo Welt.',level='B1'));self.db.flush()
        run=ReadingAnalysis(text_id=text.text_id,user_id=user.user_id,request_key='other:'+str(text.text_id))
        self.db.add(run);self.db.commit();return run

    def test_cross_article_identity_progress_and_privacy(self):
        save_result(self.db,self.run,self.lexical_result())
        original=self.db.query(ArticleKnowledgePoint).one()
        progress(original.id,ProgressRequest(status='mastered'),self.a,self.db)
        second=self.other_article(self.a);save_result(self.db,second,self.lexical_result())
        foreign=self.other_article(self.b);save_result(self.db,foreign,self.lexical_result())
        catalog=knowledge_points(user=self.a,session=self.db)['knowledge_points']
        self.assertEqual(len(catalog),1);self.assertEqual(len(catalog[0]['sources']),2)
        self.assertEqual(catalog[0]['status'],'mastered')
        self.assertEqual(article_result(self.db,second,self.a.user_id)['vocab_knowledge_points'][0]['learn_status'],'mastered')
        self.assertEqual(article_result(self.db,foreign,self.b.user_id)['vocab_knowledge_points'][0]['learn_status'],'not_mastered')
        result=progress(catalog[0]['id'],ProgressRequest(status='learning'),self.a,self.db)
        self.assertEqual(len(result['knowledge_point_ids']),2)
        self.assertEqual(article_result(self.db,self.run,self.a.user_id)['vocab_knowledge_points'][0]['learn_status'],'learning')
        self.assertEqual(self.db.query(ArticleKnowledgePoint).count(),3,'No occurrence IDs or article data are deleted')

    def test_language_and_sense_are_not_collapsed(self):
        save_result(self.db,self.run,self.lexical_result())
        second=self.other_article(self.a,'en');save_result(self.db,second,self.lexical_result('en'))
        third=self.other_article(self.a);save_result(self.db,third,self.lexical_result('de','different-sense'))
        self.assertEqual(len(knowledge_points(user=self.a,session=self.db,content_language='de')['knowledge_points']),2)
        self.assertEqual(len(knowledge_points(user=self.a,session=self.db,content_language='en')['knowledge_points']),1)
        self.assertEqual(self.db.query(ArticleKnowledgePoint).count(),3)

    def test_legacy_identity_can_match_only_one_unambiguous_typed_entry(self):
        old=self.result();old['vocab_knowledge_points'][0]['vocab_body']='unbedingt'
        save_result(self.db,self.run,old)
        original=self.db.query(ArticleKnowledgePoint).one()
        progress(original.id,ProgressRequest(status='mastered'),self.a,self.db)
        typed=self.other_article(self.a);save_result(self.db,typed,self.lexical_result())
        self.assertEqual(len(knowledge_points(user=self.a,session=self.db)['knowledge_points']),1)
        self.assertEqual(article_result(self.db,typed,self.a.user_id)['vocab_knowledge_points'][0]['learn_status'],'mastered')
        competing=self.other_article(self.a);save_result(self.db,competing,self.lexical_result(sense='specific-sense'))
        self.assertEqual(len(knowledge_points(user=self.a,session=self.db)['knowledge_points']),3,'Ambiguous historical headword must not be assigned a sense by guessing')
