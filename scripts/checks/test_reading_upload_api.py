import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from scripts.checks import test_daily_review_api as fixtures
from backend.api.reading_routes import optional_reading_user
from backend.api.auth_routes import get_current_user
from database_system.business_logic.models import ReadingUploadDay, User


class ReadingUploadAPITest(unittest.TestCase):
    setUp = fixtures.DailyReviewAPITest.setUp
    tearDown = fixtures.DailyReviewAPITest.tearDown

    def configure_model(self, fail=False):
        calls=[]
        class Assistant:
            def set_user_context(self, **kwargs):
                assert kwargs==dict(user_id=None,session=None), 'Daily uploads must not activate credit billing'
            def analyze_text(self, raw, *args, **kwargs):
                calls.append(raw)
                if fail:raise ValueError('Synthetic model failure')
                return dict(sentences=[dict(sentence_id=1,sentence_body=raw)],
                            vocab_knowledge_points=[],grammar_knowledge_points=[])
        self.app.dependency_overrides[optional_reading_user]=lambda:SimpleNamespace(user_id=self.account)
        return calls, patch.dict('sys.modules',{'backend.assistants.main_assistant_knowledge_detection':SimpleNamespace(MainAssistant=Assistant)})

    def test_limit_replay_language_switch_and_no_credit_changes(self):
        calls,model=self.configure_model()
        base='/api/v2/german-reading'
        with self.factory() as db:
            balance=db.get(User,self.uid).token_balance
        with model:
            result=self.client.post(base+'/analyze',json={'text':'First source.','request_key':'one'})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(self.client.get(base+'/upload-quota').json()['remaining'],0)
            replay=self.client.post(base+'/analyze',json={'text':'First source.','request_key':'two'})
            self.assertEqual(replay.status_code,200,replay.text)
            self.assertTrue(replay.json()['reused_article'])
            blocked=self.client.post(base+'/analyze',json={'text':'Second source.','request_key':'three','content_language':'fr'})
            self.assertEqual(blocked.status_code,429,blocked.text)
            self.assertEqual(blocked.json()['detail']['code'],'daily_upload_limit')
        self.assertEqual(calls,['First source.'])
        self.assertEqual(self.client.get(base+f"/articles/{result.json()['text_id']}").status_code,200)
        with self.factory() as db:
            self.assertEqual(db.get(User,self.uid).token_balance,balance)
            self.assertEqual(db.query(ReadingUploadDay).count(),1)

    def test_failure_releases_and_local_import_cannot_bypass_limit(self):
        calls,model=self.configure_model(fail=True)
        base='/api/v2/german-reading'
        with model:
            failed=self.client.post(base+'/analyze',json={'text':'Failing source.','request_key':'failed'})
        self.assertEqual(failed.status_code,502,failed.text)
        self.assertEqual(self.client.get(base+'/upload-quota').json()['remaining'],1)
        payload=dict(source_key='browser:1',article=dict(raw_text='Local source.',content_language='de',
            sentences=[dict(sentence_id=1,sentence_body='Local source.')],vocab_knowledge_points=[]))
        imported=self.client.post(base+'/local-import',json=payload)
        self.assertEqual(imported.status_code,200,imported.text)
        self.assertEqual(self.client.post(base+'/local-import',json=payload).status_code,200)
        payload['source_key']='browser:2'
        self.assertEqual(self.client.post(base+'/local-import',json=payload).status_code,429)

    def test_guest_model_calls_and_imports_are_blocked(self):
        def unauthorized():raise HTTPException(401,'Sign in')
        self.app.dependency_overrides[get_current_user]=unauthorized
        self.app.dependency_overrides[optional_reading_user]=lambda:None
        base='/api/v2/german-reading'
        self.assertEqual(self.client.post(base+'/analyze',json={'text':'Guest source.'}).status_code,401)
        self.assertEqual(self.client.post(base+'/guest-review',json={'text':'Guest source.','points':[]}).status_code,401)
        self.assertEqual(self.client.get(base+'/upload-quota').status_code,401)
        with self.factory() as db:self.assertEqual(db.query(ReadingUploadDay).count(),0)


if __name__=='__main__':unittest.main()
