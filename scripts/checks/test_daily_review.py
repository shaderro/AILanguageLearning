"""Run: python -m unittest scripts.checks.test_daily_review (no AI/network)."""
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateIndex
from sqlalchemy.dialects import postgresql

from database_system.business_logic.models import (
    Base, User, OriginalText, ReadingArticle, ReadingAnalysis, ArticleKnowledgePoint,
    KnowledgeEntity, KnowledgePointEntity, KnowledgeOccurrence, UserKnowledgeState,
    ReviewSession, ReviewSessionItem, ReviewEvent, ReadingQuestionSet, ReadingQuestion,
)
from backend.api.reading_routes import save_result
from backend.services.review_scheduler import schedule, utc, iso
from backend.services.review_entities import expose_point, lock_user, backfill_entities
from backend.services import daily_review as review

NOW = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)


class SchedulerTest(unittest.TestCase):
    def test_every_state_and_rating(self):
        expected = {
            ('new', 'forgot'): ('learning', 1, 0, 3),
            ('learning', 'forgot'): ('learning', 1, 0, 3),
            ('review', 'forgot'): ('relearning', 1, 0, 3),
            ('relearning', 'forgot'): ('relearning', 1, 0, 3),
            ('new', 'difficult'): ('learning', 2, 2, 2),
            ('learning', 'difficult'): ('review', 8, 2, 2),
            ('review', 'difficult'): ('review', 6, 2, 2),
            ('relearning', 'difficult'): ('learning', 8, 2, 2),
            ('new', 'remembered'): ('learning', 3, 2, 2),
            ('learning', 'remembered'): ('review', 10, 2, 2),
            ('review', 'remembered'): ('review', 10, 2, 2),
            ('relearning', 'remembered'): ('learning', 10, 2, 2),
        }
        for (state, rating), result in expected.items():
            with self.subTest(state=state, rating=rating):
                actual = schedule(state, 5, 1, 2, rating, NOW)
                self.assertEqual((actual.review_state, actual.interval_days,
                                  actual.consecutive_successes, actual.lapse_count), result)
                self.assertEqual(actual.next_review_at, NOW + timedelta(days=result[1]))

    def test_recovery_success_promotion_cap_minima_and_rounding(self):
        first = schedule('new', 1, 0, 0, 'remembered', NOW)
        second = schedule(first.review_state, first.interval_days, first.consecutive_successes, 0, 'difficult', NOW)
        self.assertEqual((first.review_state, second.review_state, second.interval_days), ('learning', 'review', 5))
        self.assertEqual(schedule('review', 89, 5, 0, 'remembered', NOW).interval_days, 90)
        self.assertEqual(schedule('review', 1, 0, 0, 'remembered', NOW).interval_days, 3)
        self.assertEqual(schedule('learning', 1, 0, 0, 'difficult', NOW).interval_days, 2)
        self.assertEqual(schedule('review', 90, 5, 0, 'difficult', NOW).interval_days, 90)

    def test_utc_durations_do_not_follow_timezone_or_dst(self):
        local = NOW.astimezone(timezone(timedelta(hours=8)))
        a = schedule('new', 1, 0, 0, 'forgot', local)
        b = schedule('new', 1, 0, 0, 'forgot', NOW.replace(tzinfo=None))
        self.assertEqual(a.next_review_at, b.next_review_at)
        self.assertEqual(iso(a.next_review_at), '2026-12-01T06:00:00Z')

    def test_invalid_inputs(self):
        for state, interval, rating in [('mastered', 1, 'forgot'), ('new', 0, 'forgot'), ('new', 1, 'easy')]:
            with self.assertRaises(ValueError):
                schedule(state, interval, 0, 0, rating)


class DailyReviewTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        event.listen(self.engine, 'connect', lambda conn, _: conn.execute('PRAGMA foreign_keys=ON'))
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, autoflush=False)
        self.db = self.factory()
        self.user = User(email='review@test.local', password_hash='test')
        self.other = User(email='other@test.local', password_hash='test')
        self.db.add_all([self.user, self.other])
        self.db.commit()
        self.uid, self.oid = self.user.user_id, self.other.user_id

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def article(self, count=1, owner=None, prefix='word', language='de', grammar=False, sense=None, public=False):
        raw = ' '.join(f'{prefix}{i} appears here.' for i in range(count))
        article = OriginalText(user_id=owner or self.uid, text_title='Article', language=language)
        self.db.add(article)
        self.db.flush()
        self.db.add(ReadingArticle(text_id=article.text_id, raw_text=raw, level='B1', visibility='public' if public else 'private'))
        self.db.flush()
        run = ReadingAnalysis(text_id=article.text_id, user_id=owner or self.uid, request_key=f'article:{article.text_id}')
        self.db.add(run)
        self.db.flush()
        points = []
        for i in range(count):
            point = {'rule_id' if grammar else 'vocab_id': i + 1,
                     'display_name' if grammar else 'vocab_body': f'{prefix}{i}',
                     'explanation': f'Definition {prefix}{i}', 'examples': [{'sentence_id': i + 1}]}
            if grammar:
                point.update(canonical_category='clause', canonical_subtype=f'pattern_{i}')
            else:
                point.update(lexical_type='word', selection_basis='lexical_unit', canonical_form=f'{prefix}{i}', part_of_speech='NOUN', sense_key=sense)
            points.append(point)
        data = {'content_language': language, 'sentences': [dict(sentence_id=i + 1,
                    sentence_body=f'{prefix}{i} appears here.') for i in range(count)],
                'grammar_knowledge_points' if grammar else 'vocab_knowledge_points': points}
        save_result(self.db, run, data)
        return run, self.db.query(ArticleKnowledgePoint).filter_by(text_id=article.text_id).order_by(ArticleKnowledgePoint.id).all()

    def expose(self, points, user=None, now=None):
        user = user or self.uid
        lock_user(self.db, user)
        states = [expose_point(self.db, user, point, point.payload['examples'][0]['sentence_id'], now or NOW - timedelta(days=2)) for point in points]
        self.db.commit()
        return states

    def start(self, mode='due', user=None):
        result = review.start_session(self.db, user or self.uid, mode, now=NOW)
        self.db.commit()
        return result['session']

    def answer_current(self, row, rating='remembered'):
        item = row['current_item']
        review.reveal(self.db, self.uid, row['id'], item['id'], NOW)
        result = review.answer(self.db, self.uid, row['id'], item['id'], rating, NOW)
        self.db.commit()
        return result['session']

    def test_background_extraction_never_enrolls_and_summary_is_readonly(self):
        self.article(12)
        info = review.summary(self.db, self.uid, NOW)
        self.assertEqual(info['total_due'], 0)
        self.assertFalse(info['can_start_random'])
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 0)
        self.assertEqual(self.db.query(ReviewSession).count(), 0)
        self.assertFalse(self.db.dirty)
        self.assertFalse(self.db.new)
        self.assertIsNone(self.start())

    def test_shared_entity_across_articles_but_not_languages_or_senses(self):
        _, a = self.article()
        _, b = self.article()
        self.expose(a)
        first = self.db.query(UserKnowledgeState).one().next_review_at
        self.expose(b, now=NOW)
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 1)
        self.assertEqual(self.db.query(UserKnowledgeState).one().next_review_at, first)
        _, c = self.article(language='fr')
        _, d = self.article(sense='second_sense')
        self.expose(c + d)
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 3)
        self.assertEqual(self.db.query(KnowledgeOccurrence).count(), 4)

    def test_grammar_uses_canonical_metadata_and_multilingual_titles(self):
        _, a = self.article(grammar=True, prefix='um')
        _, b = self.article(grammar=True, prefix='anders')
        self.expose(a + b)
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 1)
        entity = self.db.query(KnowledgeEntity).one()
        self.assertEqual(entity.identity, 'grammar:german::clause::pattern_0')
        _, ja = self.article(prefix='語', language='ja')
        self.expose(ja)
        self.assertEqual(review.summary(self.db, self.uid, NOW)['selected_counts'], {'grammar': 1, 'vocabulary': 1})

    def test_initial_due_exact_boundary_and_invalid_source(self):
        _, points = self.article()
        self.expose(points, now=NOW)
        state = self.db.query(UserKnowledgeState).one()
        self.assertEqual(utc(state.next_review_at), NOW + timedelta(days=1))
        self.assertEqual(review.summary(self.db, self.uid, NOW + timedelta(days=1, microseconds=-1))['total_due'], 0)
        self.assertEqual(review.summary(self.db, self.uid, NOW + timedelta(days=1))['total_due'], 1)
        with self.assertRaises(HTTPException):
            expose_point(self.db, self.uid, points[0], 999, NOW)
        self.db.rollback()

    def test_fixed_ten_item_batch_order_and_preserved_unselected_dates(self):
        _, points = self.article(27)
        self.expose(points)
        original = {s.knowledge_entity_id: s.next_review_at for s in self.db.query(UserKnowledgeState)}
        info = review.summary(self.db, self.uid, NOW)
        self.assertEqual((info['total_due'], info['selected_count'], info['remaining_count']), (27, 10, 17))
        row = self.start()
        ids = [i['knowledge_entity_id'] for i in row['items']]
        self.assertEqual(ids, sorted(ids))
        again = self.start()
        self.assertEqual(again['id'], row['id'])
        while row['current_item']:
            row = self.answer_current(row)
        self.assertEqual(row['status'], 'completed')
        remaining = review.summary(self.db, self.uid, NOW)
        self.assertEqual(remaining['total_due'], 17)
        for state in self.db.query(UserKnowledgeState):
            if state.knowledge_entity_id not in ids:
                self.assertEqual(state.next_review_at, original[state.knowledge_entity_id])
        next_batch = self.start()
        self.assertTrue(set(ids).isdisjoint(i['knowledge_entity_id'] for i in next_batch['items']))
        while next_batch['current_item']:
            next_batch = self.answer_current(next_batch)
        self.assertEqual(review.summary(self.db, self.uid, NOW)['total_due'], 7)
        final_batch = self.start()
        self.assertEqual(final_batch['total_count'], 7)
        while final_batch['current_item']:
            final_batch = self.answer_current(final_batch)
        self.assertEqual(self.db.query(ReviewSession).count(), 3)
        self.assertEqual(review.summary(self.db, self.uid, NOW)['queue_status'], 'all_caught_up')

    def test_resume_first_unanswered_after_connection_close(self):
        _, points = self.article(3)
        self.expose(points)
        row = self.start()
        row = self.answer_current(row)
        expected = row['current_item']['id']
        self.db.close()
        self.db = self.factory()
        resumed = self.start(mode='random')  # resume wins over new mode/queue
        self.assertEqual((resumed['id'], resumed['completed_count'], resumed['current_item']['id']), (row['id'], 1, expected))

    def test_new_due_items_do_not_replace_active_batch(self):
        _, points = self.article(3)
        states = self.expose(points)
        states[-1].next_review_at = NOW + timedelta(hours=1)
        self.db.commit()
        row = self.start()
        self.assertEqual(row['total_count'], 2)
        resumed = review.start_session(self.db, self.uid, now=NOW + timedelta(hours=2))['session']
        self.assertEqual(resumed['items'], row['items'])
        info = review.summary(self.db, self.uid, NOW + timedelta(hours=2))
        self.assertEqual((info['selected_count'], info['remaining_count']), (2, 1))

    def test_answered_items_do_not_reenter_a_long_paused_active_session(self):
        _, points = self.article(2)
        self.expose(points)
        row = self.start()
        answered = row['current_item']['knowledge_entity_id']
        row = self.answer_current(row, 'forgot')
        info = review.summary(self.db, self.uid, NOW + timedelta(days=2))
        self.assertEqual(info['total_due'], 1)
        self.assertNotEqual(info['active_session']['current_item']['knowledge_entity_id'], answered)

    def test_reveal_order_duplicate_rating_and_completed_immutability(self):
        _, points = self.article(2)
        self.expose(points)
        row = self.start()
        first, second = row['items']
        self.assertNotIn('answer', row['current_item']['question'])
        self.assertNotIn('examples', row['current_item']['question']['source'])
        for action in [lambda: review.answer(self.db, self.uid, row['id'], first['id'], 'remembered', NOW),
                       lambda: review.reveal(self.db, self.uid, row['id'], second['id'], NOW),
                       lambda: review.complete(self.db, self.uid, row['id'], NOW)]:
            with self.assertRaises(HTTPException) as error:
                action()
            self.assertEqual(error.exception.status_code, 409)
            self.db.rollback()
        reveal = review.reveal(self.db, self.uid, row['id'], first['id'], NOW)
        self.db.commit()
        self.assertIn('answer', reveal['question'])
        self.assertIn('examples', reveal['question']['source'])
        self.assertIn('answer', self.start()['current_item']['question'])
        row = self.answer_current(row)
        replay = review.answer(self.db, self.uid, row['id'], first['id'], 'remembered', NOW)
        self.assertTrue(replay['idempotent'])
        with self.assertRaises(HTTPException):
            review.answer(self.db, self.uid, row['id'], first['id'], 'forgot', NOW)
        self.db.rollback()
        row = self.answer_current(row)
        completed_at = row['completed_at']
        replay = review.answer(self.db, self.uid, row['id'], second['id'], 'remembered', NOW + timedelta(days=1))
        self.assertEqual(replay['session']['completed_at'], completed_at)
        self.assertEqual(self.db.query(ReviewEvent).count(), 2)

    def test_account_isolation_and_archived_excluded_queue(self):
        _, points = self.article(3, public=True)
        states = self.expose(points)
        states[0].is_archived = True
        states[1].is_excluded = True
        self.db.commit()
        row = self.start()
        self.assertEqual(row['total_count'], 1)
        self.assertEqual(review.summary(self.db, self.oid, NOW)['total_due'], 0)
        for action in [lambda: review.owned_session(self.db, self.oid, row['id']),
                       lambda: review.answer(self.db, self.oid, row['id'], row['current_item']['id'], 'remembered', NOW)]:
            with self.assertRaises(HTTPException) as error:
                action()
            self.assertEqual(error.exception.status_code, 404)
            self.db.rollback()

    def test_due_priority_and_lapses_with_same_timestamp(self):
        _, points = self.article(5)
        states = self.expose(points)
        for s, state, lapses in zip(states, ['review', 'new', 'learning', 'relearning', 'learning'], [0, 0, 0, 0, 2]):
            s.review_state, s.lapse_count = state, lapses
        self.db.commit()
        row = self.start()
        self.assertEqual([i['knowledge_entity_id'] for i in row['items']], [states[i].knowledge_entity_id for i in (3, 4, 2, 1, 0)])

    def test_random_only_after_due_clear_and_rating_updates_schedule(self):
        _, points = self.article(2)
        self.expose(points)
        with self.assertRaises(HTTPException):
            self.start(mode='random')
        self.db.rollback()
        row = self.start()
        while row['current_item']:
            row = self.answer_current(row)
        self.assertTrue(review.summary(self.db, self.uid, NOW)['can_start_random'])
        random = self.start(mode='random')
        self.assertEqual((random['mode'], random['total_count']), ('random', 2))
        target = random['current_item']['knowledge_entity_id']
        self.answer_current(random, 'forgot')
        state = self.db.get(UserKnowledgeState, (self.uid, target))
        self.assertEqual((state.interval_days, utc(state.next_review_at)), (1, NOW + timedelta(days=1)))
        self.assertEqual(self.db.query(ReviewEvent).filter_by(knowledge_entity_id=target).count(), 2)

    def test_random_prefers_items_outside_previous_batch(self):
        _, points = self.article(20)
        self.expose(points, now=NOW)
        row = self.start(mode='random')
        ids = {i['knowledge_entity_id'] for i in row['items']}
        while row['current_item']:
            row = self.answer_current(row)
        second = self.start(mode='random')
        self.assertTrue(ids.isdisjoint(i['knowledge_entity_id'] for i in second['items']))

    def cached_question(self, run, point, general=False):
        batch = ReadingQuestionSet(analysis_id=run.id, ui_language='English', generation_version=3, status='completed')
        self.db.add(batch)
        self.db.flush()
        question = ReadingQuestion(question_set_id=batch.id, knowledge_point_id=point.id, payload=dict(
            question_type='vocabulary_in_context', question='What does “**word0**” mean?',
            related_knowledge_point_ids=[] if general else [f'vocab:{point.id}'],
            options=['a', 'b', 'c', 'd'], correct_answer=2, explanation='Definition'))
        self.db.add(question)
        self.db.commit()
        return question

    def test_article_answer_uses_server_correctness_shared_state_and_idempotency(self):
        run, points = self.article()
        question = self.cached_question(run, points[0])
        result = review.article_answer(self.db, self.uid, run.text_id, question.id, 2, 'attempt1', NOW)
        self.db.commit()
        self.assertEqual(result['knowledge_state']['last_rating'], 'remembered')
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 1)
        again = review.article_answer(self.db, self.uid, run.text_id, question.id, 2, 'attempt1', NOW)
        self.assertTrue(again['idempotent'])
        wrong = review.article_answer(self.db, self.uid, run.text_id, question.id, 0, 'attempt2', NOW)
        self.db.commit()
        self.assertEqual(wrong['event']['rating'], 'forgot')
        state = self.db.query(UserKnowledgeState).one()
        state.next_review_at = NOW
        self.db.commit()
        row = self.start()
        self.assertEqual(row['current_item']['question']['question_id'], f'rq:{question.id}')
        row = self.answer_current(row)
        self.assertEqual(self.db.query(UserKnowledgeState).one().review_count, 3)
        self.assertEqual([e.source for e in self.db.query(ReviewEvent).order_by(ReviewEvent.id)],
                         ['article_review', 'article_review', 'daily_review'])

    def test_article_general_questions_and_private_articles_do_not_leak(self):
        run, points = self.article()
        question = self.cached_question(run, points[0], general=True)
        result = review.article_answer(self.db, self.uid, run.text_id, question.id, 2, 'general', NOW)
        self.assertTrue(result['ignored'])
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 0)
        with self.assertRaises(HTTPException) as error:
            review.article_answer(self.db, self.oid, run.text_id, question.id, 2, 'other', NOW)
        self.assertEqual(error.exception.status_code, 404)

    def test_snapshot_uses_own_article_sentence_and_survives_cache_change(self):
        _, points = self.article()
        self.expose(points)
        row = self.start()
        before = row['current_item']['question']['source']
        self.assertEqual(before['sentence_body'], 'word0 appears here.')
        points[0].payload = dict(points[0].payload, explanation='Changed after session started')
        self.db.commit()
        revealed = review.reveal(self.db, self.uid, row['id'], row['current_item']['id'], NOW)
        self.assertEqual(revealed['question']['answer']['explanation'], 'Definition word0')
        self.assertEqual({k: v for k, v in revealed['question']['source'].items() if k != 'examples'}, before)

    def test_review_history_rejects_orm_updates(self):
        _, points = self.article()
        self.expose(points)
        self.answer_current(self.start())
        event = self.db.query(ReviewEvent).one()
        event.rating = 'forgot'
        with self.assertRaises(ValueError):
            self.db.flush()
        self.db.rollback()
        self.assertEqual(self.db.query(ReviewEvent).one().rating, 'remembered')

    def test_legacy_migration_is_idempotent_and_creates_no_state(self):
        self.article(3)
        self.assertEqual(backfill_entities(self.db), 0)
        self.assertEqual(backfill_entities(self.db), 0)
        self.assertEqual(self.db.query(KnowledgePointEntity).count(), 3)
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 0)
        # The active-session invariant is enforced by both supported DB dialects.
        index = next(i for i in ReviewSession.__table__.indexes if i.name == 'uq_review_active_user_language')
        self.assertIn("WHERE status = 'in_progress'", str(CreateIndex(index).compile(dialect=postgresql.dialect())))

    def test_import_migrates_only_explicit_guest_encounters(self):
        from backend.services.reading_local_import import import_local_article
        article = {'raw_text': 'Hello world.', 'content_language': 'en', 'title': 'Guest article',
            'sentences': [{'sentence_id': 1, 'sentence_body': 'Hello world.'}],
            'vocab_knowledge_points': [{'vocab_id': 1, 'knowledge_point_id': 77, 'vocab_body': 'world',
                'explanation': 'The earth', 'examples': [{'sentence_id': 1}]}]}
        import_local_article(self.db, self.uid, 'guest:old', article, {'status': 'completed'})
        self.assertEqual(self.db.query(UserKnowledgeState).count(), 0)
        article['reading_exposures'] = [{'knowledge_point_id': 77, 'sentence_id': 1, 'at': (NOW - timedelta(days=2)).timestamp() * 1000}]
        import_local_article(self.db, self.uid, 'guest:new', article, None)
        state = self.db.query(UserKnowledgeState).one()
        self.assertEqual(utc(state.first_seen_at), NOW - timedelta(days=2))
        self.assertEqual(utc(state.next_review_at), NOW - timedelta(days=1))
        self.assertEqual(self.db.query(ReviewEvent).count(), 0)


