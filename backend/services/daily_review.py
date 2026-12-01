"""Transactional cross-article review. Model generation never runs in this service."""
from copy import deepcopy
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import case, exists, func, or_, select
from backend.services.review_scheduler import schedule, utc, iso, RATINGS
from backend.services.review_entities import lock_user, expose_point, state_snapshot
from backend.services.learning_languages import language_filter, normalize_language
from database_system.business_logic.models import (
    KnowledgeEntity, KnowledgePointEntity, KnowledgeOccurrence, UserKnowledgeState,
    ReviewSession, ReviewSessionItem, ReviewEvent, ReadingQuestion, ReadingQuestionSet,
    ArticleKnowledgePoint, OriginalText, ReadingArticle, ReadingAnalysis, Sentence,
)

SESSION_SIZE = 10


def eligible_states(session, user_id, content_language=None):
    accessible_source = exists(select(KnowledgePointEntity.knowledge_point_id).join(
        ArticleKnowledgePoint, ArticleKnowledgePoint.id == KnowledgePointEntity.knowledge_point_id).join(
        OriginalText, OriginalText.text_id == ArticleKnowledgePoint.text_id).join(
        ReadingArticle, ReadingArticle.text_id == OriginalText.text_id).join(
        KnowledgeOccurrence, KnowledgeOccurrence.knowledge_point_id == ArticleKnowledgePoint.id).where(
        KnowledgePointEntity.knowledge_entity_id == UserKnowledgeState.knowledge_entity_id,
        or_(OriginalText.user_id == user_id, ReadingArticle.visibility == 'public')))
    query = session.query(UserKnowledgeState).filter(
        UserKnowledgeState.user_id == user_id, UserKnowledgeState.is_archived.is_(False),
        UserKnowledgeState.is_excluded.is_(False), accessible_source)
    if content_language:
        query = query.join(KnowledgeEntity).filter(language_filter(KnowledgeEntity.language, content_language))
    return query


def due_states(session, user_id, now=None, content_language=None):
    # Oldest timestamp first; exact ties prefer relearning, learning, new, review,
    # then lapses and stable entity ID. Unselected due dates are never rewritten.
    priority = case({'relearning': 0, 'learning': 1, 'new': 2, 'review': 3},
                    value=UserKnowledgeState.review_state, else_=4)
    already_answered = select(ReviewSessionItem.knowledge_entity_id).join(ReviewSession).where(
        ReviewSession.user_id == user_id, ReviewSession.status == 'in_progress',
        ReviewSessionItem.status == 'answered')
    return eligible_states(session, user_id, content_language).filter(UserKnowledgeState.next_review_at <= utc(now),
        ~UserKnowledgeState.knowledge_entity_id.in_(already_answered)).order_by(
        UserKnowledgeState.next_review_at, priority, UserKnowledgeState.lapse_count.desc(),
        UserKnowledgeState.knowledge_entity_id)


def active_session(session, user_id, content_language=None):
    query = session.query(ReviewSession).filter_by(user_id=user_id, status='in_progress')
    if content_language:
        query = query.filter(ReviewSession.content_language == normalize_language(content_language))
    return query.first()


def completed_sessions(session, user_id, content_language=None):
    query = session.query(ReviewSession).filter_by(user_id=user_id, status='completed')
    if content_language:
        query = query.filter(ReviewSession.content_language == normalize_language(content_language))
    return query.order_by(ReviewSession.completed_at.desc(), ReviewSession.id)


def owned_session(session, user_id, session_id):
    row = session.query(ReviewSession).filter_by(id=session_id, user_id=user_id).first()
    if row is None:
        raise HTTPException(404, 'Review session not found')
    return row


def item_snapshot(item, include_answer=False):
    data = deepcopy(item.question_snapshot)
    if not include_answer:
        data.pop('answer', None)
        # Example notes may themselves explain the answer. The source sentence
        # can ground the prompt, but explanatory context belongs after reveal.
        if isinstance(data.get('source'), dict):
            data['source'].pop('examples', None)
    return dict(id=item.id, knowledge_entity_id=item.knowledge_entity_id, position=item.position,
        status=item.status, rating=item.rating, revealed_at=iso(item.revealed_at),
        answered_at=iso(item.answered_at), question=data)


