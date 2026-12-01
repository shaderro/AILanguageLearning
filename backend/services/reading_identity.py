"""Content identity for article creation; titles and learning settings are metadata."""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from backend.assistants.lexical_policy import language_code
from database_system.business_logic.models import (
    OriginalText, ReadingArticle, ReadingAnalysis, ReadingArticleKey, UserReadingStudy,
)


def normalized_article_text(text):
    # Preserve case, punctuation and meaningful line breaks (poems/lyrics).
    text = unicodedata.normalize('NFC', text).replace('\r\n', '\n').replace('\r', '\n')
    return '\n'.join(re.sub(r'[^\S\n]+', ' ', line.strip()) for line in text.split('\n')).strip()


def article_content_hash(text, language):
    key = json.dumps([language_code(language), normalized_article_text(text)], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(key.encode('utf-8')).hexdigest()


def find_owned_article(session, user_id, raw, language):
    digest = article_content_hash(raw, language)
    key = session.get(ReadingArticleKey, (user_id, digest))
    if key:
        return session.query(ReadingAnalysis).filter_by(text_id=key.text_id, user_id=user_id).one()
    # Legacy records need no destructive backfill. Prefer a finished article when
    # historical copies exist, so reuse cannot discard a user's completion state.
    rows = session.query(ReadingAnalysis, ReadingArticle, OriginalText, UserReadingStudy).join(
        ReadingArticle, ReadingArticle.text_id == ReadingAnalysis.text_id).join(
        OriginalText, OriginalText.text_id == ReadingArticle.text_id).outerjoin(
        UserReadingStudy, (UserReadingStudy.text_id == ReadingArticle.text_id) & (UserReadingStudy.user_id == user_id)
    ).filter(ReadingAnalysis.user_id == user_id, OriginalText.user_id == user_id).all()
    matches = [(run, study) for run, article, text, study in rows
               if article_content_hash(article.raw_text, text.language) == digest]
    if not matches:
        return None
    return max(matches, key=lambda pair: (
        {'completed': 3, 'processing': 2, 'failed': 1}.get(pair[0].status, 0),
        bool(pair[1] and pair[1].status == 'completed'), pair[0].created_at, pair[0].text_id,
    ))[0]


def acquire_article(session, user_id, raw, language, title, level, request_key, reading_mode='paragraph', ui_language='English', enforce_daily_limit=False):
    """Claim the content key transactionally; losing workers reuse the winner."""
    digest = article_content_hash(raw, language)
    for _ in range(3):
        if enforce_daily_limit:
            from backend.services.review_entities import lock_user
            lock_user(session, user_id)
            session.expire_all()
        run = find_owned_article(session, user_id, raw, language)
        if run:
            if session.get(ReadingArticleKey, (user_id, digest)) is None:
                session.add(ReadingArticleKey(user_id=user_id, content_hash=digest, text_id=run.text_id))
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    continue
            # Failed analyses retry on the SAME article ID. A fresh request key
            # fences late results from the previous attempt.
            retryable = (run.status == 'failed' or
                         (run.status == 'processing' and run.created_at < datetime.now()-timedelta(minutes=15)))
            if retryable:
                if enforce_daily_limit:
                    from backend.services.reading_upload_limit import reserve_upload, bind_upload
                    slot = reserve_upload(session, user_id)
                claimed = session.query(ReadingAnalysis).filter_by(id=run.id, request_key=run.request_key, status=run.status).update(
                    dict(status='processing', request_key=request_key, created_at=datetime.now(), error_message=None,
                         result_json={'reading_mode': reading_mode, 'ui_language': ui_language}), synchronize_session=False)
                if claimed:
                    session.get(OriginalText, run.text_id).processing_status = 'processing'
                    session.get(ReadingArticle, run.text_id).level = level
                    if enforce_daily_limit:
                        session.expire(run)
                        bind_upload(session, slot, run)
                    session.commit(); session.expire_all()
                    return session.get(ReadingAnalysis, run.id), True
                session.rollback()
                continue
            return run, False
        if enforce_daily_limit:
            from backend.services.reading_upload_limit import reserve_upload, bind_upload
            slot = reserve_upload(session, user_id)
        text = OriginalText(user_id=user_id, text_title=title, language=language_code(language), processing_status='processing')
        session.add(text)
        try:
            session.flush()
            session.add(ReadingArticle(text_id=text.text_id, visibility='private', raw_text=raw, level=level))
            session.flush()
            run = ReadingAnalysis(text_id=text.text_id, user_id=user_id, request_key=request_key,
                                  result_json={'reading_mode': reading_mode, 'ui_language': ui_language})
            session.add(run)
            session.add(ReadingArticleKey(user_id=user_id, content_hash=digest, text_id=text.text_id))
            if enforce_daily_limit:
                session.flush()
                bind_upload(session, slot, run)
            session.commit()
            return run, True
        except IntegrityError:
            session.rollback()
            # A same-request-key collision is still validated by the caller;
            # different request keys converge through the unique content key.
            replay = session.query(ReadingAnalysis).filter_by(user_id=user_id, request_key=request_key).first()
            if replay:
                source = session.get(ReadingArticle, replay.text_id)
                text = session.get(OriginalText, replay.text_id)
                if article_content_hash(source.raw_text, text.language) != digest:
                    raise HTTPException(409, '请求标识已用于其他内容')
                settings = replay.result_json or {}
                if source.level != level or settings.get('reading_mode', 'paragraph') != reading_mode or settings.get('ui_language', 'English') != ui_language:
                    raise HTTPException(409, '请求标识已用于其他设置')
                return replay, False
    raise HTTPException(409, '文章正在保存，请重试或打开 Library')
