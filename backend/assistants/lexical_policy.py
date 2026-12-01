"""Language-independent lexical selection and occurrence-level context contract.

Semantic decisions are made by the analyzer, not by whitespace/keyword heuristics.
Legacy payloads remain readable without guessing their lexical subtype.
"""
import json
import re
import unicodedata

from backend.preprocessing.language_classification import get_language_code

LEXICAL_POLICY_VERSION = 2
EXPRESSION_BASES = frozenset({'fixed_expression', 'idiom', 'collocation'})
CONTEXT_REASONS = frozenset({'sense_selection', 'form_mapping', 'usage_difference'})

LEXICAL_POLICY_INSTRUCTIONS = """
Lexical policy v2 (applies to every content language; overrides conflicting examples):
Before final selection, clean each candidate's learning unit, merge overlap, then rank
within the budget. Never pad after removing low-value items. A title containing spaces
is NOT automatically an expression; a title without spaces is NOT automatically a word.
For each vocab item return lexical_type="word" or "expression", canonical_form,
part_of_speech (Universal POS, e.g. NOUN/VERB/ADV, or null), and selection_basis.
word: selection_basis="lexical_unit"; a lexical headword, including obligatory reflexive
markers or particles if needed. Omit optional noun articles and incidental modifiers from
vocab_body/canonical_form; keep useful article/gender information in explanation. Preserve
required reflexive markers rather than blindly dropping them. Noun articles, ordinary modifiers, inflection and
preposition/case usage do not make a word an expression. Keep optional form information
in usage_pattern, not as arbitrary extra words in the headword.
When usage_pattern contains a useful valency rule, also teach that rule concisely in
explanation; usage_pattern is structured metadata and is not a separate visible lesson.
expression: selection_basis="fixed_expression", "idiom", or "collocation". Keep a
multi-part learning unit only if it has conventional meaning, restricted lexical choice
or independently useful conventional usage. Exclude free_combinations, sentence fragments,
incidental subjects/objects/adjectives, names and predictable inflections.
For example: 'die Wohnung' is a noun entry, not an expression; 'eine wichtige Entscheidung'
is a free combination (select Entscheidung alone only if useful); 'auf jeden Fall' and
'eine Entscheidung treffen' can be expressions. Apply semantic criteria, not German
keyword lists. Do not promote every verb with a preposition into an expression.
If a candidate is shortened to its headword, regenerate its title_segments, simple_example
and exact source anchors for the FINAL headword. Never retain the old phrase's anchors.
If the learning objective is a productive grammatical pattern, use grammar instead of
duplicating it as vocab. Cleaned vocab_body remains the display title; canonical_form is
its dictionary form without formatting or explanatory category labels. Preserve lexical
case distinctions. sense_key is null unless distinct senses must be taught separately;
when needed use a stable short content-language sense label, never the translated definition.
If the same headword/POS is selected with distinct meanings, give ALL those senses distinct
sense_key values before merging; do not collapse a polysemous word into its first explanation.

explanation teaches ONLY the lexical unit itself, independently of all sentences.
For a word entry, do not preemptively move a source-specific expanded variant (negation,
extra modifiers or actual arguments) into explanation or usage_pattern. usage_pattern may
contain canonical valency, not the current sentence's particular expansion. For instance,
a word card for unbedingt teaches the adverb; nicht unbedingt's contextual effect belongs
in its occurrence note if needed, not in a second general-definition bullet.
Draft the general explanation FIRST, then compare each possible context note with BOTH
that final explanation and usage_pattern. If it restates a fact already taught there,
return null even when differently worded. Silently audit this comparison before returning.
For EVERY source occurrence in examples[], decide whether extra context has incremental
learning value AFTER reading that explanation and seeing the highlighted source sentence.
Return context_reason=null, context_explanation=null, context_evidence=[] by default.
Only use sense_selection (non-obvious sense), form_mapping (non-obvious link to the lemma,
including separated forms), or usage_difference (a genuine contextual semantic/pragmatic
or conventional-usage difference). Do not annotate routine inflection for its own sake.
When useful, return the reason, ONE short UI-language note (at most 2 short clauses),
and context_evidence: exact source fragments that support it. Evidence must include any
negation or other cue on which the interpretation depends; never invent or paraphrase it.
For example, if unbedingt's general definition is insufficient for nicht unbedingt,
explain 'not necessarily' and cite 'nicht unbedingt' as contextual evidence. The lexical
headword remains unbedingt. Do not repeat/rephrase explanation, translate the entire
sentence, explain unrelated words or add an extra knowledge point for this note.
No value => null, even when a context explanation could be written. Put contextual notes
only inside the corresponding examples[] entry, never in explanation/simple_example.
"""


def normalized_text(value):
    return ' '.join(unicodedata.normalize('NFC', str(value or '')).split())