def session_snapshot(session, row):
    items = session.query(ReviewSessionItem).filter_by(session_id=row.id).order_by(ReviewSessionItem.position).all()
    current = next((item for item in items if item.status == 'pending'), None)
    return dict(id=row.id, status=row.status, mode=row.mode, ui_language=row.ui_language, content_language=row.content_language,
        total_count=row.total_count, completed_count=row.completed_count,
        remaining_count=row.total_count - row.completed_count, created_at=iso(row.created_at),
        completed_at=iso(row.completed_at),
        # Reveal survives refresh. Other unanswered items never leak answers.
        current_item=item_snapshot(current, bool(current.revealed_at)) if current else None,
        items=[dict(id=i.id, knowledge_entity_id=i.knowledge_entity_id, position=i.position,
                    status=i.status, rating=i.rating) for i in items])


def summary(session, user_id, now=None, content_language=None):
    now = utc(now)
    due = due_states(session, user_id, now, content_language)
    due_count = due.count()
    active = active_session(session, user_id, content_language)
    selected = due.limit(SESSION_SIZE).all()
    if active:
        selected_ids = [entity_id for entity_id, in session.query(ReviewSessionItem.knowledge_entity_id).filter_by(
            session_id=active.id, status='pending')]
        selected_count = len(selected_ids)
        # An active batch remains fixed even if an Article Review reschedules an item.
        overlap = due.filter(UserKnowledgeState.knowledge_entity_id.in_(selected_ids)).count()
        remaining = max(0, due_count - overlap)
    else:
        selected_ids = [state.knowledge_entity_id for state in selected]
        selected_count = len(selected_ids)
        remaining = max(0, due_count - selected_count)
    counts = dict(session.query(KnowledgeEntity.kind, func.count(KnowledgeEntity.id)).filter(
        KnowledgeEntity.id.in_(selected_ids)).group_by(KnowledgeEntity.kind).all())
    due_counts = dict(session.query(KnowledgeEntity.kind, func.count(KnowledgeEntity.id)).join(
        UserKnowledgeState, UserKnowledgeState.knowledge_entity_id == KnowledgeEntity.id).filter(
        UserKnowledgeState.user_id == user_id, UserKnowledgeState.knowledge_entity_id.in_(
            due.with_entities(UserKnowledgeState.knowledge_entity_id).order_by(None).scalar_subquery())
        ).group_by(KnowledgeEntity.kind).all())
    next_due = eligible_states(session, user_id, content_language).filter(UserKnowledgeState.next_review_at > now).with_entities(
        func.min(UserKnowledgeState.next_review_at)).scalar()
    latest = completed_sessions(session, user_id, content_language).first()
    return dict(content_language=content_language, total_due=due_count, selected_count=selected_count, remaining_count=remaining,
        selected_counts={'grammar': counts.get('grammar', 0), 'vocabulary': counts.get('vocabulary', 0)},
        due_counts={'grammar': due_counts.get('grammar', 0), 'vocabulary': due_counts.get('vocabulary', 0)},
        estimated_seconds={'min': selected_count * 30, 'max': selected_count * 45},
        active_session=session_snapshot(session, active) if active else None,
        next_due_at=iso(next_due), random_available_count=eligible_states(session, user_id, content_language).count(),
        can_start_random=not active and due_count == 0 and eligible_states(session, user_id, content_language).first() is not None,
        queue_status='in_progress' if active else 'due' if due_count else 'all_caught_up',
        last_completed_session=dict(id=latest.id, mode=latest.mode, total_count=latest.total_count,
            completed_at=iso(latest.completed_at)) if latest else None)


