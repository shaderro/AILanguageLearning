"""Transparent V1 scheduling, with no API, database, or UI dependencies.

Intervals are 24-hour UTC durations, rounded to whole days using ROUND_HALF_UP.
Both successful ratings count towards the two-success Learning -> Review rule.
The first success from Relearning always returns to Learning, never directly Review.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

RATINGS = ('forgot', 'difficult', 'remembered')
STATES = ('new', 'learning', 'review', 'relearning')


def utc(value=None):
    value = value or datetime.now(timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def iso(value):
    return utc(value).isoformat().replace('+00:00', 'Z') if value else None


@dataclass(frozen=True)
class Schedule:
    review_state: str
    interval_days: int
    consecutive_successes: int
    lapse_count: int
    next_review_at: datetime


def schedule(state, interval, successes, lapses, rating, now=None):
    if state not in STATES or rating not in RATINGS:
        raise ValueError('Unknown review state or rating')
    if not 1 <= interval <= 90 or successes < 0 or lapses < 0:
        raise ValueError('Invalid memory counters')
    now = utc(now)
    if rating == 'forgot':
        next_state = 'relearning' if state in ('review', 'relearning') else 'learning'
        return Schedule(next_state, 1, 0, lapses + 1, now + timedelta(days=1))
    if state == 'new':
        days = Decimal(2 if rating == 'difficult' else 3)
    elif rating == 'difficult':
        days = max(Decimal(1 if state == 'review' else 2),
                   Decimal(interval) * Decimal('1.2' if state == 'review' else '1.5'))
    else:
        days = max(Decimal(3), Decimal(interval) * 2)
    days = min(90, int(days.quantize(Decimal('1'), rounding=ROUND_HALF_UP)))
    successes += 1
    next_state = 'review' if state == 'review' or (state == 'learning' and successes >= 2) else 'learning'
    return Schedule(next_state, days, successes, lapses, now + timedelta(days=days))
