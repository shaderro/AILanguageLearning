"""Add Daily Review tables and canonical links without inventing past exposure.

Run: .venv/Scripts/python -m scripts.migrations.migrate_daily_review
Safe to run repeatedly. Uses the same ENV/database configuration as the API.
"""
from database_system.business_logic.models import Base
from database_system.database_manager import get_database_manager
from backend.services.review_entities import backfill_entities
from backend.services.review_language_migration import migrate_review_languages


def migrate(manager):
    with manager.get_session() as session:
        Base.metadata.create_all(session.get_bind())
        migrate_review_languages(session.get_bind())
        count = backfill_entities(session)
        session.commit()
        return count


if __name__ == '__main__':
    from backend.config import ENV
    print(f'Daily Review migration complete: {migrate(get_database_manager(ENV))} existing points indexed; no exposure/history inferred.')
