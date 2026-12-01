from copy import deepcopy
from fastapi import HTTPException
from scripts.checks.test_reading_persistence import ReadingPersistenceTest
from backend.api.reading_routes import (save_result, get_study, put_study, StudyRequest, local_import, LocalImportRequest, articles)
from database_system.business_logic.models import UserReadingStudy, ReadingAnalysis, ReadingArticle, ArticleKnowledgePoint, ReadingQuestion


class ReadingStudyTest(ReadingPersistenceTest):
    def checkpoint(self, view='prepView', **values):
        return dict(view=view, **values)

    def test_new_started_and_completed_terminal_state(self):
        save_result(self.db,self.run,self.result())
        self.assertEqual(get_study(self.tid,self.a,self.db)['status'],'not_started')
        self.assertEqual(self.db.query(UserReadingStudy).count(),0)
        state=put_study(self.tid,StudyRequest(status='in_progress',checkpoint=self.checkpoint(cardIndex=1)),self.a,self.db)
        self.assertEqual(state['checkpoint']['cardIndex'],1)
        finished=put_study(self.tid,StudyRequest(status='completed',revision=state['revision']),self.a,self.db)
        self.assertIsNone(finished['checkpoint']);self.assertIsNotNone(finished['completed_at'])
        # Old tabs, replay actions and delayed network writes cannot downgrade completion.
        late=put_study(self.tid,StudyRequest(status='in_progress',revision=0,checkpoint=self.checkpoint()),self.a,self.db)
        self.assertEqual(late,finished)
        self.assertEqual(articles(user=self.a,session=self.db)['articles'][0]['study_state']['status'],'completed')

    def test_revision_and_user_isolation(self):
        save_result(self.db,self.run,self.result())
        first=put_study(self.tid,StudyRequest(status='in_progress',checkpoint=self.checkpoint()),self.a,self.db)
        with self.assertRaises(HTTPException) as error:
            put_study(self.tid,StudyRequest(status='in_progress',checkpoint=self.checkpoint(cardIndex=1)),self.a,self.db)
        self.assertEqual(error.exception.status_code,409)
        self.db.rollback()
        with self.assertRaises(HTTPException):get_study(self.tid,self.b,self.db)
        self.db.get(ReadingArticle,self.tid).visibility='public';self.db.commit()
        self.assertEqual(get_study(self.tid,self.b,self.db)['status'],'not_started')
        put_study(self.tid,StudyRequest(status='completed'),self.b,self.db)
        self.assertEqual(get_study(self.tid,self.a,self.db)['revision'],first['revision'])
        self.assertEqual(get_study(self.tid,self.a,self.db)['status'],'in_progress')

    def test_invalid_checkpoint_does_not_create_progress(self):
        save_result(self.db,self.run,self.result())
        for checkpoint in [self.checkpoint(cardIndex=99),self.checkpoint(sentenceIndex=-1),self.checkpoint(reviewQuestions='bad')]:
            with self.assertRaises(HTTPException):put_study(self.tid,StudyRequest(status='in_progress',checkpoint=checkpoint),self.a,self.db)
            self.db.rollback()
        self.assertEqual(self.db.query(UserReadingStudy).count(),0)

    def local_payload(self,completed=False):
        article=self.result();article.update(text_id=1795000000000,raw_text='Hallo Welt.',title='Local article',content_language='de')
        article['vocab_knowledge_points'][0].update(knowledge_point_id=179500000000000,learn_status='mastered')
        question=dict(question_id='q1',question_type='vocabulary_in_context',question='What does “Welt” mean?',options=['world','house','tree','book'],correct_answer=0,explanation='World',related_knowledge_point_ids=['vocab:77'])
        article['reviews']={'English':{'questions':[question]}}
        study=dict(status='completed' if completed else 'in_progress',view='quizView',quizIndex=0,reviewQuestions=[question],answers={'q1':0},confirmedAnswers=['q1'],learningIds=['vocab:77'],known=[],uiLanguage='English',quizOptionOrders=[['q1',[3,1,2,0]]])
        return LocalImportRequest(source_key='browser:1795000000000',article=article,study=study)

    def test_local_import_maps_ids_questions_and_is_idempotent(self):
        payload=self.local_payload()
        imported=local_import(payload,self.a,self.db)['article'];checkpoint=imported['study_state']['checkpoint']
        point=imported['vocab_knowledge_points'][0]
        self.assertNotEqual(point['knowledge_point_id'],payload.article['vocab_knowledge_points'][0]['knowledge_point_id'])
        self.assertEqual(point['learn_status'],'mastered')
        question=checkpoint['reviewQuestions'][0]
        self.assertEqual(question['related_knowledge_point_ids'],[f"vocab:{point['vocab_id']}"])
        self.assertTrue(question['question_id'].startswith('rq:'))
        self.assertEqual(checkpoint['answers'],{question['question_id']:0})
        self.assertEqual(checkpoint['quizOptionOrders'],[[question['question_id'],[3,1,2,0]]])
        again=local_import(payload,self.a,self.db)['article']
        self.assertEqual(again['text_id'],imported['text_id'])
        self.assertEqual(self.db.query(ArticleKnowledgePoint).count(),1)
        self.assertEqual(self.db.query(ReadingQuestion).count(),1)
        put_study(imported['text_id'],StudyRequest(status='completed'),self.a,self.db)
        self.assertEqual(local_import(payload,self.a,self.db)['article']['study_state']['status'],'completed')

    def test_import_finished_article_discards_old_session(self):
        imported=local_import(self.local_payload(completed=True),self.a,self.db)['article']
        self.assertEqual(imported['study_state']['status'],'completed')
        self.assertIsNone(imported['study_state']['checkpoint'])
