"""Language scoping, independent review sessions and non-destructive legacy migration."""
import unittest
from sqlalchemy import text, inspect
from fastapi import HTTPException
from scripts.checks import test_daily_review as fixtures
from backend.services import daily_review as review
from backend.services.learning_languages import normalize_language
from backend.services.review_language_migration import migrate_review_languages
from database_system.business_logic.models import ReviewSession, ReviewSessionItem, ReviewEvent, UserKnowledgeState
NOW = fixtures.NOW


class LearningLanguagesTest(unittest.TestCase):
    setUp = fixtures.DailyReviewTest.setUp
    tearDown = fixtures.DailyReviewTest.tearDown
    article = fixtures.DailyReviewTest.article
    expose = fixtures.DailyReviewTest.expose

    def start(self, language, mode='due'):
        result = review.start_session(self.db, self.uid, mode=mode, now=NOW, content_language=language)
        self.db.commit()
        return result['session']

    def test_independent_batches_resume_and_random_scope(self):
        _, de = self.article(count=2, language='de')
        _, fr = self.article(count=3, language='fr')
        self.expose(de + fr)
        self.assertEqual(review.summary(self.db, self.uid, NOW, 'German')['total_due'], 2)
        self.assertEqual(review.summary(self.db, self.uid, NOW, 'fr')['total_due'], 3)
        german, french = self.start('de'), self.start('fr')
        self.assertNotEqual(german['id'], french['id'])
        self.assertEqual(self.start('de')['id'], german['id'])
        self.assertEqual(self.start('fr')['id'], french['id'])
        for row in (german, french):
            snapshots = self.db.query(ReviewSessionItem).filter_by(session_id=row['id']).all()
            self.assertEqual({i.question_snapshot['source']['content_language'] for i in snapshots}, {row['content_language']})
        while german['current_item']:
            item = german['current_item']
            review.reveal(self.db, self.uid, german['id'], item['id'], NOW)
            german = review.answer(self.db, self.uid, german['id'], item['id'], 'remembered', NOW)['session']
            self.db.commit()
        self.assertEqual(review.complete(self.db, self.uid, german['id'], NOW)['summary']['total_due'], 0)
        self.assertTrue(review.summary(self.db, self.uid, NOW, 'de')['can_start_random'])
        random = self.start('de', 'random')
        self.assertEqual(random['content_language'], 'de')
        self.assertEqual(self.start('fr')['id'], french['id'], 'Other language stays resumable')

    def test_aliases_and_unsupported_language(self):
        for value in ['de', 'German', '德文', '德语', 'de-DE', 'de_DE']:
            self.assertEqual(normalize_language(value), 'de')
        self.assertEqual(normalize_language('Portuguese'), 'pt')
        with self.assertRaises(HTTPException):
            normalize_language('all')

    def test_mixed_legacy_session_preserves_answer_history_and_pending_items(self):
        _, de = self.article(language='de')
        _, fr = self.article(language='fr')
        self.expose(de + fr)
        german, french = self.start('de'), self.start('fr')
        item = german['current_item']
        review.reveal(self.db, self.uid, german['id'], item['id'], NOW)
        review.answer(self.db, self.uid, german['id'], item['id'], 'remembered', NOW)
        self.db.commit()
        event_id = self.db.query(ReviewEvent.id).scalar()
        before = [(s.knowledge_entity_id, s.next_review_at, s.review_count) for s in self.db.query(UserKnowledgeState)]
        original_id = german['id']
        self.db.close()
        with self.engine.begin() as conn:
            conn.execute(text('DROP INDEX uq_review_active_user_language'))
            conn.execute(text('UPDATE review_session_items SET session_id=:target, position=1 WHERE session_id=:source'),
                         {'target': original_id, 'source': french['id']})
            conn.execute(text('DELETE FROM review_sessions WHERE id=:source'), {'source': french['id']})
            conn.execute(text("UPDATE review_sessions SET total_count=2, status='in_progress', completed_at=NULL WHERE id=:id"), {'id': original_id})
            conn.execute(text('ALTER TABLE review_sessions DROP COLUMN content_language'))
            conn.execute(text("CREATE UNIQUE INDEX uq_review_active_user ON review_sessions (user_id) WHERE status='in_progress'"))
        self.assertEqual(migrate_review_languages(self.engine), 1)
        self.assertEqual(migrate_review_languages(self.engine), 0)
        self.db = self.factory()
        rows = {row.content_language: row for row in self.db.query(ReviewSession)}
        self.assertEqual(set(rows), {'de', 'fr'})
        self.assertEqual(rows['fr'].id, original_id, 'Old URL points to the unfinished language')
        self.assertEqual((rows['de'].total_count, rows['de'].completed_count, rows['de'].status), (1, 1, 'completed'))
        self.assertEqual((rows['fr'].total_count, rows['fr'].completed_count, rows['fr'].status), (1, 0, 'in_progress'))
        event = self.db.get(ReviewEvent, event_id)
        self.assertEqual(event.session_id, rows['de'].id)
        self.assertEqual(self.db.get(ReviewSessionItem, event.session_item_id).session_id, rows['de'].id)
        self.assertEqual(before, [(s.knowledge_entity_id, s.next_review_at, s.review_count) for s in self.db.query(UserKnowledgeState)])
        self.assertEqual(self.db.query(ReviewEvent).count(), 1)
        self.assertIn('uq_review_active_user_language', {i['name'] for i in inspect(self.engine).get_indexes('review_sessions')})


if __name__ == '__main__':
    unittest.main()
