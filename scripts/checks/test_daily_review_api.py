"""HTTP contract/transaction checks; isolated SQLite, no external services."""
from datetime import timedelta
from types import SimpleNamespace
import unittest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from backend.api.daily_review_routes import router
from backend.api.db_deps import get_db_session
from backend.api.auth_routes import get_current_user, router as auth_router
from backend.api.reading_routes import router as reading_router
from database_system.business_logic.models import (
    Base, User, OriginalText, ReadingArticle, ReadingAnalysis, ArticleKnowledgePoint,
    UserKnowledgeState, ReviewSession, ReviewEvent,
    UserReadingStudy,
)
from backend.api.reading_routes import save_result
from backend.services.review_scheduler import utc


class DailyReviewAPITest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        event.listen(self.engine, 'connect', lambda conn, _: conn.execute('PRAGMA foreign_keys=ON'))
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, autoflush=False)
        with self.factory() as db:
            user = User(email='api@test.local', password_hash='test', content_language='en', languages_list=['en'])
            other = User(email='other@test.local', password_hash='test')
            db.add_all([user, other]); db.flush()
            self.uid, self.oid = user.user_id, other.user_id
            article = OriginalText(user_id=self.uid, text_title='Test', language='en')
            db.add(article); db.flush()
            self.tid = article.text_id
            db.add(ReadingArticle(text_id=self.tid, raw_text='A word.', level='B1', visibility='private')); db.flush()
            run = ReadingAnalysis(text_id=self.tid, user_id=self.uid, request_key='api')
            db.add(run); db.flush()
            save_result(db, run, {'sentences': [{'sentence_id': 1, 'sentence_body': 'A word.'}],
                'vocab_knowledge_points': [{'vocab_id': 1, 'vocab_body': 'word', 'explanation': 'A lexical unit', 'examples': [{'sentence_id': 1}]}]})
            self.pid = db.query(ArticleKnowledgePoint.id).scalar()
        self.account = self.uid
        def database():
            with self.factory() as session:
                try:
                    yield session
                    session.commit()
                except Exception:
                    session.rollback()
                    raise
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.include_router(reading_router)
        self.app.include_router(auth_router)
        self.app.dependency_overrides[get_db_session] = database
        def current_account(session=Depends(get_db_session)):
            return session.get(User, self.account)
        self.app.dependency_overrides[get_current_user] = current_account
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def expose_due(self):
        response = self.client.post(f'/api/v2/german-reading/articles/{self.tid}/exposures',
            json={'sentence_id': 1, 'knowledge_point_ids': [self.pid]})
        self.assertEqual(response.status_code, 200, response.text)
        with self.factory() as db:
            state = db.query(UserKnowledgeState).one()
            state.next_review_at = utc() - timedelta(seconds=1)
            db.commit()

    def test_http_lifecycle_validation_history_and_dashboard_readonly(self):
        self.assertEqual(self.client.get('/api/dashboard').json()['daily_review']['total_due'], 0)
        self.expose_due()
        info = self.client.get('/api/review/daily/summary').json()
        self.assertEqual(info['selected_count'], 1)
        start = self.client.post('/api/review/daily/sessions', json={})
        self.assertEqual(start.status_code, 200, start.text)
        row = start.json()['session']
        path = f"/api/review/daily/sessions/{row['id']}"
        item_path = path + f"/items/{row['current_item']['id']}"
        self.assertNotIn('answer', row['current_item']['question'])
        self.assertEqual(self.client.post(item_path + '/answer', json={'rating': 'easy'}).status_code, 422)
        self.assertEqual(self.client.post(item_path + '/answer', json={'rating': 'remembered'}).status_code, 409)
        self.assertEqual(self.client.post(path + '/complete').status_code, 409)
        self.assertEqual(self.client.post(item_path + '/reveal').status_code, 200)
        result = self.client.post(item_path + '/answer', json={'rating': 'remembered'})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['session']['status'], 'completed')
        entity = result.json()['event']['knowledge_entity_id']
        again = self.client.post(item_path + '/answer', json={'rating': 'remembered'})
        self.assertTrue(again.json()['idempotent'])
        complete = self.client.post(path + '/complete').json()
        self.assertEqual(complete['summary']['total_due'], 0)
        history = self.client.get(f'/api/review/knowledge/{entity}').json()
        self.assertEqual(len(history['history']), 1)
        self.assertEqual(history['knowledge_state']['interval_days'], 3)
        with self.factory() as db:
            self.assertEqual(db.query(ReviewSession).count(), 1)
            self.assertEqual(db.query(ReviewEvent).count(), 1)
        self.client.get('/api/dashboard')
        with self.factory() as db:
            self.assertEqual(db.query(ReviewSession).count(), 1, 'Dashboard never starts another session')
        self.assertEqual(self.client.post('/api/review/daily/sessions', json={'mode': 'random'}).json()['session']['mode'], 'random')

    def test_ownership_and_invalid_exposure_roll_back(self):
        bad = self.client.post(f'/api/v2/german-reading/articles/{self.tid}/exposures',
            json={'sentence_id': 99, 'knowledge_point_ids': [self.pid]})
        self.assertEqual(bad.status_code, 422)
        with self.factory() as db:
            self.assertEqual(db.query(UserKnowledgeState).count(), 0)
        self.expose_due()
        row = self.client.post('/api/review/daily/sessions', json={}).json()['session']
        self.account = self.oid
        self.assertEqual(self.client.get(f"/api/review/daily/sessions/{row['id']}").status_code, 404)
        self.assertEqual(self.client.get(f"/api/review/knowledge/{row['current_item']['knowledge_entity_id']}").status_code, 404)
        self.assertEqual(self.client.post(f'/api/v2/german-reading/articles/{self.tid}/exposures',
            json={'sentence_id': 1, 'knowledge_point_ids': [self.pid]}).status_code, 404)
        self.assertEqual(self.client.get('/api/review/daily/summary').json()['total_due'], 0)

    def test_dashboard_returns_real_article_stages_and_empty_explore(self):
        before = self.client.get('/api/dashboard').json()
        self.assertEqual(before['continue_articles'], [])
        self.assertEqual(len(before['uploaded_unread_articles']), 1)
        with self.factory() as db:
            db.add(UserReadingStudy(user_id=self.uid, text_id=self.tid, status='in_progress',
                                    checkpoint={'view': 'readingView'}))
            db.commit()
        data = self.client.get('/api/dashboard?content_language=English').json()
        self.assertEqual(data['continue_articles'][0]['stage'], 'Reading')
        self.assertEqual(data['continue_articles'][0]['word_count'], 2)
        self.assertEqual(data['continue_articles'][0]['text_id'], self.tid)
        self.assertEqual(data['uploaded_unread_articles'], [])
        self.assertEqual(data['recommended_articles'], [])
        with self.factory() as db:
            self.assertEqual(db.query(UserKnowledgeState).count(), 0)
            self.assertEqual(db.query(ReviewSession).count(), 0)
        filtered = self.client.get('/api/dashboard?content_language=de').json()
        self.assertEqual(filtered['continue_articles'], [])

    def test_language_filters_before_pagination_and_preferences_survive_reload(self):
        with self.factory() as db:
            article = OriginalText(user_id=self.uid, text_title='Deutsch', language='德文')
            db.add(article); db.flush()
            tid = article.text_id
            db.add(ReadingArticle(text_id=tid, raw_text='Ein Wort.', level='B1', visibility='private')); db.flush()
            run = ReadingAnalysis(text_id=tid, user_id=self.uid, request_key='de-fixture')
            db.add(run); db.flush()
            save_result(db, run, {'content_language': 'de', 'sentences': [{'sentence_id': 1, 'sentence_body': 'Ein Wort.'}],
                'vocab_knowledge_points': [{'vocab_id': 1, 'vocab_body': 'Wort', 'examples': [{'sentence_id': 1}]}]})
            db.commit()
        path = '/api/v2/german-reading'
        self.assertEqual(self.client.get(path+'/articles?content_language=de&limit=1').json()['articles'][0]['text_id'], tid)
        self.assertEqual(self.client.get(path+'/articles?content_language=en&limit=1').json()['articles'][0]['text_id'], self.tid)
        self.assertEqual(len(self.client.get(path+'/knowledge-points?content_language=de').json()['knowledge_points']), 1)
        self.assertEqual(len(self.client.get(path+'/knowledge-points?content_language=en').json()['knowledge_points']), 1)
        self.assertEqual(self.client.get(path+'/articles?content_language=all').status_code, 422)
        self.assertEqual(self.client.post('/api/review/daily/sessions', json={'content_language':'unsupported'}).status_code, 422)
        update = self.client.patch('/api/auth/preferences', json={
            'destination':'analyze-text', 'content_language':'German', 'languages_list':['en', 'de', 'de']})
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(update.json()['data']['languages_list'], ['en','de'])
        self.assertEqual(self.client.get(path+'/articles').json()['articles'][0]['text_id'], tid)
        with self.factory() as db:
            self.assertEqual(db.query(OriginalText).count(), 2, 'Preference updates must not seed legacy articles')
        bad = self.client.patch('/api/auth/preferences', json={'destination':'analyze-text', 'languages_list':[]})
        self.assertEqual(bad.status_code, 422)
        # Removing a language from the menu leaves its content accessible when re-added.
        removed = self.client.patch('/api/auth/preferences', json={
            'destination':'analyze-text', 'content_language':'de', 'languages_list':['de']})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(len(self.client.get(path+'/articles?content_language=en').json()['articles']), 1)
        self.expose_due()
        self.assertEqual(self.client.get('/api/dashboard?content_language=de').json()['daily_review']['total_due'], 0)
        self.assertEqual(self.client.get('/api/dashboard?content_language=en').json()['daily_review']['total_due'], 1)


if __name__ == '__main__':
    unittest.main()
