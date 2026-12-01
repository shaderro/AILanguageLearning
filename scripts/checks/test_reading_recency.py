from datetime import datetime, timedelta
from fastapi import HTTPException
from scripts.checks.test_reading_persistence import ReadingPersistenceTest
from backend.api.reading_routes import open_article, articles, save_result
from database_system.business_logic.models import OriginalText, ReadingArticle, ReadingAnalysis, UserArticleAccess


class ReadingRecencyTest(ReadingPersistenceTest):
    def test_reopen_reorders_before_pagination_and_is_account_scoped(self):
        save_result(self.db, self.run, self.result())
        other = OriginalText(user_id=self.a.user_id, text_title='Newer', language='de', created_at=datetime.now()+timedelta(days=1))
        self.db.add(other); self.db.flush()
        self.db.add(ReadingArticle(text_id=other.text_id, visibility='public', raw_text='Hallo.', level='B1'))
        self.db.flush()
        self.db.add(ReadingAnalysis(text_id=other.text_id, user_id=self.a.user_id, request_key='other', status='completed'))
        self.db.commit()
        first = open_article(self.tid, self.a, self.db)
        self.assertEqual(articles(0, 1, self.a, self.db)['articles'][0]['text_id'], self.tid)
        open_article(other.text_id, self.a, self.db)
        self.assertEqual(articles(0, 1, self.a, self.db)['articles'][0]['text_id'], other.text_id)
        again = open_article(self.tid, self.a, self.db)
        self.assertGreater(again['last_opened_at'], first['last_opened_at'])
        self.assertEqual(self.db.query(UserArticleAccess).filter_by(text_id=self.tid).count(), 1)
        self.assertEqual(articles(0, 1, self.a, self.db)['articles'][0]['text_id'], self.tid)
        self.assertIsNone(articles(0, 1, self.b, self.db)['articles'][0]['last_opened_at'])
        with self.assertRaises(HTTPException):
            open_article(self.tid, self.b, self.db)