def question_snapshot(session, user_id, entity_id, ui_language):
    from backend.api.reading_questions import VERSION
    sources = session.query(ArticleKnowledgePoint, OriginalText, KnowledgeOccurrence, Sentence).join(
        KnowledgePointEntity, KnowledgePointEntity.knowledge_point_id == ArticleKnowledgePoint.id).join(
        OriginalText, OriginalText.text_id == ArticleKnowledgePoint.text_id).join(
        ReadingArticle, ReadingArticle.text_id == OriginalText.text_id).join(
        KnowledgeOccurrence, KnowledgeOccurrence.knowledge_point_id == ArticleKnowledgePoint.id).join(
        Sentence, Sentence.id == KnowledgeOccurrence.sentence_id).filter(
        KnowledgePointEntity.knowledge_entity_id == entity_id,
        or_(OriginalText.user_id == user_id, ReadingArticle.visibility == 'public')).order_by(
        ArticleKnowledgePoint.id.desc(), Sentence.sentence_id).all()
    if not sources:
        raise HTTPException(409, 'No accessible source occurrence for this knowledge item')
    by_point = {}
    for source in sources:
        by_point.setdefault(source[0].id, source)
    questions = session.query(ReadingQuestion).join(ReadingQuestionSet).filter(
        ReadingQuestion.knowledge_point_id.in_(by_point), ReadingQuestionSet.ui_language == ui_language,
        ReadingQuestionSet.generation_version == VERSION).order_by(ReadingQuestion.id.desc()).all()
    def valid(q):
        point = by_point[q.knowledge_point_id][0]
        expected = f"{'grammar' if point.kind == 'grammar' else 'vocab'}:{point.id}"
        return (q.payload.get('related_knowledge_point_ids') == [expected]
            and isinstance(q.payload.get('options'), list) and q.payload['options']
            and type(q.payload.get('correct_answer')) is int
            and 0 <= q.payload['correct_answer'] < len(q.payload['options']))
    question = next((q for q in questions if valid(q)), None)
    point, article, occurrence, sentence = by_point[question.knowledge_point_id] if question else sources[0]
    payload = point.payload
    title = str(payload.get('display_name') or payload.get('vocab_body') or '')
    # Keep source and answer together in a durable snapshot. Never pull another
    # article's context from a canonical entity's representative definition.
    source = dict(text_id=point.text_id, title=article.text_title, sentence_id=sentence.sentence_id,
                  sentence_body=sentence.sentence_body, examples=occurrence.payload['examples'])
    from backend.assistants.lexical_policy import language_code
    source['content_language'] = language_code(article.language)
    if question:
        data = question.payload
        return dict(question_id=f'rq:{question.id}', knowledge_point_id=point.id,
            title=title, title_segments=payload.get('title_segments'),
            question_type=data.get('question_type'), question=data.get('question', ''),
            options=deepcopy(data['options']), source=source, answer=dict(
                correct_answer=data['correct_answer'], explanation=data.get('explanation', ''),
                knowledge_explanation=payload.get('explanation', '')))
    # A point without a cached MCQ is still recallable. This deterministic fallback
    # uses the existing definition/context and never asks an AI to generate a quiz.
    stem = f'What does “**{title}**” mean or express?' if ui_language == 'English' else f'“**{title}**”表示什么含义或用法？'
    return dict(question_id=None, knowledge_point_id=point.id, title=title,
        title_segments=payload.get('title_segments'), question_type='recall', question=stem,
        options=[], source=source, answer=dict(explanation=payload.get('explanation', '')))