def language_code(value):
    aliases = {'german': 'de', 'english': 'en', 'chinese': 'zh', 'japanese': 'ja',
               'french': 'fr', 'spanish': 'es', 'italian': 'it', 'portuguese': 'pt',
               'russian': 'ru', 'korean': 'ko', 'arabic': 'ar', '意大利语': 'it', '葡萄牙语': 'pt'}
    raw = normalized_text(value).lower().replace('_', '-')
    return aliases.get(raw) or get_language_code(raw).split('-')[0]


def lexical_identity(point, language=None):
    """Conservative identity: never merge across languages, POS or explicit senses."""
    lang = language_code(point.get('language') or language)
    canonical = normalized_text(point.get('canonical_form') or point.get('vocab_body'))
    if not lang or not canonical:
        return None
    pos = normalized_text(point.get('part_of_speech')).upper()
    sense = normalized_text(point.get('sense_key'))
    key = json.dumps([lang, canonical, pos, sense], ensure_ascii=False, separators=(',', ':'))
    return 'lex:v2:' + key


def normalize_lexical_item(item, language=None, strict=False):
    subtype, basis = item.get('lexical_type'), item.get('selection_basis')
    if basis in {'free_combination', 'free_combinations', 'grammar_pattern', 'omit'}:
        return None
    if subtype == 'word' and basis != 'lexical_unit':
        return None
    if subtype == 'expression' and basis not in EXPRESSION_BASES:
        return None
    if subtype not in {'word', 'expression'}:
        if strict:
            return None
        subtype = 'unknown'
    data = {
        'lexical_type': subtype,
        'canonical_form': normalized_text(item.get('canonical_form') or item.get('vocab_body')),
        'part_of_speech': normalized_text(item.get('part_of_speech')).upper() or None,
        'sense_key': normalized_text(item.get('sense_key')) or None,
        'usage_pattern': normalized_text(item.get('usage_pattern')) or None,
        'selection_basis': basis if subtype != 'unknown' else None,
        'language': language_code(item.get('language') or language),
        'lexical_policy_version': LEXICAL_POLICY_VERSION if strict else item.get('lexical_policy_version', 0),
    }
    if not data['canonical_form']:
        return None
    data['lexical_identity'] = lexical_identity(dict(item, **data))
    return data


def _comparison(value):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFC', str(value or '')).casefold())


def normalize_context(example, explanation, sentence, require_reviewed=False):
    """Fail closed on legacy, redundant, unsupported or ungrounded lexical context."""
    empty = {'context_reason': None, 'context_explanation': None, 'context_evidence': [],
             'context_policy_version': LEXICAL_POLICY_VERSION, 'context_quality_checked': False}
    reason, text = example.get('context_reason'), example.get('context_explanation')
    evidence = example.get('context_evidence')
    if require_reviewed and example.get('context_quality_checked') is not True:
        return empty
    if reason not in CONTEXT_REASONS or not isinstance(text, str) or not text.strip():
        return empty
    if _comparison(text) == _comparison(explanation) or not _comparison(text) or len(text) > 600:
        return empty
    if not isinstance(evidence, list) or not evidence or any(
        not isinstance(part, str) or not part.strip() or part not in sentence for part in evidence
    ):
        return empty
    return dict(empty, context_reason=reason, context_explanation=text.strip(),
                context_evidence=list(dict.fromkeys(evidence)),
                context_quality_checked=example.get('context_quality_checked') is True)


def codepoint_to_utf16(text, offset):
    return len(text[:offset].encode('utf-16-le')) // 2


def serialize_analysis_offsets(article):
    """Convert Python code-point offsets once, at the JSON boundary for JS consumers."""
    if article.get('offset_encoding') == 'utf-16':
        article.pop('_offset_source', None)
        return article
    sentences = {s['sentence_id']: s for s in article.get('sentences', [])}
    raw = article.get('_offset_source', '')
    for group in ('vocab_knowledge_points', 'grammar_knowledge_points'):
        for point in article.get(group, []):
            for example in point.get('examples', []):
                sentence = sentences.get(example.get('sentence_id'), {})
                text = sentence.get('sentence_body', '')
                for anchor in example.get('anchors', []):
                    for field in ('char_start', 'char_end'):
                        if isinstance(anchor.get(field), int):
                            anchor[field] = codepoint_to_utf16(text, anchor[field])
                    for field in ('source_char_start', 'source_char_end'):
                        if raw and isinstance(anchor.get(field), int):
                            anchor[field] = codepoint_to_utf16(raw, anchor[field])
                span = example.get('source_span')
                if raw and isinstance(span, dict):
                    for field in ('char_start', 'char_end'):
                        if isinstance(span.get(field), int):
                            span[field] = codepoint_to_utf16(raw, span[field])
    for sentence in sentences.values():
        for field in ('source_char_start', 'source_char_end'):
            if raw and isinstance(sentence.get(field), int):
                sentence[field] = codepoint_to_utf16(raw, sentence[field])
    article.pop('_offset_source', None)
    article['offset_encoding'] = 'utf-16'
    return article
