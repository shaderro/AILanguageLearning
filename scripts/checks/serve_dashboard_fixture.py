"""Isolated UI verification server. Never reads/writes the user's development DB.

python -m scripts.checks.serve_dashboard_fixture
Open /analyze-text.html?case=due|active|completed|last7|caught-up|empty|small|error
The actual frontend and review routes run against disposable fixture data.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.api.daily_review_routes import router as review_router
from backend.api.reading_routes import router as reading_router, save_result
from backend.api.auth_routes import get_current_user
from backend.api.db_deps import get_db_session
from backend.services.review_entities import expose_point
from backend.services import daily_review as review
from database_system.business_logic.models import (
    Base, User, OriginalText, ReadingArticle, ReadingAnalysis, ArticleKnowledgePoint,
    UserReadingStudy, ReadingQuestionSet, ReadingQuestion,
)

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / 'frontend/my-web-ui/public'
CASES = ['due', 'active', 'completed', 'last7', 'caught-up', 'empty', 'small', 'error']


def create_fixture_app(port=8010):
    engine = create_engine('sqlite:///' + (ROOT / 'tmp' / f'dashboard-ui-{uuid4().hex}.db').as_posix(),
                           connect_args={'timeout': 20})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    now = datetime.now(timezone.utc)
    users = {}
    with factory() as db:
        for i, case in enumerate(CASES, 101):
            user = User(user_id=i, email=f'{case}@fixture.invalid', password_hash='fixture-only', token_balance=1087)
            db.add(user)
            users[case] = user
        db.flush()

        def article(uid, title, count=0, visibility='private'):
            sentences, points = [], []
            for i in range(max(1, count)):
                title_form = 'unbedingt' if i == 0 else f'Wort{i}'
                body = 'Man sollte unbedingt frischen Fisch probieren.' if i == 0 else f'Dieses Beispiel enthält {title_form}.'
                sentences.append({'sentence_id': i + 1, 'sentence_body': body})
                if count:
                    points.append({'vocab_id': i + 1, 'vocab_body': title_form, 'lexical_type': 'word',
                        'selection_basis': 'lexical_unit', 'canonical_form': title_form,
                        'explanation': 'Absolutely / necessarily.' if i == 0 else 'A word used in this example.',
                        'examples': [{'sentence_id': i + 1}]})
            raw = ' '.join(s['sentence_body'] for s in sentences)
            source = OriginalText(user_id=uid, text_title=title, language='de')
            db.add(source); db.flush()
            db.add(ReadingArticle(text_id=source.text_id, raw_text=raw, level='B1', visibility=visibility)); db.flush()
            run = ReadingAnalysis(text_id=source.text_id, user_id=uid, request_key=f'fixture:{source.text_id}')
            db.add(run); db.flush()
            save_result(db, run, {'content_language': 'de', 'sentences': sentences, 'vocab_knowledge_points': points}, commit=False)
            return run, db.query(ArticleKnowledgePoint).filter_by(text_id=source.text_id).order_by(ArticleKnowledgePoint.id).all()

        preset, _ = article(users['due'].user_id, 'Urban life in Germany', visibility='public')
        for case, user in users.items():
            if case == 'empty':
                db.add(UserReadingStudy(user_id=user.user_id, text_id=preset.text_id, status='completed', completed_at=now, updated_at=now))
                continue
            count = 2 if case == 'small' else 27
            run, points = article(user.user_id, 'German reading: a day in the city', count)
            second, _ = article(user.user_id, 'Am Flughafen')
            for row, view in [(run, 'readingView'), (second, 'prepView')]:
                db.add(UserReadingStudy(user_id=user.user_id, text_id=row.text_id, status='in_progress',
                    checkpoint={'view': view, 'sentenceIndex': 0}, revision=1, updated_at=now))
            article(user.user_id, 'A day in Berlin')
            article(user.user_id, 'The changing city')
            batch = ReadingQuestionSet(analysis_id=run.id, ui_language='English', generation_version=3, status='completed')
            db.add(batch); db.flush()
            for point in points:
                expose_point(db, user.user_id, point, point.payload['examples'][0]['sentence_id'],
                    now if case in ('caught-up', 'small') else now - timedelta(days=2))
                db.add(ReadingQuestion(question_set_id=batch.id, knowledge_point_id=point.id, payload={
                    'question': f'What does “**{point.payload["vocab_body"]}**” mean in this sentence?',
                    'question_type': 'vocabulary_in_context', 'related_knowledge_point_ids': [f'vocab:{point.id}'],
                    'options': ['Absolutely / necessarily', 'Occasionally', 'Never', 'Quietly'],
                    'correct_answer': 0, 'explanation': 'Unbedingt means absolutely or necessarily in this context.'}))
            db.flush()
            answered = {'active': 4, 'completed': 10, 'last7': 20}.get(case, 0)
            row = None
            for i in range(answered):
                if row is None or row['status'] == 'completed':
                    row = review.start_session(db, user.user_id)['session']
                item = row['current_item']
                review.reveal(db, user.user_id, row['id'], item['id'])
                row = review.answer(db, user.user_id, row['id'], item['id'], 'remembered')['session']
        db.commit()

    app = FastAPI()
    def case_name(request):
        case = request.cookies.get('dashboard_case', 'due')
        return case if case in CASES else 'due'
    def database():
        with factory() as db:
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
    app.dependency_overrides[get_db_session] = database

    @app.middleware('http')
    async def injected_failure(request, call_next):
        if request.url.path == '/api/dashboard' and case_name(request) == 'error':
            return JSONResponse({'detail': 'Fixture connection unavailable'}, status_code=503)
        return await call_next(request)

    @app.get('/api/auth/me')
    def me(request: Request):
        # Detached ORM instances have expired fields after commit; IDs are explicit.
        uid = 101 + CASES.index(case_name(request))
        return {'user_id': uid, 'token_balance': 1087}
    # Return a detached principal without touching expired ORM attributes.
    from types import SimpleNamespace
    def principal(request: Request):
        return SimpleNamespace(user_id=101 + CASES.index(case_name(request)), role='user')
    app.dependency_overrides[get_current_user] = principal
    app.include_router(review_router)
    app.include_router(reading_router)

    @app.get('/analyze-text.html')
    def html(request: Request):
        case = request.query_params.get('case')
        response = HTMLResponse((PUBLIC / 'analyze-text.html').read_text(encoding='utf-8'))
        if case in CASES:
            response.set_cookie('dashboard_case', case, httponly=True, samesite='lax')
        return response

    @app.get('/analyze-text/engine.js')
    def engine_js():
        source = (PUBLIC / 'analyze-text/engine.js').read_text(encoding='utf-8')
        return Response(source.replace('http://127.0.0.1:8000', f'http://127.0.0.1:{port}'), media_type='text/javascript')

    app.mount('/', StaticFiles(directory=PUBLIC), name='frontend')
    return app


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(create_fixture_app(), host='127.0.0.1', port=8010)
