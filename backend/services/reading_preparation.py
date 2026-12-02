"""Validate an LLM partition against exact source candidates before allocating IDs."""
from copy import deepcopy
from hashlib import sha256
from math import isfinite
from fastapi import HTTPException
from backend.assistants.lexical_policy import language_code
from backend.preprocessing.sentence_processor import split_sentences
from database_system.business_logic.models import ReadingPreparation

VERSION = 1
REASONS = {'body', 'reading_unit', 'navigation', 'advertising', 'subscription',
           'cookie_notice', 'footer', 'page_metadata', 'duplicate'}
ISSUES = {'incomplete_text', 'reading_order', 'uncertain_content'}


def source_hash(raw):
    return sha256(raw.encode('utf-8')).hexdigest()


def preparation_candidates(raw, language, reading_mode='paragraph'):
    candidates, offset, paragraph = [], 0, 0
    for line in raw.splitlines(keepends=True):
        body = line.strip()
        if not body:
            paragraph += 1
        else:
            parts = [body] if reading_mode == 'line' else split_sentences(body, language) or [body]
            cursor = 0
            spans = []
            for part in parts:
                start = line.find(part, cursor)
                if start < 0:
                    spans = []; break
                spans.append((start, start+len(part))); cursor = start+len(part)
            covered = ''.join(line[start:end] for start, end in spans)
            if ''.join(covered.split()) != ''.join(line.split()):
                start = line.find(body); spans = [(start, start+len(body))]
            for start, end in spans:
                candidates.append(dict(id=len(candidates)+1, start=offset+start, end=offset+end,
                                       text=raw[offset+start:offset+end], paragraph=paragraph))
        offset += len(line)
    if not candidates:
        raise ValueError('No readable source candidates')
    return candidates


def validate_plan(raw, candidates, response, language, reading_mode='paragraph'):
    if not isinstance(response, dict) or not isinstance(response.get('blocks'), list):
        raise ValueError('Text check did not return a block partition')
    units, excluded, warnings, next_id = [], [], [], 1
    issues = response.get('issues', [])
    if not isinstance(issues, list) or any(not isinstance(issue, str) or issue not in ISSUES for issue in issues):
        raise ValueError('Invalid text check issue')
    warnings.extend(issues)
    for block in response['blocks']:
        if not isinstance(block, dict): raise ValueError('Invalid text check block')
        first, last = block.get('first'), block.get('last')
        confidence = block.get('confidence')
        kind, reason = block.get('kind'), block.get('reason')
        if (type(first) is not int or type(last) is not int or first != next_id or last < first
            or last > len(candidates) or kind not in ('body', 'noise') or not isinstance(reason, str) or reason not in REASONS
            or type(confidence) not in (int, float) or not isfinite(confidence) or not 0 <= confidence <= 1):
            raise ValueError('Text check ranges must be ordered, in bounds and complete')
        selected = candidates[first-1:last]
        if reading_mode == 'line' and first != last:
            raise ValueError('Line mode cannot merge lines')
        if selected[0]['paragraph'] != selected[-1]['paragraph']:
            raise ValueError('Text check cannot merge across paragraphs')
        # The model chooses candidate IDs, never counts Unicode/UTF-16 offsets.
        start, end = selected[0]['start'], selected[-1]['end']
        if kind == 'body' and first != last and (last-first >= 3 or end-start > 300):
            raise ValueError('Merged reading unit is too long')
        span = dict(start=start, end=end, text=raw[start:end], reason=reason, confidence=confidence)
        if kind == 'noise' and reason in ('body', 'reading_unit'):
            raise ValueError('Noise must have an explicit page-content reason')
        # These are proposals, not automatic deletion. The user reviews every
        # exclusion; confidence is a model hint, not an accuracy guarantee.
        if kind == 'noise' and confidence >= .8:
            excluded.append(span)
        else:
            if kind == 'noise': warnings.append('uncertain_content_retained')
            units.append(span)
        next_id = last+1
    if next_id != len(candidates)+1 or not units or not any(c.isalnum() for u in units for c in u['text']):
        raise ValueError('Text check omitted source or removed all readable content')
    detected = response.get('language')
    if not isinstance(detected, str) or not detected.strip():
        raise ValueError('Missing detected language')
    detected = language_code(detected)
    if detected != language_code(language): warnings.append('language_mismatch')
    return dict(version=VERSION, offset_encoding='unicode-codepoint', units=units, excluded=excluded,
        warnings=list(dict.fromkeys(warnings)), detected_language=detected,
        candidate_count=len(candidates), unit_count=len(units),
        prepared_text='\n\n'.join(u['text'] for u in units))


def find_preparation(session, user_id, raw, language, reading_mode):
    return session.query(ReadingPreparation).filter_by(user_id=user_id, source_hash=source_hash(raw),
        language=language_code(language), reading_mode=reading_mode, version=VERSION).first()


def preparation_result(row):
    return dict(status='checked', preparation_id=row.id, **deepcopy(row.plan))


def approved_preparation(session, user_id, raw, language, reading_mode, preparation_id):
    row = session.get(ReadingPreparation, preparation_id)
    if (row is None or row.user_id != user_id or row.source_hash != source_hash(raw)
        or row.language != language_code(language) or row.reading_mode != reading_mode or row.version != VERSION):
        raise HTTPException(422, 'The text or settings changed. Run AI text check again before analysis.')
    # The client sends only an opaque ID. It cannot supply its own deletion ranges.
    return row.plan
