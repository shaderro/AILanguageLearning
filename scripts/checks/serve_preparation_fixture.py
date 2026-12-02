"""Browser fixture: real routes/DB/validation, saved synthetic model responses.

python -m scripts.checks.serve_preparation_fixture
No live model requests or user DB access. /analyze-text.html?case=on|off|keep|fail
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI, Request, Depends
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.api.auth_routes import get_current_user
from backend.api.db_deps import get_db_session
from backend.api.reading_routes import router, optional_reading_user
from backend.preprocessing.article_processor import process_article
from database_system.business_logic.models import Base, User

ROOT=Path(__file__).resolve().parents[2]
PUBLIC=ROOT/'frontend/my-web-ui/public'


def create_fixture_app(port=8012):
    app=FastAPI()
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    cases={'on':1,'off':2,'keep':3,'fail':4}
    with factory() as db:
        for name,uid in cases.items():db.add(User(user_id=uid,email=name+'@fixture.invalid',password_hash='test',content_language='de',languages_list=['de'],ui_language='en'))
        db.commit()
    def database():
        with factory() as db:
            try:yield db;db.commit()
            except Exception:db.rollback();raise
    def principal(request:Request,db=Depends(get_db_session)):
        return db.get(User,cases.get(request.cookies.get('preparation_case','on'),1))
    app.dependency_overrides[get_db_session]=database
    app.dependency_overrides[get_current_user]=principal
    app.dependency_overrides[optional_reading_user]=principal
    @app.get('/api/auth/me')
    def me(user=Depends(principal)):
        return dict(user_id=user.user_id,content_language='de',languages_list=['de'],ui_language='en')
    @app.get('/api/dashboard')
    def dashboard():return dict(daily_review=None,continue_articles=[],recommended_articles=[],uploaded_unread_articles=[])
    app.include_router(router)
    @app.get('/analyze-text.html')
    def html(request:Request):
        response=HTMLResponse((PUBLIC/'analyze-text.html').read_text(encoding='utf-8'))
        response.set_cookie('preparation_case',request.query_params.get('case','on'),httponly=True)
        return response
    @app.get('/analyze-text/engine.js')
    def js():return Response((PUBLIC/'analyze-text/engine.js').read_text(encoding='utf-8').replace('http://127.0.0.1:8000',f'http://127.0.0.1:{port}'),media_type='text/javascript')
    app.mount('/',StaticFiles(directory=PUBLIC),name='frontend')
    return app


def main():
    import uvicorn
    report=json.loads((ROOT/'docs/guides/reading-preparation-live.json').read_text(encoding='utf-8'))
    response=report['cases'][0]['response']
    class Preparer:
        def run(self,**kwargs):
            return {} if any('BROKEN' in c['text'] for c in kwargs['candidates']) else response
    class Analyzer:
        def set_user_context(self,**kwargs):pass
        def analyze_text(self,raw,language,ui_language,text_id,title,analysis_mode,**kwargs):
            article=process_article(raw,text_id=text_id,text_title=title,language=language,
                prepared_sentences=kwargs.get('prepared_sentences'),combine_short_sentences=True)
            return dict(article,content_language=language,ui_language=ui_language,vocab_knowledge_points=[],grammar_knowledge_points=[])
    with patch.dict('sys.modules',{
        'backend.assistants.reading_preparation':SimpleNamespace(ReadingPreparationAssistant=Preparer),
        'backend.assistants.main_assistant_knowledge_detection':SimpleNamespace(MainAssistant=Analyzer)}):
        uvicorn.run(create_fixture_app(),host='127.0.0.1',port=8012)


if __name__=='__main__':main()
