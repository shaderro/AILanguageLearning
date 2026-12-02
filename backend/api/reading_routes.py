"""Persistent reading articles with a daily upload limit; no credit billing."""
from copy import deepcopy
from backend.assistants.lexical_policy import serialize_analysis_offsets, language_code
from backend.services.reading_lexical import normalized_payload, visible_entries, effective_progress, knowledge_catalog, hydrate_source_examples
from backend.services.reading_study import study_snapshot, write_study
from backend.services.reading_identity import acquire_article
from datetime import datetime
from uuid import uuid4
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy import or_, and_, func
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from backend.api.auth_routes import get_current_user, get_bearer_or_cookie_token
from backend.api.db_deps import get_db_session
from database_system.business_logic.models import (
    OriginalText, Sentence, ReadingArticle, ReadingAnalysis,
    ArticleKnowledgePoint, ArticleKnowledgeExample, UserKnowledgeProgress, UserArticleAccess,
)

router = APIRouter(prefix="/api/v2/german-reading", tags=["reading"])

def optional_reading_user(raw_token=Depends(get_bearer_or_cookie_token), session=Depends(get_db_session)):
    return get_current_user(raw_token, session) if raw_token else None

class AnalyzeRequest(BaseModel):
    content_language: str = Field(default='de', min_length=1, max_length=64)
    ui_language: str = Field(default='English', min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=12000)
    level: Literal["A1", "A2", "B1", "B2", "C1", "C2"] = "B1"
    reading_mode: Literal["paragraph", "line"] = "paragraph"
    title: str = Field(default="德语精读", max_length=500)
    request_key: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    llm_check: bool = False
    preparation_id: str | None = Field(default=None, max_length=36)

class ProgressRequest(BaseModel):
    status: Literal["not_mastered", "learning", "mastered"]

def accessible(session, text_id, user_id):
    row = session.query(ReadingArticle).join(OriginalText).filter(
        ReadingArticle.text_id == text_id,
        or_(ReadingArticle.visibility == "public", OriginalText.user_id == user_id),
    ).first()
    if row is None:
        raise HTTPException(404, "文章不存在")
    return row

def article_result(session, run, user_id):
    if run.status == "processing" and datetime.now() - run.created_at > timedelta(minutes=15):
        # Do not overwrite a worker that finished while this reader was waiting.
        from backend.services.review_entities import lock_user
        lock_user(session, run.user_id)
        session.refresh(run)
        if run.status == 'processing' and datetime.now()-run.created_at > timedelta(minutes=15):
            run.status = "failed"
            run.error_message = "分析超时或服务重启，请重新上传"
            session.get(OriginalText, run.text_id).processing_status = "failed"
            from backend.services.reading_upload_limit import finish_upload
            finish_upload(session, run, False)
        session.commit()
    result = deepcopy(run.result_json or {})
    article = session.get(ReadingArticle, run.text_id)
    source = session.get(OriginalText, run.text_id)
    entries = visible_entries(session, user_id)
    progress = effective_progress(session, entries, user_id)
    from backend.services.review_entities import point_review_metadata
    review_metadata = point_review_metadata(session, user_id, [entry['point'].id for entry in entries])
    sentence_by_id = {item['sentence_id']: item['sentence_body'] for item in result.get('sentences', [])}
    for group in ('vocab_knowledge_points', 'grammar_knowledge_points'):
        for point in result.get(group, []):
            point.update(hydrate_source_examples(point, sentence_by_id, run.text_id, article.raw_text))
            point.update(normalized_payload(point, source.language, group == 'grammar_knowledge_points'))
            state = progress.get(point['knowledge_point_id'], {'status': 'not_mastered', 'updated_at': 0})
            point['learn_status'] = state['status']
            point['progress_updated_at'] = state['updated_at']
            point.update(review_metadata.get(point['knowledge_point_id'], {}))
    result.setdefault('content_language', language_code(source.language))
    result['_offset_source'] = article.raw_text
    serialize_analysis_offsets(result)
    result.update(text_id=run.text_id, analysis_id=run.id, status=run.status,
                  raw_text=article.raw_text, level=article.level, visibility=article.visibility,
                  title=session.get(OriginalText, run.text_id).text_title)
    from backend.api.reading_questions import snapshot
    result["review"] = snapshot(session, run)
    result['study_state'] = study_snapshot(session, user_id, run.text_id)
    return result

