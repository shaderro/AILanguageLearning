"""Shared lexical identities over existing article occurrences, without changing IDs.

Only accessible rows are grouped; per-user progress never leaks through public articles.
Old payloads are normalized on read, with no destructive migration/model calls.
"""
from copy import deepcopy
from sqlalchemy import or_
from backend.assistants.lexical_policy import normalize_lexical_item, normalize_context, lexical_identity, language_code, normalized_text
from database_system.business_logic.models import (
    ArticleKnowledgePoint, OriginalText, ReadingArticle, UserKnowledgeProgress, Sentence,
)


def normalized_payload(payload, language=None, grammar=False):
    result = deepcopy(payload)
    if not grammar:
        metadata = normalize_lexical_item(result, language)
        if metadata is None:
            metadata = normalize_lexical_item({'vocab_body': result.get('vocab_body')}, language)
        if metadata:
            result.update(metadata)
    for example in result.get('examples', []):
        if not grammar:
            old = example.get('context_explanation')
            example.update(normalize_context(example, result.get('explanation'), example.get('sentence_body', ''), require_reviewed=True))
            if old and not example['context_explanation']:
                example.setdefault('legacy_context_explanation', old)
    return result


def hydrate_source_examples(payload, sentence_by_id, text_id, raw_text=None):
    """Resolve examples only inside their owning article; never trust cached bodies."""
    result = deepcopy(payload)
    sentences = {str(key): value for key, value in sentence_by_id.items()}
    for example in result.get('examples', []):
        sentence = sentences.get(str(example.get('sentence_id')), '')
        if not isinstance(sentence, str) or not sentence.strip() or (raw_text is not None and normalized_text(sentence) not in normalized_text(raw_text)):
            sentence = ''
        previous = example.get('sentence_body')
        if not sentence or (previous and normalized_text(previous) != normalized_text(sentence)):
            for field in ('context_explanation', 'explanation_context'):
                if example.get(field):
                    example.setdefault('legacy_' + field, example[field])
            example.update(context_explanation=None, explanation_context='', context_reason=None,
                           context_evidence=[], context_quality_checked=False)
        example.update(sentence_body=sentence, text_id=text_id, source_validated=bool(sentence))
    return result


def visible_entries(session, user_id, content_language=None):
    query = session.query(ArticleKnowledgePoint, OriginalText, ReadingArticle).join(
        ReadingArticle, ReadingArticle.text_id == ArticleKnowledgePoint.text_id
    ).join(OriginalText, OriginalText.text_id == ReadingArticle.text_id).filter(
        or_(ReadingArticle.visibility == 'public', OriginalText.user_id == user_id)
    )
    if content_language:
        from backend.services.learning_languages import language_filter
        query = query.filter(language_filter(OriginalText.language, content_language))
    rows = query.order_by(ArticleKnowledgePoint.id.desc()).all()
    text_ids = {point.text_id for point, _, _ in rows}
    sentences = {}
    for sentence in session.query(Sentence).filter(Sentence.text_id.in_(text_ids)).all() if text_ids else []:
        sentences.setdefault(sentence.text_id, {})[sentence.sentence_id] = sentence.sentence_body
    entries = []
    for point, article, reading in rows:
        raw = hydrate_source_examples(point.payload, sentences.get(point.text_id, {}), point.text_id, reading.raw_text)
        payload = normalized_payload(raw, article.language, point.kind == 'grammar')
        identity = None if point.kind == 'grammar' else lexical_identity(payload, article.language)
        entries.append({'point': point, 'article': article, 'reading_article': reading, 'payload': payload,
                        'key': identity or f'point:{point.id}'})
    # An untyped historical headword can share one unambiguous, unsensed typed identity.
    # If competing POS/senses exist, keep the historical record separate for review.
    bases = {}
    for entry in entries:
        payload = entry['payload']
        if entry['point'].kind == 'grammar':
            continue
        base = (language_code(payload.get('language')), normalized_text(payload.get('canonical_form') or payload.get('vocab_body')))
        bases.setdefault(base, []).append(entry)
    for members in bases.values():
        typed = [e for e in members if e['payload'].get('part_of_speech') or e['payload'].get('sense_key')]
        keys = {e['key'] for e in typed}
        if len(keys) == 1 and not any(e['payload'].get('sense_key') for e in typed):
            key = next(iter(keys))
            for entry in members:
                if not entry['payload'].get('part_of_speech') and not entry['payload'].get('sense_key'):
                    entry['key'] = key
    return entries


def effective_progress(session, entries, user_id):
    rows = session.query(UserKnowledgeProgress).filter_by(user_id=user_id).all()
    by_id = {entry['point'].id: entry['key'] for entry in entries}
    states = {}
    for row in rows:
        key = by_id.get(row.knowledge_point_id)
        if key is None:
            continue
        previous = states.get(key)
        if previous is None or (row.updated_at, row.knowledge_point_id) > (previous.updated_at, previous.knowledge_point_id):
            states[key] = row
    return {entry['point'].id: {'status': states[entry['key']].status,
                              'updated_at': int(states[entry['key']].updated_at.timestamp() * 1000)}
            if entry['key'] in states else {'status': 'not_mastered', 'updated_at': 0}
            for entry in entries}


def knowledge_catalog(session, user_id, content_language=None):
    entries = visible_entries(session, user_id, content_language)
    progress = effective_progress(session, entries, user_id)
    groups = {}
    for entry in entries:
        point, article, payload = entry['point'], entry['article'], entry['payload']
        source = {'text_id': point.text_id, 'title': article.text_title,
                  'content_language': language_code(article.language), 'preview': entry['reading_article'].raw_text[:120],
                  'explanation': payload.get('explanation'),
                  'examples': [deepcopy(example) for example in payload.get('examples', []) if example.get('source_validated')]}
        if entry['key'] in groups:
            groups[entry['key']]['sources'].append(source)
            continue
        kind = 'grammar' if point.kind == 'grammar' else {
            'word': 'vocabulary', 'expression': 'expression'}.get(payload.get('lexical_type'), 'lexical')
        groups[entry['key']] = dict(id=point.id, text_id=point.text_id, title=article.text_title,
            kind=kind, payload=payload, status=progress[point.id]['status'],
            lexical_identity=payload.get('lexical_identity'), sources=[source])
    return list(groups.values())


def review_point(point, sentence_by_id, grammar=False):
    """Only validated incremental context becomes model grounding."""
    occurrences = []
    for example in point.get('examples', []):
        text = sentence_by_id.get(example.get('sentence_id')) or example.get('sentence_body', '')
        context = ({'context_reason': None, 'context_explanation': example.get('explanation_context'),
                    'context_evidence': []} if grammar else
                   normalize_context(example, point.get('explanation'), text, require_reviewed=True))
        occurrences.append(dict(sentence_body=text, **context))
    return {
        'type': 'grammar' if grammar else {'word': 'vocabulary', 'expression': 'expression'}.get(point.get('lexical_type'), 'lexical'),
        'lexical_type': point.get('lexical_type'),
        'display_name': point.get('display_name') or point.get('vocab_body'),
        'explanation': point.get('explanation', ''),
        'sentence_contexts': [item['sentence_body'] for item in occurrences if item['sentence_body']],
        'occurrences': occurrences,
    }