class ConcurrentReviewTest(unittest.TestCase):
    def test_concurrent_start_and_duplicate_answer_are_atomic(self):
        with TemporaryDirectory() as directory:
            engine = create_engine('sqlite:///' + Path(directory, 'review.db').as_posix(), connect_args={'timeout': 15})
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, autoflush=False)
            with factory() as db:
                user = User(email='race@test.local', password_hash='test')
                db.add(user)
                db.commit()
                uid = user.user_id
                source = OriginalText(user_id=uid, text_title='Race', language='en')
                db.add(source)
                db.flush()
                db.add(ReadingArticle(text_id=source.text_id, raw_text='A word.', level='B1', visibility='private'))
                db.flush()
                run = ReadingAnalysis(text_id=source.text_id, user_id=uid, request_key='race')
                db.add(run)
                db.flush()
                save_result(db, run, {'sentences': [{'sentence_id': 1, 'sentence_body': 'A word.'}],
                    'vocab_knowledge_points': [{'vocab_id': 1, 'vocab_body': 'word', 'explanation': 'A lexical unit',
                                               'examples': [{'sentence_id': 1}]}]})
                expose_point(db, uid, db.query(ArticleKnowledgePoint).one(), 1, NOW - timedelta(days=2))
                db.commit()
            barrier = Barrier(2)
            def start():
                with factory() as db:
                    barrier.wait()
                    result = review.start_session(db, uid, now=NOW)
                    db.commit()
                    return result['session']['id']
            with ThreadPoolExecutor(max_workers=2) as pool:
                ids = list(pool.map(lambda _: start(), range(2)))
                self.assertEqual(ids[0], ids[1])
            sid = ids[0]
            with factory() as db:
                self.assertEqual(db.query(ReviewSession).count(), 1)
                iid = db.query(ReviewSessionItem.id).scalar()
                review.reveal(db, uid, sid, iid, NOW)
                db.commit()
            barrier = Barrier(2)
            def answer():
                with factory() as db:
                    barrier.wait()
                    result = review.answer(db, uid, sid, iid, 'remembered', NOW)
                    db.commit()
                    return result['idempotent']
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: answer(), range(2)))
                self.assertEqual(sorted(results), [False, True])
            with factory() as db:
                self.assertEqual(db.query(ReviewEvent).count(), 1)
                self.assertEqual(db.query(UserKnowledgeState).one().review_count, 1)
                self.assertEqual(db.query(ReviewSession).one().status, 'completed')
            engine.dispose()


if __name__ == '__main__':
    unittest.main()