def save_result(session, run, result, commit=True):
    """Save all normalized rows and their render snapshot in one transaction."""
    result = deepcopy(result)
    if not isinstance(result, dict) or not result.get("sentences"):
        raise ValueError("分析结果没有有效句子")
    result["text_id"] = run.text_id
    sentence_map = {}
    for item in result["sentences"]:
        sid = int(item["sentence_id"])
        if sid in sentence_map or not item.get("sentence_body"):
            raise ValueError("分析结果句子无效")
        row = Sentence(text_id=run.text_id, sentence_id=sid, sentence_body=item["sentence_body"],
                       paragraph_id=item.get("paragraph_id"), is_new_paragraph=item.get("is_new_paragraph", False))
        session.add(row)
        session.flush()
        sentence_map[sid] = row.id
        item.update(text_id=run.text_id, id=row.id)
    for group, id_field, kind in (("vocab_knowledge_points", "vocab_id", "vocabulary"),
                                  ("grammar_knowledge_points", "rule_id", "grammar")):
        mapping = {}
        for position, point in enumerate(result.get(group, [])):
            label = str(point.get("vocab_body") or point.get("display_name") or "").strip()
            for example in point.get('examples', []):
                example['sentence_body'] = next((s['sentence_body'] for s in result['sentences'] if s['sentence_id'] == example.get('sentence_id')), '')
            if kind == 'vocabulary':
                point.update(normalized_payload(point, result.get('content_language') or session.get(OriginalText, run.text_id).language))
            point_kind = 'grammar' if kind == 'grammar' else {'word': 'vocabulary', 'expression': 'expression'}.get(point.get('lexical_type'), 'lexical')
            row = ArticleKnowledgePoint(text_id=run.text_id, kind=point_kind,
                canonical_key=" ".join(label.casefold().split())[:500], payload={}, position=position)
            session.add(row)
            session.flush()
            mapping[point[id_field]] = row.id
            point.update({id_field: row.id, "knowledge_point_id": row.id, "learn_status": "not_mastered"})
            for example in point.get("examples", []):
                example["sentence_body"] = next((s["sentence_body"] for s in result["sentences"] if s["sentence_id"] == example.get("sentence_id")), "")
                example.update({id_field: row.id, "text_id": run.text_id})
                sentence_pk = sentence_map.get(int(example["sentence_id"]))
                if sentence_pk is None:
                    raise ValueError("知识点引用无效句子")
                session.add(ArticleKnowledgeExample(knowledge_point_id=row.id, sentence_id=sentence_pk, payload=deepcopy(example)))
            row.payload = deepcopy(point)
            from backend.services.review_entities import index_point
            index_point(session, row)  # Indexing alone never creates a personal review state.
        field = "vocab_knowledge_point_ids" if kind == "vocabulary" else "grammar_knowledge_point_ids"
        for sentence in result["sentences"]:
            sentence[field] = [mapping[value] for value in sentence.get(field, []) if value in mapping]
    result.update(ids_are_persisted=True, result_schema_version=1)
    run.result_json = result
    run.status = "completed"
    run.completed_at = datetime.now()
    from backend.services.reading_upload_limit import finish_upload
    finish_upload(session, run, True)
    session.get(OriginalText, run.text_id).processing_status = "completed"
    if commit:
        session.commit()
    else:
        session.flush()

