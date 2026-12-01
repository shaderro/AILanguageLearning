"""Authenticated Daily Review, explicit Reading encounters, and shared history."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, and_
from backend.api.auth_routes import get_current_user
from backend.api.db_deps import get_db_session
from backend.api.reading_routes import accessible
from backend.services import daily_review as review
from backend.services.learning_languages import current_language, language_filter
from backend.services.review_entities import expose_point, lock_user, state_snapshot
from backend.services.review_scheduler import iso
from database_system.business_logic.models import (
    ArticleKnowledgePoint, UserKnowledgeState, ReviewEvent, OriginalText, ReadingArticle,
    ReadingAnalysis, UserReadingStudy, UserArticleAccess,
)

router = APIRouter(prefix='/api', tags=['daily-review'])


class StartRequest(BaseModel):
    mode: Literal['due', 'random'] = 'due'
    ui_language: str = Field(default='English', min_length=1, max_length=64)
    content_language: str | None = None


class AnswerRequest(BaseModel):
    rating: Literal['forgot', 'difficult', 'remembered']


class ExposureRequest(BaseModel):
    sentence_id: int = Field(gt=0)
    knowledge_point_ids: list[int] = Field(min_length=1, max_length=100)


class ArticleAnswerRequest(BaseModel):
    question_id: int = Field(gt=0)
    selected_answer: int = Field(ge=0, le=20)
    attempt_id: str = Field(min_length=1, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')


class PreferencesRequest(BaseModel):
    is_archived: bool | None = None
    is_excluded: bool | None = None


@router.get('/review/daily/summary')
def get_summary(content_language: str | None = None, user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.summary(session, user.user_id, content_language=current_language(session, user.user_id, content_language))


@router.post('/review/daily/sessions')
def start(payload: StartRequest, user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.start_session(session, user.user_id, payload.mode, payload.ui_language,
        content_language=current_language(session, user.user_id, payload.content_language))


@router.get('/review/daily/sessions/{session_id}')
def get_session(session_id: str, user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.session_snapshot(session, review.owned_session(session, user.user_id, session_id))


@router.post('/review/daily/sessions/{session_id}/items/{item_id}/reveal')
def reveal(session_id: str, item_id: int, user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.reveal(session, user.user_id, session_id, item_id)


@router.post('/review/daily/sessions/{session_id}/items/{item_id}/answer')
def answer(session_id: str, item_id: int, payload: AnswerRequest,
           user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.answer(session, user.user_id, session_id, item_id, payload.rating)


@router.post('/review/daily/sessions/{session_id}/complete')
def complete(session_id: str, user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.complete(session, user.user_id, session_id)


@router.post('/v2/german-reading/articles/{text_id}/exposures')
def reading_exposures(text_id: int, payload: ExposureRequest,
                      user=Depends(get_current_user), session=Depends(get_db_session)):
    accessible(session, text_id, user.user_id)
    lock_user(session, user.user_id)
    ids = set(payload.knowledge_point_ids)
    points = session.query(ArticleKnowledgePoint).filter(
        ArticleKnowledgePoint.text_id == text_id, ArticleKnowledgePoint.id.in_(ids)).all()
    if len(points) != len(ids):
        raise HTTPException(422, 'Knowledge points must belong to this article')
    states = [state_snapshot(expose_point(session, user.user_id, point, payload.sentence_id)) for point in points]
    return {'knowledge_states': list({s['knowledge_entity_id']: s for s in states}.values())}


@router.post('/v2/german-reading/articles/{text_id}/review/answers')
def article_answer(text_id: int, payload: ArticleAnswerRequest,
                   user=Depends(get_current_user), session=Depends(get_db_session)):
    return review.article_answer(session, user.user_id, text_id, payload.question_id,
                                 payload.selected_answer, payload.attempt_id)


@router.get('/review/knowledge/{entity_id}')
def knowledge_review(entity_id: int, before_id: int | None = None,
                     limit: int = Query(default=20, ge=1, le=100),
                     user=Depends(get_current_user), session=Depends(get_db_session)):
    state = session.get(UserKnowledgeState, (user.user_id, entity_id))
    if state is None:
        raise HTTPException(404, 'Knowledge memory state not found')
    history = session.query(ReviewEvent).filter_by(user_id=user.user_id, knowledge_entity_id=entity_id)
    if before_id is not None:
        history = history.filter(ReviewEvent.id < before_id)
    rows = history.order_by(ReviewEvent.id.desc()).limit(limit).all()
    return dict(knowledge_state=state_snapshot(state), history=[review.event_snapshot(row) for row in rows],
                next_cursor=rows[-1].id if len(rows) == limit else None)


@router.patch('/review/knowledge/{entity_id}')
def preferences(entity_id: int, payload: PreferencesRequest,
                user=Depends(get_current_user), session=Depends(get_db_session)):
    lock_user(session, user.user_id)
    state = session.get(UserKnowledgeState, (user.user_id, entity_id))
    if state is None:
        raise HTTPException(404, 'Knowledge memory state not found')
    for field in ('is_archived', 'is_excluded'):
        value = getattr(payload, field)
        if value is not None:
            setattr(state, field, value)
    session.flush()
    return state_snapshot(state)


@router.get('/dashboard')
def dashboard(content_language: str | None = None, user=Depends(get_current_user), session=Depends(get_db_session)):
    # Pure aggregation. In particular, visiting Home never enrolls extracted points
    # or creates/replaces an unfinished review session.
    articles = session.query(OriginalText, ReadingArticle, UserReadingStudy, UserArticleAccess).join(
        ReadingArticle, ReadingArticle.text_id == OriginalText.text_id).join(
        ReadingAnalysis, ReadingAnalysis.text_id == OriginalText.text_id).outerjoin(
        UserReadingStudy, and_(UserReadingStudy.text_id == OriginalText.text_id, UserReadingStudy.user_id == user.user_id)).outerjoin(
        UserArticleAccess, and_(UserArticleAccess.text_id == OriginalText.text_id, UserArticleAccess.user_id == user.user_id)).filter(
        ReadingAnalysis.status == 'completed',
        or_(OriginalText.user_id == user.user_id, ReadingArticle.visibility == 'public'))
    content_language = current_language(session, user.user_id, content_language)
    rows = articles.filter(language_filter(OriginalText.language, content_language)).all()
    def card(row):
        article, reading, study, _ = row
        checkpoint = (study.checkpoint or {}) if study else {}
        words = len(reading.raw_text.split())
        return dict(text_id=article.text_id, title=article.text_title, content_language=article.language,
            level=reading.level, preview=reading.raw_text[:160], visibility=reading.visibility,
            status=study.status if study else 'new', word_count=words,
            reading_minutes=max(1, (words + 179) // 180),
            stage={'prepView': 'Preview', 'readingView': 'Reading', 'quizView': 'Review'}.get(checkpoint.get('view'), 'Preview'))
    in_progress = [r for r in rows if r[2] is not None and r[2].status == 'in_progress']
    in_progress.sort(key=lambda r: (r[3].last_opened_at if r[3] else r[2].updated_at, r[0].text_id), reverse=True)
    unread = [r for r in rows if r[2] is None]
    unread.sort(key=lambda r: r[0].text_id, reverse=True)
    return dict(continue_reading=card(in_progress[0]) if in_progress else None,
        continue_articles=[card(row) for row in in_progress[:2]],
        other_in_progress_count=max(0, len(in_progress) - 1), daily_review=review.summary(session, user.user_id, content_language=content_language),
        recommended_articles=[card(r) for r in unread if r[1].visibility == 'public'][:3],
        uploaded_unread_articles=[card(r) for r in unread if r[0].user_id == user.user_id and r[1].visibility != 'public'][:3])
