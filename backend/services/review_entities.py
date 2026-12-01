"""Canonical knowledge, article-local occurrences, and explicit first exposure.

Indexing an extracted point never enrolls it in a user's review queue. Historical
points without semantic keys use a conservative identity; no AI or title keyword
heuristics run during migration. Existing IDs and source content are preserved.
"""
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
import json
import unicodedata

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from backend.assistants.lexical_policy import language_code, lexical_identity
from backend.data_managers.canonical_key_generator import generate_canonical_key
from backend.services.reading_lexical import normalized_payload, hydrate_source_examples
from backend.services.review_scheduler import utc, iso
from database_system.business_logic.models import (
    User, OriginalText, Sentence, ReadingArticle, ArticleKnowledgePoint,
    KnowledgeEntity, KnowledgePointEntity, KnowledgeOccurrence, UserKnowledgeState,
)


def lock_user(session, user_id):
    # A real write serializes mutations for one user in PostgreSQL and SQLite.
    # SQLite ignores SELECT FOR UPDATE. Never commit until the full operation is done.
    if not session.query(User).filter_by(user_id=user_id).update(
            {User.user_id: User.user_id}, synchronize_session=False):
        raise HTTPException(404, 'User not found')


def identity_for(point, language):
    language = language_code(language)
    payload = normalized_payload(point.payload, language, point.kind == 'grammar')
    if point.kind != 'grammar':
        identity = lexical_identity(payload, language)
        if identity:
            return identity, 'vocabulary', language, payload
    else:
        category, subtype = payload.get('canonical_category'), payload.get('canonical_subtype')
        key = payload.get('canonical_key')
        # Re-normalize the language prefix using the established grammar generator.
        if (not category or not subtype) and isinstance(key, str) and len(key.split('::')) == 3:
            _, category, subtype = key.split('::')
        if category and subtype:
            try:
                key = generate_canonical_key(language, category, subtype)
                return 'grammar:' + key, 'grammar', language, payload
            except ValueError:
                pass
    title = payload.get('display_name') or payload.get('vocab_body')
    title = unicodedata.normalize('NFC', ' '.join(str(title or '').split()))
    # Missing metadata cannot justify merging unrelated concepts. Exact normalized
    # titles are a backward-compatible fallback, always scoped to kind and language.
    kind = 'grammar' if point.kind == 'grammar' else 'vocabulary'
    return 'legacy:' + json.dumps([language, kind, title or f'point:{point.id}'], ensure_ascii=False), kind, language, payload


def index_point(session, point):
    link = session.get(KnowledgePointEntity, point.id)
    if link:
        return link.knowledge_entity_id
    try:
        with session.begin_nested():
            return _index_point(session, point)
    except IntegrityError:
        # Two users/workers can index the same historical occurrence at once.
        # Keep the winning link instead of duplicating or rewriting its identity.
        link = session.get(KnowledgePointEntity, point.id)
        if link is None:
            raise
        return link.knowledge_entity_id


def _index_point(session, point):
    link = session.get(KnowledgePointEntity, point.id)
    if link:
        return link.knowledge_entity_id
    article = session.get(OriginalText, point.text_id)
    identity, kind, language, payload = identity_for(point, article.language)
    digest = sha256(identity.encode('utf-8')).hexdigest()
    entity = session.query(KnowledgeEntity).filter_by(identity_hash=digest).first()
    if entity is None:
        try:
            with session.begin_nested():
                entity = KnowledgeEntity(identity_hash=digest, identity=identity, kind=kind,
                    language=language, title=str(payload.get('display_name') or payload.get('vocab_body') or ''))
                session.add(entity)
                session.flush()
        except IntegrityError:
            entity = session.query(KnowledgeEntity).filter_by(identity_hash=digest).one()
    if entity.identity != identity:
        raise ValueError('Knowledge identity hash collision')
    session.add(KnowledgePointEntity(knowledge_point_id=point.id, knowledge_entity_id=entity.id))
    sentence_rows = {row.sentence_id: row for row in session.query(Sentence).filter_by(text_id=point.text_id)}
    reading = session.get(ReadingArticle, point.text_id)
    safe = hydrate_source_examples(payload, {sid: row.sentence_body for sid, row in sentence_rows.items()},
                                   point.text_id, reading.raw_text)
    # More than one anchor in a sentence belongs in the same occurrence payload.
    examples = {}
    for example in safe.get('examples', []):
        row = sentence_rows.get(example.get('sentence_id'))
        if row is not None and example.get('source_validated'):
            examples.setdefault(row.id, []).append(deepcopy(example))
    for sentence_pk, occurrences in examples.items():
        session.add(KnowledgeOccurrence(knowledge_entity_id=entity.id, knowledge_point_id=point.id,
                                       sentence_id=sentence_pk, payload={'examples': occurrences}))
    session.flush()
    return entity.id


def expose_point(session, user_id, point, sentence_id, now=None):
    """Caller checks article access and holds the user mutation lock."""
    entity_id = index_point(session, point)
    sentence = session.query(Sentence).filter_by(text_id=point.text_id, sentence_id=sentence_id).first()
    if sentence is None or session.query(KnowledgeOccurrence.id).filter_by(
            knowledge_point_id=point.id, sentence_id=sentence.id).first() is None:
        raise HTTPException(422, 'Knowledge point does not occur in this article sentence')
    state = session.get(UserKnowledgeState, (user_id, entity_id))
    if state is None:
        now = utc(now)
        state = UserKnowledgeState(user_id=user_id, knowledge_entity_id=entity_id, review_state='new',
            first_seen_at=now, next_review_at=now + timedelta(days=1), interval_days=1,
            consecutive_successes=0, review_count=0, lapse_count=0, created_at=now, updated_at=now)
        session.add(state)
        session.flush()
    return state


def state_snapshot(state):
    if state is None:
        return None
    return dict(knowledge_entity_id=state.knowledge_entity_id, review_state=state.review_state,
        first_seen_at=iso(state.first_seen_at), last_reviewed_at=iso(state.last_reviewed_at),
        next_review_at=iso(state.next_review_at), interval_days=state.interval_days,
        consecutive_successes=state.consecutive_successes, review_count=state.review_count,
        lapse_count=state.lapse_count, last_rating=state.last_rating,
        is_archived=state.is_archived, is_excluded=state.is_excluded)


def point_review_metadata(session, user_id, point_ids):
    rows = session.query(KnowledgePointEntity, UserKnowledgeState).outerjoin(UserKnowledgeState,
        (UserKnowledgeState.knowledge_entity_id == KnowledgePointEntity.knowledge_entity_id) &
        (UserKnowledgeState.user_id == user_id)).filter(KnowledgePointEntity.knowledge_point_id.in_(point_ids)).all()
    return {link.knowledge_point_id: {'knowledge_entity_id': link.knowledge_entity_id,
            'review_state': state.review_state if state else None,
            'review_memory': state_snapshot(state)} for link, state in rows}


def backfill_entities(session):
    """Idempotent additive migration: no guessed exposure/mastery/recall history."""
    count = 0
    points = session.query(ArticleKnowledgePoint).outerjoin(KnowledgePointEntity,
        KnowledgePointEntity.knowledge_point_id == ArticleKnowledgePoint.id).filter(
        KnowledgePointEntity.knowledge_point_id.is_(None)).order_by(ArticleKnowledgePoint.id).all()
    for point in points:
        index_point(session, point)
        count += 1
    session.flush()
    return count
