"""Explicit explanation-language contract; target forms remain in source language."""
def explanation_language_name(value):
    raw = str(value or 'English').strip()
    key = raw.lower().replace('_', '-')
    if key in ('english', '英文', '英语') or key.split('-')[0] == 'en':
        return 'English'
    if key in ('chinese', '中文', '简体中文') or key.split('-')[0] == 'zh':
        return 'Chinese'
    return raw


def explanation_language_contract(value):
    language = explanation_language_name(value)
    return (
        f'\nEXPLANATION_LANGUAGE = {language}. This overrides the passage language and example languages. '
        f'Write all teaching prose ONLY in {language}: explanation, context_explanation, '
        'explanation_context, example_translation and preview_hint. '
        'The learning/content language applies ONLY to actual quoted forms, titles, '
        'simple_example and verbatim source anchors. It MUST NOT determine the language '
        'of explanations. For grammar, translate metalinguistic commentary into '
        f'{language}, retaining source forms only as quotations. '
        'Before returning JSON, audit each explanation field and rewrite any teaching '
        'prose in the wrong language. Do not translate or rewrite source sentences.'
    )
