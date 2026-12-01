"""Optional presentation metadata; never infer roles from language-specific words."""

TITLE_ROLES = frozenset({'target_form', 'expression', 'grammar_label', 'operator'})

GRAMMAR_TITLE_INSTRUCTIONS = """
For EVERY vocabulary, expression and grammar point, return title_segments: an ordered array of
{"text":"...","role":"target_form|expression|grammar_label|operator"}.
Segment the existing display_name (grammar) or vocab_body (vocabulary/expression)
without rewriting it: concatenating every text must reproduce that title exactly,
including spaces and punctuation. Roles depend on each segment, never point kind.
target_form = actual target-language words, inflections or sentence fragments;
expression = actual expressions/constructions learners recognize;
grammar_label = metalinguistic category/type/function terminology in ANY language;
operator = structural symbols (+, →, /, parentheses, ...), with adjacent whitespace.
Separate structural symbols from forms/expressions. Terminology is grammar_label
even when written in the target language. Do not use Markdown or HTML in titles.
Example: man + Modalverb + Infinitiv has segments
[{"text":"man","role":"target_form"},{"text":" + ","role":"operator"},
 {"text":"Modalverb","role":"grammar_label"},{"text":" + ","role":"operator"},
 {"text":"Infinitiv","role":"grammar_label"}].
For nicht nur ... sondern auch, mark nicht nur and sondern auch as expression,
and the intervening spaces and ... as operator. Apply these definitions in every
supported language. This is presentation metadata only: do not change point
selection, titles, explanations, canonical fields, examples or source anchors.
A plain vocabulary item is target_form; a complete lexical expression is expression.
Any category can mix all four roles. Do not classify terminology using keyword lists.
"""


def normalize_title_segments(title, segments):
    """Discard malformed/stale metadata while preserving the authoritative title."""
    if not isinstance(segments, list) or not segments:
        return []
    if any(not isinstance(part, dict)
           or not isinstance(part.get('text'), str)
           or not part['text']
           or not isinstance(part.get('role'), str)
           or part['role'] not in TITLE_ROLES for part in segments):
        return []
    if ''.join(part['text'] for part in segments) != title:
        return []
    return [{'text': part['text'], 'role': part['role']} for part in segments]
