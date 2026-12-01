"""Idempotent session-language migration; never schedules or replays a rating."""
from collections import defaultdict
from uuid import uuid4
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from database_system.business_logic.models import ReviewSession, ReviewSessionItem, ReviewEvent, KnowledgeEntity
from backend.assistants.lexical_policy import language_code


def migrate_review_languages(engine):
    with engine.begin() as connection:
        if connection.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(78120341)'))
        inspector = inspect(connection)
        if 'review_sessions' not in inspector.get_table_names():
            return 0
        columns = {column['name'] for column in inspector.get_columns('review_sessions')}
        if 'content_language' not in columns:
            connection.execute(text('ALTER TABLE review_sessions ADD COLUMN content_language VARCHAR(16)'))
        connection.execute(text('DROP INDEX IF EXISTS uq_review_active_user'))
        migrated = 0
        with Session(bind=connection) as session:
            rows = session.query(ReviewSession).filter(
                (ReviewSession.content_language.is_(None)) | (ReviewSession.content_language == '')).all()
            for row in rows:
                groups = defaultdict(list)
                items = session.query(ReviewSessionItem, KnowledgeEntity.language).join(
                    KnowledgeEntity, KnowledgeEntity.id == ReviewSessionItem.knowledge_entity_id).filter(
                    ReviewSessionItem.session_id == row.id).order_by(ReviewSessionItem.position).all()
                for item, language in items:
                    groups[language_code(language)].append(item)
                # Keep the original URL attached to an unfinished group where possible.
                ordered = sorted(groups, key=lambda lang: (all(i.status == 'answered' for i in groups[lang]), lang))
                if not ordered:
                    row.content_language = 'de'
                for index, language in enumerate(ordered):
                    group = groups[language]
                    target = row if index == 0 else ReviewSession(id=str(uuid4()), user_id=row.user_id,
                        mode=row.mode, ui_language=row.ui_language, created_at=row.created_at)
                    target.content_language = language
                    target.total_count = len(group)
                    target.completed_count = sum(item.status == 'answered' for item in group)
                    target.status = 'completed' if target.completed_count == len(group) else 'in_progress'
                    target.completed_at = (row.completed_at or max(
                        (i.answered_at or row.created_at for i in group))) if target.status == 'completed' else None
                    session.add(target)
                    session.flush()
                    # Moving to a new session preserves item IDs, snapshots, ratings and timestamps.
                    if index:
                        for position, item in enumerate(group):
                            item.session_id = target.id
                            item.position = position
                            session.query(ReviewEvent).filter_by(session_item_id=item.id).update(
                                {ReviewEvent.session_id: target.id}, synchronize_session=False)
                        session.flush()
                    # Original positions may contain gaps; order remains stable and valid.
                migrated += 1
            session.flush()
        index = next(i for i in ReviewSession.__table__.indexes if i.name == 'uq_review_active_user_language')
        index.create(connection, checkfirst=True)
        return migrated
