import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from tempfile import TemporaryDirectory
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from scripts.checks import test_reading_persistence as fixtures
from backend.api.reading_routes import save_result
from backend.services.reading_identity import acquire_article
from backend.services.reading_upload_limit import quota_snapshot, finish_upload, daily_window, utc_now
from database_system.business_logic.models import Base, User, ReadingUploadDay, ReadingAnalysis, ReadingArticle


class ReadingUploadLimitTest(unittest.TestCase):
    setUp = fixtures.ReadingPersistenceTest.setUp
    tearDown = fixtures.ReadingPersistenceTest.tearDown

    def claim(self, raw='First article.', key='first', language='de', user_id=None):
        return acquire_article(self.db, user_id or self.a.user_id, raw, language, 'Title', 'B1', key, enforce_daily_limit=True)

    def complete(self, run, raw='First article.'):
        save_result(self.db, run, dict(sentences=[dict(sentence_id=1, sentence_body=raw)],
                                      vocab_knowledge_points=[], grammar_knowledge_points=[]))

    def test_one_per_account_across_languages_but_reuse_and_reading_remain_available(self):
        run, claimed = self.claim()
        self.assertTrue(claimed)
        self.assertEqual(quota_snapshot(self.db, self.a.user_id)['status'], 'processing')
        self.complete(run)
        with self.assertRaises(HTTPException) as error:
            self.claim('French article.', 'second', 'fr')
        self.assertEqual(error.exception.status_code, 429)
        self.db.rollback()
        reused, claimed = self.claim(key='same-source-new-request')
        self.assertFalse(claimed)
        self.assertEqual(reused.id, run.id)
        self.assertEqual(quota_snapshot(self.db, self.a.user_id)['remaining'], 0)
        self.assertTrue(self.claim(user_id=self.b.user_id)[1], 'Another account has its own slot')

    def test_failure_releases_slot_and_old_attempt_cannot_release_new_attempt(self):
        run, _ = self.claim()
        old_id, old_key = run.id, run.request_key
        run.status='failed';finish_upload(self.db, run, False);self.db.commit()
        self.assertEqual(quota_snapshot(self.db, self.a.user_id)['remaining'], 1)
        retry, claimed = self.claim(key='retry')
        self.assertTrue(claimed);self.assertEqual(retry.id, old_id)
        finish_upload(self.db, SimpleNamespace(id=old_id, request_key=old_key), False)
        self.db.commit()
        self.assertEqual(quota_snapshot(self.db, self.a.user_id)['status'], 'processing')
        self.complete(retry)
        self.assertEqual(quota_snapshot(self.db, self.a.user_id)['status'], 'completed')

    def test_expired_pending_slot_fences_the_old_worker(self):
        run, _ = self.claim()
        old_id, old_key = run.id, run.request_key
        slot=self.db.query(ReadingUploadDay).one()
        slot.updated_at=datetime.now(timezone.utc)-timedelta(minutes=16)
        self.db.commit()
        second, claimed=self.claim('Second article.', 'second')
        self.assertTrue(claimed)
        self.assertEqual(self.db.get(ReadingAnalysis,old_id).status, 'failed')
        finish_upload(self.db, SimpleNamespace(id=old_id,request_key=old_key), True)
        self.db.commit()
        self.assertEqual(self.db.query(ReadingUploadDay).one().analysis_id, second.id)
        self.assertEqual(self.db.query(ReadingUploadDay).one().status, 'processing')

    def test_midnight_beijing_reset_and_success_survives_article_deletion(self):
        real_utc_now=utc_now
        before=datetime(2026,12,1,15,59,tzinfo=timezone.utc)
        after=before+timedelta(minutes=1)
        self.assertEqual(daily_window(before), ('2026-12-01','2026-12-01T16:00:00Z'))
        with patch('backend.services.reading_upload_limit.utc_now', side_effect=lambda now=None:real_utc_now(now or before)):
            run,_=self.claim();self.complete(run)
            self.db.query(ReadingUploadDay).one().analysis_id=None;self.db.commit()
            self.assertEqual(quota_snapshot(self.db,self.a.user_id)['remaining'],0)
        with patch('backend.services.reading_upload_limit.utc_now', side_effect=lambda now=None:real_utc_now(now or after)):
            self.assertTrue(self.claim('Next day article.','tomorrow')[1])
            self.assertEqual(self.db.query(ReadingUploadDay).count(),2)

    def test_simultaneous_different_articles_only_claim_one_slot(self):
        with TemporaryDirectory() as folder:
            engine=create_engine('sqlite:///'+str(Path(folder)/'quota.db'),connect_args={'timeout':15})
            Base.metadata.create_all(engine);factory=sessionmaker(bind=engine)
            with factory() as db:
                account=User(password_hash='test');db.add(account);db.commit();uid=account.user_id
            barrier=Barrier(2)
            def submit(index):
                with factory() as db:
                    barrier.wait(timeout=10)
                    try:
                        acquire_article(db,uid,f'Article {index}.','de','Title','B1',str(index),enforce_daily_limit=True)
                        return 200
                    except HTTPException as error:
                        db.rollback();return error.status_code
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    self.assertEqual(sorted(pool.map(submit,range(2))),[200,429])
                with factory() as db:
                    self.assertEqual(db.query(ReadingUploadDay).count(),1)
                    self.assertEqual(db.query(ReadingArticle).count(),1)
            finally:
                engine.dispose()


if __name__=='__main__':
    unittest.main()
