"""Per-user study checkpoints. Completion is terminal; replay sessions are ephemeral."""
from copy import deepcopy
from datetime import datetime
import json

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from database_system.business_logic.models import UserReadingStudy, ReadingAnalysis

VIEWS = {'prepView', 'readingView', 'quizView'}
CHECKPOINT_FIELDS = {
    'view', 'cardIndex', 'expanded', 'sentenceIndex', 'activePointOffset', 'readingExpanded',
    'furthestSentenceIndex', 'known', 'learningIds', 'answers', 'confirmedAnswers', 'quizIndex',
    'quizPhase', 'reviewQuestions', 'reviewQueue', 'reviewQueueIndex', 'reviewOriginalAnswers',
    'quizOptionOrders', 'uiLanguage',
}


def study_snapshot(session, user_id, text_id):
    row = session.get(UserReadingStudy, (user_id, text_id))
    if row is None:
        return {'status': 'not_started', 'checkpoint': None, 'revision': 0}
    return {'status': row.status, 'checkpoint': deepcopy(row.checkpoint) if row.status == 'in_progress' else None,
            'revision': row.revision, 'completed_at': row.completed_at.isoformat() if row.completed_at else None}


def clean_checkpoint(session, text_id, value):
    if not isinstance(value, dict) or value.get('view') not in VIEWS:
        raise HTTPException(422, 'Invalid study stage')
    if len(json.dumps(value, ensure_ascii=False)) > 150000:
        raise HTTPException(422, 'Study checkpoint is too large')
    result = {key: deepcopy(value[key]) for key in CHECKPOINT_FIELDS if key in value}
    for key in ('known', 'learningIds', 'confirmedAnswers', 'reviewQuestions', 'reviewQueue', 'quizOptionOrders'):
        if key in result and not isinstance(result[key], list):
            raise HTTPException(422, f'Invalid checkpoint {key}')
    for key in ('answers', 'reviewOriginalAnswers'):
        if result.get(key) is not None and not isinstance(result[key], dict):
            raise HTTPException(422, f'Invalid checkpoint {key}')
    run = session.query(ReadingAnalysis).filter_by(text_id=text_id).one()
    data = run.result_json or {}
    counts = {'cardIndex': len(data.get('vocab_knowledge_points', [])) + len(data.get('grammar_knowledge_points', [])),
              'sentenceIndex': len(data.get('sentences', [])), 'furthestSentenceIndex': max(0, len(data.get('sentences', [])) - 1),
              'quizIndex': len(result.get('reviewQuestions') or []), 'activePointOffset': 100,
              'reviewQueueIndex': len(result.get('reviewQueue') or [])}
    for key, maximum in counts.items():
        value = result.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
            raise HTTPException(422, f'Invalid checkpoint {key}')
        result[key] = value
    return result


def write_study(session, user_id, text_id, status, checkpoint=None, revision=0):
    # Insert under a savepoint to handle two first writes without rolling back the caller.
    row = session.get(UserReadingStudy, (user_id, text_id))
    if row is not None and row.status == 'completed':
        return study_snapshot(session, user_id, text_id)
    if status not in {'in_progress', 'completed'}:
        raise HTTPException(422, 'Invalid study status')
    checkpoint = clean_checkpoint(session, text_id, checkpoint) if status == 'in_progress' else None
    if row is None:
        try:
            with session.begin_nested():
                session.add(UserReadingStudy(user_id=user_id, text_id=text_id))
                session.flush()
        except IntegrityError:
            pass
    session.expire_all()
    row = session.get(UserReadingStudy, (user_id, text_id))
    if row.status == 'completed':
        return study_snapshot(session, user_id, text_id)
    values = {'status': status, 'updated_at': datetime.now(), 'revision': UserReadingStudy.revision + 1}
    if status == 'completed':
        values.update(checkpoint=None, completed_at=datetime.now())
    else:
        values['checkpoint'] = checkpoint
    query = session.query(UserReadingStudy).filter_by(user_id=user_id, text_id=text_id).filter(UserReadingStudy.status != 'completed')
    if status != 'completed':
        query = query.filter(UserReadingStudy.revision == revision)
    changed = query.update(values, synchronize_session=False)
    session.flush()
    session.expire_all()
    state = study_snapshot(session, user_id, text_id)
    if not changed and state['status'] != 'completed':
        raise HTTPException(409, {'message': 'Study state changed in another session', 'study_state': state})
    return state