@router.post("/analyze")
async def analyze(payload: AnalyzeRequest, user=Depends(optional_reading_user), session=Depends(get_db_session)):
    raw = payload.text.strip()
    if not raw:
        raise HTTPException(400, "请提供文章内容")
    if user is None:
        raise HTTPException(401, 'Sign in to upload your daily article. You can try the sample without signing in.')
    plan = None
    if payload.llm_check:
        from backend.services.reading_preparation import approved_preparation
        if not payload.preparation_id:
            raise HTTPException(422, 'Run AI text check and confirm its preview before analysis.')
        plan = approved_preparation(session, user.user_id, raw, payload.content_language, payload.reading_mode, payload.preparation_id)
    elif payload.preparation_id:
        raise HTTPException(422, 'AI text check is off. Remove the previous check result before submitting.')
    existing = session.query(ReadingAnalysis).filter_by(user_id=user.user_id, request_key=payload.request_key).first()
    if existing:
        article = session.get(ReadingArticle, existing.text_id)
        if (article.raw_text != raw or article.level != payload.level
                or (existing.result_json or {}).get("reading_mode", "paragraph") != payload.reading_mode
                or language_code(session.get(OriginalText, existing.text_id).language) != language_code(payload.content_language)
                or (existing.result_json or {}).get('ui_language', 'English') != payload.ui_language):
            raise HTTPException(409, "请求标识已用于其他内容")
        if existing.status == "completed":
            return dict(article_result(session, existing, user.user_id), reused_article=True)
        raise HTTPException(409, {"analysis_id": existing.id, "status": existing.status,
                                  "message": "分析处理中或已失败；重新分析请使用新的请求标识"})
    uid = user.user_id
    run, claimed = acquire_article(session, uid, raw, payload.content_language, payload.title, payload.level, payload.request_key, payload.reading_mode, payload.ui_language, enforce_daily_limit=True)
    if not claimed:
        return dict(article_result(session, run, uid), reused_article=True)
    run_id, text_id = run.id, run.text_id
    session.commit()  # release the connection before model work
    try:
        from backend.assistants.main_assistant_knowledge_detection import MainAssistant
        assistant = MainAssistant()
        assistant.set_user_context(user_id=None, session=None)  # explicitly disable legacy billing
        preparation_options = {'prepared_sentences': [u['text'] for u in plan['units']]} if plan else {}
        result = await run_in_threadpool(assistant.analyze_text, raw, payload.content_language, payload.ui_language, text_id,
                                         payload.title, "paragraph", learner_level=payload.level,
                                         reading_split_mode="line" if payload.reading_mode == "line" else "punctuation", **preparation_options)
        result['preparation'] = dict(enabled=bool(plan), status='checked' if plan else 'disabled',
            preparation_id=payload.preparation_id, **(deepcopy(plan) if plan else {}))
        result["reading_mode"] = payload.reading_mode
        # Keep quota replacement and completion in the same lock order.
        from backend.services.review_entities import lock_user
        lock_user(session, uid)
        # Fence a timed-out worker before any normalized rows are inserted.
        owner = session.query(ReadingAnalysis).filter_by(id=run_id, request_key=payload.request_key, status='processing').update(
            {'status': 'processing'}, synchronize_session=False)
        if not owner:
            session.rollback()
            raise HTTPException(409, '分析任务已被重试接管，请重新打开文章')
        run = session.get(ReadingAnalysis, run_id)
        save_result(session, run, result)
    except Exception as error:
        session.rollback()
        from backend.services.review_entities import lock_user
        lock_user(session, uid)
        run = session.get(ReadingAnalysis, run_id)
        if run.request_key == payload.request_key and run.status == 'processing':
            run.status = "failed"
            run.error_message = "分析或保存失败，请重试"
            run.completed_at = datetime.now()
            session.get(OriginalText, text_id).processing_status = "failed"
            from backend.services.reading_upload_limit import finish_upload
            finish_upload(session, run, False)
            session.commit()
        if isinstance(error, HTTPException):
            raise
        raise HTTPException(502, "文章分析或保存失败，请重试")
    return article_result(session, run, uid)


@router.get('/upload-quota')
def upload_quota(user=Depends(get_current_user), session=Depends(get_db_session)):
    from backend.services.reading_upload_limit import quota_snapshot
    return quota_snapshot(session, user.user_id)


@router.post('/prepare')
async def prepare_text(payload: AnalyzeRequest, user=Depends(get_current_user), session=Depends(get_db_session)):
    from backend.services.reading_preparation import (VERSION, source_hash, preparation_candidates,
        validate_plan, find_preparation, preparation_result)
    from backend.services.reading_identity import find_owned_article
    from backend.services.reading_upload_limit import quota_snapshot
    from database_system.business_logic.models import ReadingPreparation
    raw = payload.text.strip()
    if not raw: raise HTTPException(422, 'Provide readable text before running AI text check.')
    if not payload.llm_check: return dict(status='disabled')
    existing = find_owned_article(session, user.user_id, raw, payload.content_language)
    if existing and existing.status == 'completed':
        return dict(status='reused', text_id=existing.text_id)
    quota = quota_snapshot(session, user.user_id)
    if not quota['remaining']:
        raise HTTPException(429, dict(code='daily_upload_limit', message='Your daily article slot is already in use.', **quota))
    cached = find_preparation(session, user.user_id, raw, payload.content_language, payload.reading_mode)
    if cached: return preparation_result(cached)
    uid = user.user_id
    session.commit()  # No DB transaction or upload slot held while the user reviews a proposal.
    try:
        from backend.assistants.reading_preparation import ReadingPreparationAssistant
        candidates = preparation_candidates(raw, language_code(payload.content_language), payload.reading_mode)
        response = await run_in_threadpool(ReadingPreparationAssistant().run, candidates=candidates,
            language=language_code(payload.content_language), reading_mode=payload.reading_mode,
            user_id=None, session=None)
        plan = validate_plan(raw, candidates, response, payload.content_language, payload.reading_mode)
    except Exception as error:
        raise HTTPException(502, 'AI text check failed validation or could not finish. Your text is unchanged. Retry or switch AI text check off.') from error
    row = ReadingPreparation(id=str(uuid4()), user_id=uid, source_hash=source_hash(raw),
        language=language_code(payload.content_language), reading_mode=payload.reading_mode, version=VERSION, plan=plan)
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        row = find_preparation(session, uid, raw, payload.content_language, payload.reading_mode)
        if row is None: raise
    return preparation_result(row)

