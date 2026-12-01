import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from scripts.checks.test_reading_persistence import ReadingPersistenceTest, completed_without_io
from backend.api.reading_routes import analyze, AnalyzeRequest, save_result
from backend.services.reading_identity import acquire_article, article_content_hash, find_owned_article
from database_system.business_logic.models import (
    Base, User, ReadingArticle, ReadingAnalysis, ReadingArticleKey, UserReadingStudy, OriginalText, ArticleKnowledgePoint,
)


class ArticleIdentityTest(ReadingPersistenceTest):
    def test_new_request_and_title_reuse_existing_article_without_ai(self):
        save_result(self.db,self.run,self.result())
        result=completed_without_io(analyze(AnalyzeRequest(text='  Hallo  Welt.  ', title='A renamed article',request_key='new-request',content_language='German',level='A2'),self.a,self.db))
        self.assertEqual(result['text_id'],self.tid);self.assertTrue(result['reused_article'])
        self.assertEqual(result['title'],'Test');self.assertEqual(result['raw_text'],'Hallo Welt.')
        self.assertEqual(self.db.query(ReadingArticle).count(),1)
        self.assertEqual(self.db.query(ReadingArticleKey).count(),1)

    def test_processing_and_failed_attempts_keep_one_article_id(self):
        pending,claimed=acquire_article(self.db,self.a.user_id,'New text.','de','First','B1','first')
        self.assertTrue(claimed);pending_id=pending.id;tid=pending.text_id
        same,claimed=acquire_article(self.db,self.a.user_id,'New text.','de','Second','B1','second')
        self.assertFalse(claimed);self.assertEqual(same.text_id,tid)
        pending.status='failed';self.db.commit()
        retry,claimed=acquire_article(self.db,self.a.user_id,'New text.','de','Retry','A2','retry','line','Chinese')
        self.assertTrue(claimed);self.assertEqual(retry.id,pending_id);self.assertEqual(retry.text_id,tid)
        self.assertEqual(retry.request_key,'retry');self.assertEqual(retry.status,'processing')
        self.assertEqual(self.db.get(ReadingArticle,tid).level,'A2')
        self.assertEqual(retry.result_json['reading_mode'],'line')

    def test_owner_and_language_are_isolated(self):
        first,_=acquire_article(self.db,self.a.user_id,'Same text.','de','A','B1','de')
        other_language,_=acquire_article(self.db,self.a.user_id,'Same text.','en','B','B1','en')
        other_owner,_=acquire_article(self.db,self.b.user_id,'Same text.','de','C','B1','other')
        self.assertEqual(len({first.text_id,other_language.text_id,other_owner.text_id}),3)

    def test_legacy_copies_prefer_finished_state_without_deleting_records(self):
        save_result(self.db,self.run,self.result())
        text=OriginalText(user_id=self.a.user_id,text_title='Finished copy',language='de')
        self.db.add(text);self.db.flush();self.db.add(ReadingArticle(text_id=text.text_id,raw_text='Hallo Welt.',level='B1',visibility='private'));self.db.flush()
        run=ReadingAnalysis(text_id=text.text_id,user_id=self.a.user_id,request_key='legacy-copy')
        self.db.add(run);self.db.flush();save_result(self.db,run,self.result())
        self.db.add(UserReadingStudy(user_id=self.a.user_id,text_id=text.text_id,status='completed'));self.db.commit()
        result=completed_without_io(analyze(AnalyzeRequest(text='Hallo Welt.',request_key='third'),self.a,self.db))
        self.assertEqual(result['text_id'],text.text_id);self.assertEqual(result['study_state']['status'],'completed')
        self.assertEqual(self.db.query(ReadingArticle).count(),2)

    def test_failed_model_retry_does_not_create_another_article(self):
        calls=[]
        template=self.result()
        class FakeAssistant:
            def set_user_context(self,**kwargs):pass
            def analyze_text(self,raw,*args,**kwargs):
                calls.append(raw)
                if len(calls)==1:raise RuntimeError('Synthetic model failure')
                result=deepcopy(template);result['sentences'][0]['sentence_body']=raw;return result
        module=SimpleNamespace(MainAssistant=FakeAssistant)
        with patch.dict('sys.modules',{'backend.assistants.main_assistant_knowledge_detection':module}):
            with self.assertRaises(HTTPException):
                asyncio.run(analyze(AnalyzeRequest(text='Retry source.',request_key='fail'),self.a,self.db))
            failed=self.db.query(ReadingAnalysis).filter_by(request_key='fail').one();tid=failed.text_id
            result=asyncio.run(analyze(AnalyzeRequest(text='Retry source.',request_key='retry'),self.a,self.db))
        self.assertEqual(result['text_id'],tid)
        self.assertEqual(self.db.query(ReadingArticle).count(),2)  # Includes setUp's unrelated article.
        self.assertEqual(self.db.query(ArticleKnowledgePoint).count(),1)


class ArticleIdentityNormalizationTest(unittest.TestCase):
    def test_conservative_cross_language_normalization(self):
        self.assertEqual(article_content_hash('  Café  am Fluss.\r\nHeute.  ','German'),article_content_hash('Cafe\u0301 am Fluss.\nHeute.','de'))
        self.assertNotEqual(article_content_hash('Gift.','de'),article_content_hash('gift.','de'))
        self.assertNotEqual(article_content_hash('A.\nB.','en'),article_content_hash('A. B.','en'))
        self.assertNotEqual(article_content_hash('Same.','en'),article_content_hash('Same.','de'))

    def test_two_concurrent_database_claims_create_only_one_article(self):
        with tempfile.TemporaryDirectory() as folder:
            engine=create_engine('sqlite:///'+str(Path(folder)/'articles.db'),connect_args={'timeout':15})
            Base.metadata.create_all(engine);Session=sessionmaker(bind=engine)
            with Session() as session:
                user=User(password_hash='test');session.add(user);session.commit();uid=user.user_id
            barrier=threading.Barrier(2);seen=threading.local()
            def synchronized_find(*args):
                result=find_owned_article(*args)
                if not getattr(seen,'first',False):seen.first=True;barrier.wait(timeout=10)
                return result
            def submit(index):
                with Session() as session:
                    run,claimed=acquire_article(session,uid,'Concurrent source.','de',f'Title {index}','B1',f'request-{index}')
                    return run.text_id,claimed
            try:
                with patch('backend.services.reading_identity.find_owned_article',side_effect=synchronized_find):
                    with ThreadPoolExecutor(max_workers=2) as executor:
                        results=list(executor.map(submit,[1,2]))
                self.assertEqual(results[0][0],results[1][0]);self.assertEqual(sum(claimed for _,claimed in results),1)
                with Session() as session:
                    self.assertEqual(session.query(ReadingArticle).count(),1)
                    self.assertEqual(session.query(ReadingArticleKey).count(),1)
            finally:engine.dispose()
