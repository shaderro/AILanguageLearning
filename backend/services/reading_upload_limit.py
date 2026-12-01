"""Daily article limit. No token ledger, credit reservation or billing calls."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from backend.services.review_entities import lock_user
from database_system.business_logic.models import ReadingUploadDay, ReadingAnalysis, OriginalText

DAILY_UPLOAD_LIMIT = 1
UPLOAD_TIMEZONE = timezone(timedelta(hours=8))
UPLOAD_LEASE = timedelta(minutes=15)


def utc_now(now=None):
    now = now or datetime.now(timezone.utc)
    return now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)


def daily_window(now=None):
    local = utc_now(now).astimezone(UPLOAD_TIMEZONE)
    reset = datetime.combine(local.date()+timedelta(days=1), datetime.min.time(), tzinfo=UPLOAD_TIMEZONE)
    return local.date().isoformat(), reset.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def slot_available(session, row, now):
    if row is None or row.status == 'released':
        return True
    if row.status == 'completed':
        return False
    run = session.get(ReadingAnalysis, row.analysis_id) if row.analysis_id else None
    # A completed worker is never released just because the lease is old.
    if run and run.status == 'completed':
        return False
    return not run or run.status == 'failed' or utc_now(row.updated_at)+UPLOAD_LEASE <= now


def quota_snapshot(session, user_id, now=None):
    now = utc_now(now)
    day, reset = daily_window(now)
    row = session.get(ReadingUploadDay, (user_id, day))
    available = slot_available(session, row, now)
    return dict(limit=DAILY_UPLOAD_LIMIT, remaining=int(available), day=day, timezone='Asia/Shanghai',
                resets_at=reset, status='available' if available else row.status)


def reserve_upload(session, user_id, now=None):
    """Caller commits the slot together with article creation or retry ownership."""
    now = utc_now(now)
    lock_user(session, user_id)
    day, _ = daily_window(now)
    # The user write lock precedes all quota reads, including in PostgreSQL.
    session.expire_all()
    row = session.get(ReadingUploadDay, (user_id, day))
    if not slot_available(session, row, now):
        raise HTTPException(429, dict(code='daily_upload_limit', message=(
            'An article is being analyzed. Wait for it to finish before uploading another.' if row.status == 'processing'
            else 'You have uploaded today’s article. You can upload another after midnight Beijing time.'),
            **quota_snapshot(session, user_id, now)))
    if row and row.status == 'processing' and row.analysis_id:
        # Fence an expired worker before another upload takes its daily slot.
        old = session.get(ReadingAnalysis, row.analysis_id)
        if old and old.status == 'processing' and old.request_key == row.attempt_key:
            old.status = 'failed'
            old.error_message = '分析超时，请重试'
            session.get(OriginalText, old.text_id).processing_status = 'failed'
            session.flush()
    if row is None:
        row = ReadingUploadDay(user_id=user_id, day=day)
        session.add(row)
    row.status, row.updated_at = 'processing', now
    row.analysis_id = row.attempt_key = None
    session.flush()
    return row


def bind_upload(session, row, run):
    row.analysis_id, row.attempt_key = run.id, run.request_key
    session.flush()


def finish_upload(session, run, success, now=None):
    """Only the owning attempt may consume/release its slot; never touch credits."""
    session.query(ReadingUploadDay).filter_by(analysis_id=run.id, attempt_key=run.request_key,
        status='processing').update(dict(status='completed' if success else 'released', updated_at=utc_now(now)),
                                   synchronize_session=False)