@router.get("/articles")
def articles(offset: int = 0, limit: int = 50, user=Depends(get_current_user), session=Depends(get_db_session), content_language: str | None = None):
    from backend.services.learning_languages import current_language, language_filter
    content_language = current_language(session, user.user_id, content_language)
    rows = session.query(OriginalText, ReadingArticle, ReadingAnalysis, UserArticleAccess.last_opened_at).join(
        ReadingArticle, ReadingArticle.text_id == OriginalText.text_id).join(
        ReadingAnalysis, ReadingAnalysis.text_id == OriginalText.text_id).outerjoin(
        UserArticleAccess, and_(UserArticleAccess.text_id == OriginalText.text_id, UserArticleAccess.user_id == user.user_id)).filter(
        or_(ReadingArticle.visibility == "public", OriginalText.user_id == user.user_id),
        language_filter(OriginalText.language, content_language)
    ).order_by(UserArticleAccess.last_opened_at.is_(None), UserArticleAccess.last_opened_at.desc(),
               OriginalText.created_at.desc(), OriginalText.text_id.desc()).offset(max(0, offset)).limit(min(max(1, limit), 100)).all()
    return {"articles": [{"text_id": t.text_id, "title": t.text_title, "visibility": a.visibility,
             "level": a.level, "status": r.status, "created_at": t.created_at,
             "last_opened_at": opened.astimezone().isoformat() if opened else None,
             "content_language": language_code(t.language), 'study_state': study_snapshot(session, user.user_id, t.text_id),
             "preview": a.raw_text[:240], "word_count": len(a.raw_text.split())} for t, a, r, opened in rows]}

@router.post('/articles/{text_id}/open')
def open_article(text_id: int, user=Depends(get_current_user), session=Depends(get_db_session)):
    accessible(session, text_id, user.user_id)
    run = session.query(ReadingAnalysis).filter_by(text_id=text_id).one()
    if run.status != 'completed':
        raise HTTPException(409, 'Article is not ready to open')
    # Reuse the per-account access table; opening does not alter study progress.
    row = session.query(UserArticleAccess).filter_by(user_id=user.user_id, text_id=text_id).first()
    if row is None:
        try:
            with session.begin_nested():
                session.add(UserArticleAccess(user_id=user.user_id, text_id=text_id))
                session.flush()
        except IntegrityError:
            pass
        row = session.query(UserArticleAccess).filter_by(user_id=user.user_id, text_id=text_id).one()
    latest = session.query(func.max(UserArticleAccess.last_opened_at)).filter_by(user_id=user.user_id).scalar()
    row.last_opened_at = max(datetime.now(), latest + timedelta(milliseconds=1)) if latest else datetime.now()
    session.commit()
    return {'text_id': text_id, 'last_opened_at': row.last_opened_at.astimezone().isoformat()}

@router.get("/articles/{text_id}")
def detail(text_id: int, user=Depends(get_current_user), session=Depends(get_db_session)):
    accessible(session, text_id, user.user_id)
    run = session.query(ReadingAnalysis).filter_by(text_id=text_id).one()
    return article_result(session, run, user.user_id)

@router.put("/knowledge-points/{point_id}/progress")
def progress(point_id: int, payload: ProgressRequest, user=Depends(get_current_user), session=Depends(get_db_session)):
    point = session.get(ArticleKnowledgePoint, point_id)
    if point is None:
        raise HTTPException(404, "知识点不存在")
    accessible(session, point.text_id, user.user_id)
    entries = visible_entries(session, user.user_id)
    selected = next(entry for entry in entries if entry['point'].id == point_id)
    now = datetime.now()
    updated_ids = []
    for entry in entries:
        if entry['key'] != selected['key']:
            continue
        updated_ids.append(entry['point'].id)
        key = (user.user_id, entry['point'].id)
        row = session.get(UserKnowledgeProgress, key)
        if row is None:
            row = UserKnowledgeProgress(user_id=user.user_id, knowledge_point_id=entry['point'].id)
            session.add(row)
        row.status = payload.status
        row.updated_at = now
        row.mastered_at = now if payload.status == 'mastered' else None
    session.commit()
    return {'knowledge_point_id': point_id, 'knowledge_point_ids': updated_ids,
            'status': payload.status, 'updated_at': int(now.timestamp()*1000)}