def start_session(session, user_id, mode='due', ui_language='English', now=None, content_language=None):
    from backend.api.reading_questions import normalize_review_language
    now = utc(now)
    ui_language = normalize_review_language(ui_language)
    if mode not in ('due', 'random'):
        raise HTTPException(422, 'Invalid review mode')
    lock_user(session, user_id)
    # Older internal callers omit the scope. Choose one language, never a mixed batch.
    if not content_language:
        existing = active_session(session, user_id)
        first = eligible_states(session, user_id).order_by(UserKnowledgeState.knowledge_entity_id).first()
        content_language = existing.content_language if existing else (
            session.get(KnowledgeEntity, first.knowledge_entity_id).language if first else 'de')
    content_language = normalize_language(content_language)
    active = active_session(session, user_id, content_language)
    if active:
        return dict(session=session_snapshot(session, active), resumed=True)
    due = due_states(session, user_id, now, content_language)
    if mode == 'random':
        if due.first() is not None:
            raise HTTPException(409, 'Finish due reviews before starting random review')
        candidates = eligible_states(session, user_id, content_language)
        latest = completed_sessions(session, user_id, content_language).first()
        recent = [eid for eid, in session.query(ReviewSessionItem.knowledge_entity_id).filter_by(
            session_id=latest.id)] if latest else []
        selected = candidates.filter(~UserKnowledgeState.knowledge_entity_id.in_(recent)).order_by(
            func.random()).limit(SESSION_SIZE).all()
        # Prefer fresh items; a small collection can still supply a full batch.
        if len(selected) < SESSION_SIZE:
            ids = [s.knowledge_entity_id for s in selected]
            selected += candidates.filter(~UserKnowledgeState.knowledge_entity_id.in_(ids)).order_by(
                func.random()).limit(SESSION_SIZE - len(selected)).all()
    else:
        selected = due.limit(SESSION_SIZE).all()
    if not selected:
        return dict(session=None, resumed=False, summary=summary(session, user_id, now, content_language))
    row = ReviewSession(id=str(uuid4()), user_id=user_id, mode=mode, status='in_progress',
        ui_language=ui_language, content_language=content_language, total_count=len(selected), completed_count=0, created_at=now)
    session.add(row)
    session.flush()  # partial unique index is a second line of concurrency protection
    for position, state in enumerate(selected):
        session.add(ReviewSessionItem(session_id=row.id, knowledge_entity_id=state.knowledge_entity_id,
            position=position, status='pending', question_snapshot=question_snapshot(
                session, user_id, state.knowledge_entity_id, ui_language)))
    session.flush()
    return dict(session=session_snapshot(session, row), resumed=False)


def get_current_item(session, row, item_id):
    item = session.query(ReviewSessionItem).filter_by(id=item_id, session_id=row.id).first()
    if item is None:
        raise HTTPException(404, 'Review item not found')
    return item


def require_current(session, row, item):
    current = session.query(ReviewSessionItem).filter_by(session_id=row.id, status='pending').order_by(
        ReviewSessionItem.position).first()
    if row.status != 'in_progress' or current is None or current.id != item.id:
        raise HTTPException(409, 'Answer the current unfinished item first')


def reveal(session, user_id, session_id, item_id, now=None):
    lock_user(session, user_id)
    row = owned_session(session, user_id, session_id)
    item = get_current_item(session, row, item_id)
    if item.status != 'answered':
        require_current(session, row, item)
        if item.revealed_at is None:
            item.revealed_at = utc(now)
            session.flush()
    return item_snapshot(item, True)


def event_snapshot(event):
    return dict(id=event.id, knowledge_entity_id=event.knowledge_entity_id, source=event.source,
        session_id=event.session_id, rating=event.rating, previous_state=event.previous_state,
        new_state=event.new_state, previous_interval=event.previous_interval,
        new_interval=event.new_interval, reviewed_at=iso(event.reviewed_at),
        previous_due_at=iso(event.previous_due_at), next_due_at=iso(event.next_due_at))


def record_rating(session, state, rating, source, submission_key, now=None, **extra):
    now = utc(now)
    result = schedule(state.review_state, state.interval_days, state.consecutive_successes,
                      state.lapse_count, rating, now)
    event = ReviewEvent(user_id=state.user_id, knowledge_entity_id=state.knowledge_entity_id,
        source=source, submission_key=submission_key, rating=rating, previous_state=state.review_state,
        new_state=result.review_state, previous_interval=state.interval_days,
        new_interval=result.interval_days, reviewed_at=now, previous_due_at=state.next_review_at,
        next_due_at=result.next_review_at, **extra)
    session.add(event)
    state.review_state = result.review_state
    state.interval_days = result.interval_days
    state.consecutive_successes = result.consecutive_successes
    state.lapse_count = result.lapse_count
    state.next_review_at = result.next_review_at
    state.last_reviewed_at = now
    state.last_rating = rating
    state.review_count += 1
    state.updated_at = now
    session.flush()
    return event


