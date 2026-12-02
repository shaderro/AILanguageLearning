import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
from scripts.checks import test_daily_review_api as api_fixture
from scripts.checks import test_reading_preparation as prep_fixture
from backend.api.reading_routes import optional_reading_user
from database_system.business_logic.models import ReadingPreparation, ReadingUploadDay, ReadingArticle


class ReadingPreparationAPITest(unittest.TestCase):
    setUp=api_fixture.DailyReviewAPITest.setUp
    tearDown=api_fixture.DailyReviewAPITest.tearDown

    def mocks(self, invalid=False):
        calls=[]
        case=prep_fixture.FIXTURES[0]
        _,response=prep_fixture.expected_partition(case)
        class Preparer:
            def run(self, **kwargs):
                calls.append(('check',kwargs))
                return {} if invalid else deepcopy(response)
        class Analyzer:
            def set_user_context(self,**kwargs):pass
            def analyze_text(self,raw,*args,**kwargs):
                calls.append(('analyze',kwargs))
                units=kwargs.get('prepared_sentences') or [raw]
                return dict(content_language='de',sentences=[dict(sentence_id=i+1,sentence_body=s) for i,s in enumerate(units)],vocab_knowledge_points=[],grammar_knowledge_points=[])
        self.app.dependency_overrides[optional_reading_user]=lambda:SimpleNamespace(user_id=self.account)
        return calls,patch.dict('sys.modules',{
            'backend.assistants.reading_preparation':SimpleNamespace(ReadingPreparationAssistant=Preparer),
            'backend.assistants.main_assistant_knowledge_detection':SimpleNamespace(MainAssistant=Analyzer)})

    def test_check_confirm_and_generate_with_source_preserved_and_one_upload(self):
        base='/api/v2/german-reading';case=prep_fixture.FIXTURES[0]
        payload=dict(text=case['text'],content_language='de',llm_check=True)
        calls,mocks=self.mocks()
        with mocks:
            checked=self.client.post(base+'/prepare',json=payload)
            self.assertEqual(checked.status_code,200,checked.text)
            plan=checked.json()
            self.assertEqual(len(plan['excluded']),3)
            self.assertEqual(self.client.get(base+'/upload-quota').json()['remaining'],1,'Checking alone is not an upload')
            cached=self.client.post(base+'/prepare',json=payload)
            self.assertEqual(cached.json()['preparation_id'],plan['preparation_id'])
            self.assertEqual(len(calls),1,'One preparation call per source/version')
            result=self.client.post(base+'/analyze',json={**payload,'preparation_id':plan['preparation_id']})
            self.assertEqual(result.status_code,200,result.text)
            data=result.json()
            self.assertEqual(data['raw_text'],case['text'])
            self.assertEqual([s['sentence_body'] for s in data['sentences']],[u['text'] for u in plan['units']])
            self.assertEqual(data['preparation']['excluded'],plan['excluded'])
            self.assertEqual(self.client.get(base+'/upload-quota').json()['remaining'],0)
            reused=self.client.post(base+'/prepare',json=payload).json()
            self.assertEqual(reused['status'],'reused')
            self.assertEqual(len(calls),2)

    def test_off_path_calls_no_preparer_and_invalid_output_consumes_no_quota(self):
        base='/api/v2/german-reading';calls,mocks=self.mocks(invalid=True)
        with mocks:
            skipped=self.client.post(base+'/prepare',json={'text':'Text.','llm_check':False})
            self.assertEqual(skipped.json()['status'],'disabled');self.assertEqual(calls,[])
            failed=self.client.post(base+'/prepare',json={'text':'Text.','llm_check':True})
            self.assertEqual(failed.status_code,502)
            with self.factory() as db:
                self.assertEqual(db.query(ReadingPreparation).count(),0)
                self.assertEqual(db.query(ReadingUploadDay).count(),0)
            result=self.client.post(base+'/analyze',json={'text':'Text.','llm_check':False})
            self.assertEqual(result.status_code,200,result.text)
            self.assertNotIn('prepared_sentences',calls[-1][1])
            self.assertFalse(result.json()['preparation']['enabled'])

    def test_changed_source_settings_and_other_account_cannot_reuse_plan(self):
        base='/api/v2/german-reading';calls,mocks=self.mocks();payload=dict(text=prep_fixture.FIXTURES[0]['text'],llm_check=True)
        with mocks:
            plan=self.client.post(base+'/prepare',json=payload).json()
            body={**payload,'preparation_id':plan['preparation_id']}
            for changed in [dict(text='Changed.'),dict(reading_mode='line'),dict(content_language='fr'),dict(llm_check=False)]:
                self.assertEqual(self.client.post(base+'/analyze',json={**body,**changed}).status_code,422)
            self.account=self.oid
            self.assertEqual(self.client.post(base+'/analyze',json=body).status_code,422)
            self.assertEqual(len(calls),1)
        with self.factory() as db:self.assertEqual(db.query(ReadingUploadDay).count(),0)


if __name__=='__main__':unittest.main()