class StudyRequest(BaseModel):
    status: Literal['in_progress', 'completed']
    checkpoint: dict | None = None
    revision: int = Field(default=0, ge=0)


@router.get('/articles/{text_id}/study')
def get_study(text_id: int, user=Depends(get_current_user), session=Depends(get_db_session)):
    accessible(session, text_id, user.user_id)
    return study_snapshot(session, user.user_id, text_id)


@router.put('/articles/{text_id}/study')
def put_study(text_id: int, payload: StudyRequest, user=Depends(get_current_user), session=Depends(get_db_session)):
    accessible(session, text_id, user.user_id)
    run = session.query(ReadingAnalysis).filter_by(text_id=text_id).one()
    if run.status != 'completed':
        raise HTTPException(409, 'Article analysis is not complete')
    state = write_study(session, user.user_id, text_id, payload.status, payload.checkpoint, payload.revision)
    session.commit()
    return state



@router.post("/articles/{text_id}/publish")
def publish(text_id: int, user=Depends(get_current_user), session=Depends(get_db_session)):
    if user.role != "admin":
        raise HTTPException(403, "仅管理员可发布预置文章")
    article = accessible(session, text_id, user.user_id)
    run = session.query(ReadingAnalysis).filter_by(text_id=text_id).one()
    if run.status != "completed":
        raise HTTPException(409, "仅能发布已完成分析的文章")
    article.visibility = "public"
    session.commit()
    return {"text_id": text_id, "visibility": "public"}


@router.post('/articles/{text_id}/review')
async def persistent_review(text_id: int, ui_language: str = 'English', user=Depends(get_current_user), session=Depends(get_db_session)):
    article = accessible(session, text_id, user.user_id)
    run = session.query(ReadingAnalysis).filter_by(text_id=text_id).one()
    from backend.api.reading_questions import generate
    return await generate(session, run, article, ui_language)

class GuestReviewRequest(BaseModel):
    content_language: str = Field(default='de', min_length=2, max_length=64)
    ui_language: str = Field(default='English', min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=12000)
    points: list[dict] = Field(max_length=100)
    level: Literal['A1','A2','B1','B2','C1','C2'] = 'B1'

@router.post('/guest-review')
async def guest_review(payload: GuestReviewRequest, user=Depends(get_current_user)):
    from backend.assistants.review_quiz_generator import ReviewQuizGenerator
    from backend.api.reading_questions import normalize_review_language
    questions = await run_in_threadpool(ReviewQuizGenerator(content_language=language_code(payload.content_language), ui_language=normalize_review_language(payload.ui_language)).generate, payload.text, payload.points, payload.level)
    return {'questions': questions}

@router.get("/knowledge-points")
def knowledge_points(content_language: str | None = None, user=Depends(get_current_user), session=Depends(get_db_session)):
    from backend.services.learning_languages import current_language
    catalog = knowledge_catalog(session, user.user_id, current_language(session, user.user_id, content_language))
    from backend.services.review_entities import point_review_metadata
    metadata = point_review_metadata(session, user.user_id, [point['id'] for point in catalog])
    for point in catalog:
        point.update(metadata.get(point['id'], {}))
    return {'knowledge_points': catalog}


class LocalImportRequest(BaseModel):
    source_key: str = Field(min_length=1, max_length=200)
    article: dict
    study: dict | None = None


@router.post('/local-import')
def local_import(payload: LocalImportRequest, user=Depends(get_current_user), session=Depends(get_db_session)):
    from backend.services.reading_local_import import import_local_article
    user_id = user.user_id
    try:
        return import_local_article(session, user_id, payload.source_key, payload.article, payload.study, enforce_daily_limit=True)
    except IntegrityError:
        # A second tab may import the same legacy article concurrently. The unique
        # request key fences duplicate rows; replay reads the winner's transaction.
        session.rollback()
        return import_local_article(session, user_id, payload.source_key, payload.article, payload.study, enforce_daily_limit=True)
