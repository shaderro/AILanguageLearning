"""Shared supported languages and portable SQL filtering for historical language names."""
import json
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import func, or_

LANGUAGES = json.loads((Path(__file__).resolve().parents[2] /
    'frontend/my-web-ui/public/analyze-text/languages.json').read_text(encoding='utf-8'))
ALIASES = {str(alias).lower(): row['code'] for row in LANGUAGES
           for alias in [row['code'], row['name'], row['legacy'], *row['aliases']]}


def normalize_language(value):
    raw = str(value or '').strip().lower().replace('_', '-')
    code = ALIASES.get(raw) or ALIASES.get(raw.split('-')[0])
    if not code:
        raise HTTPException(422, 'Unsupported learning language')
    return code


def language_filter(column, value):
    code = normalize_language(value)
    normalized = func.lower(func.replace(func.trim(column), '_', '-'))
    return or_(normalized.in_([alias for alias, lang in ALIASES.items() if lang == code]),
               normalized.like(code + '-%'))


def current_language(session, user_id, requested=None):
    from database_system.business_logic.models import User
    if requested is not None:
        return normalize_language(requested)
    user = session.get(User, user_id)
    candidates = [user.content_language, *(user.languages_list or []), 'de']
    for value in candidates:
        if value:
            try:
                return normalize_language(value)
            except HTTPException:
                continue
    return 'de'