def answer(session, user_id, session_id, item_id, rating, now=None):
    if rating not in RATINGS:
        raise HTTPException(422, 'Invalid review rating')
    lock_user(session, user_id)
    row = owned_session(session, user_id, session_id)
    item = get_current_item(session, row, item_id)
    if item.status == 'answered':
        if item.rating != rating:
            raise HTTPException(409, 'This item already has a different rating')
        event = session.query(ReviewEvent).filter_by(session_item_id=item.id).one()
        return dict(session=session_snapshot(session, row), event=event_snapshot(event), idempotent=True)
    require_current(session, row, item)
    if item.revealed_at is None:
        raise HTTPException(409, 'Reveal the answer before rating your recall')
    state = session.get(UserKnowledgeState, (user_id, item.knowledge_entity_id))
    now = utc(now)
    event = record_rating(session, state, rating, 'daily_review', f'daily:{item.id}', now,
                          session_id=row.id, session_item_id=item.id)
    item.status, item.rating, item.answered_at = 'answered', rating, now
    row.completed_count += 1
    if row.completed_count == row.total_count:
        row.status, row.completed_at = 'completed', now
    session.flush()
    return dict(session=session_snapshot(session, row), event=event_snapshot(event),
                knowledge_state=state_snapshot(state), idempotent=False)


def complete(session, user_id, session_id, now=None):
    lock_user(session, user_id)
    row = owned_session(session, user_id, session_id)
    if session.query(ReviewSessionItem).filter_by(session_id=row.id, status='pending').first():
        raise HTTPException(409, 'Finish every item before completing this session')
    if row.status != 'completed':
        row.status, row.completed_at = 'completed', utc(now)
        session.flush()
    return dict(session=session_snapshot(session, row), summary=summary(session, user_id, now, row.content_language))


def article_answer(session, user_id, text_id, question_id, selected_answer, attempt_id, now=None):
    from backend.api.reading_routes import accessible
    accessible(session, text_id, user_id)
    lock_user(session, user_id)
    question = session.query(ReadingQuestion).join(ReadingQuestionSet).join(ReadingAnalysis).filter(
        ReadingQuestion.id == question_id, ReadingAnalysis.text_id == text_id).first()
    if question is None:
        raise HTTPException(404, 'Article review question not found')
    options = question.payload.get('options', [])
    correct = question.payload.get('correct_answer')
    if type(correct) is not int or not 0 <= correct < len(options) or not 0 <= selected_answer < len(options):
        raise HTTPException(422, 'Invalid answer option')
    key = f'article:{attempt_id}:{question_id}'
    existing = session.query(ReviewEvent).filter_by(user_id=user_id, submission_key=key).first()
    if existing:
        if existing.question_id != question_id or existing.selected_answer != selected_answer:
            raise HTTPException(409, 'This attempt already has another answer')
        return dict(event=event_snapshot(existing), idempotent=True)
    point = session.get(ArticleKnowledgePoint, question.knowledge_point_id)
    expected = f"{'grammar' if point.kind == 'grammar' else 'vocab'}:{point.id}" if point else None
    # General comprehension and ambiguous/multiple-entity assessments cannot update
    # every extracted point from an overall score.
    if point is None or point.text_id != text_id or question.payload.get('related_knowledge_point_ids') != [expected]:
        return dict(event=None, ignored=True, reason='not_entity_specific')
    from backend.services.review_entities import index_point
    index_point(session, point)
    occurrence = session.query(KnowledgeOccurrence, Sentence).join(Sentence).filter(
        KnowledgeOccurrence.knowledge_point_id == point.id).order_by(Sentence.sentence_id).first()
    if not occurrence:
        return dict(event=None, ignored=True, reason='no_valid_source')
    # An explicit entity-specific Article Review answer is an actual encounter in
    # the Reading workflow, including old articles with no historical exposure log.
    state = expose_point(session, user_id, point, occurrence[1].sentence_id, now)
    rating = 'remembered' if selected_answer == correct else 'forgot'
    event = record_rating(session, state, rating, 'article_review', key, now,
                          question_id=question.id, selected_answer=selected_answer)
    return dict(event=event_snapshot(event), knowledge_state=state_snapshot(state), idempotent=False)
