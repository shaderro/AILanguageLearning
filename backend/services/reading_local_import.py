"""Import owned browser-local articles without model calls or destructive migration."""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256

from fastapi import HTTPException
from backend.assistants.lexical_policy import language_code
from backend.services.reading_study import write_study
from database_system.business_logic.models import (
    OriginalText, ReadingArticle, ReadingAnalysis, ReadingQuestionSet, ReadingQuestion, UserKnowledgeProgress,
)


def import_local_article(session, user_id, source_key, article, study, enforce_daily_limit=False):
    from backend.api.reading_routes import save_result, article_result
    from backend.api.reading_questions import VERSION, normalize_review_language
    raw = article.get('raw_text')
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 12000:
        raise HTTPException(422, 'Invalid local article text')
    if not isinstance(article.get('sentences'), list) or not 0 < len(article['sentences']) <= 1000:
        raise HTTPException(422, 'Invalid local sentences')
    groups = [('vocab_knowledge_points', 'vocab_id', 'vocab'), ('grammar_knowledge_points', 'rule_id', 'grammar')]
    if any(not isinstance(article.get(group, []), list) for group, _, _ in groups) or sum(len(article.get(g, [])) for g, _, _ in groups) > 100:
        raise HTTPException(422, 'Invalid local knowledge points')
    key = 'local-import:' + sha256(source_key.encode()).hexdigest()
    if enforce_daily_limit:
        from backend.services.review_entities import lock_user
        lock_user(session, user_id)
        session.expire_all()
    run = session.query(ReadingAnalysis).filter_by(user_id=user_id, request_key=key).first()
    if run and session.get(ReadingArticle, run.text_id).raw_text != raw:
        raise HTTPException(409, 'Local import key already belongs to another article')
    created = run is None
    if created:
        if enforce_daily_limit:
            from backend.services.reading_upload_limit import reserve_upload, bind_upload
            slot = reserve_upload(session, user_id)
        text = OriginalText(user_id=user_id, text_title=str(article.get('title') or 'Reading')[:500],
                            language=language_code(article.get('content_language') or article.get('language') or 'de'))
        session.add(text); session.flush()
        session.add(ReadingArticle(text_id=text.text_id, raw_text=raw, level=article.get('level') if article.get('level') in {'A1','A2','B1','B2','C1','C2'} else 'B1', visibility='private'))
        session.flush()
        run = ReadingAnalysis(text_id=text.text_id, user_id=user_id, request_key=key)
        session.add(run); session.flush()
        if enforce_daily_limit:
            bind_upload(session, slot, run)
        payload = deepcopy(article)
        payload.pop('study_state', None)
        payload.pop('reviews', None); payload.pop('review', None)
        try:
            save_result(session, run, payload, commit=False)
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(422, 'Invalid local analysis data') from error
    ui_ids, point_ids = {}, {}
    for group, field, prefix in groups:
        old_points, new_points = article.get(group, []), run.result_json.get(group, [])
        if len(old_points) != len(new_points):
            raise HTTPException(409, 'Local analysis changed since import')
        for old, new in zip(old_points, new_points):
            ui_ids[f'{prefix}:{old[field]}'] = f'{prefix}:{new[field]}'
            point_ids[str(old.get('knowledge_point_id', old[field]))] = new['knowledge_point_id']
            if created and old.get('learn_status') in {'learning', 'mastered'}:
                at = old.get('progress_updated_at')
                try:
                    at = datetime.fromtimestamp(float(at)/1000) if at else datetime.now()
                except (TypeError, ValueError, OverflowError, OSError):
                    at = datetime.now()
                session.add(UserKnowledgeProgress(user_id=user_id, knowledge_point_id=new['knowledge_point_id'], status=old['learn_status'], updated_at=at,
                                                  mastered_at=at if old['learn_status']=='mastered' else None))
    question_maps = {}
    if created:
        reviews = dict(article.get('reviews') or {})
        if isinstance(article.get('review'), dict):
            reviews.setdefault(article['review'].get('ui_language', 'English'), article['review'])
        if study and study.get('reviewQuestions'):
            reviews.setdefault(study.get('uiLanguage', 'English'), {'questions': study['reviewQuestions']})
        for language, review in reviews.items():
            try:
                language = normalize_review_language(language)
            except HTTPException:
                continue
            batch = ReadingQuestionSet(analysis_id=run.id, ui_language=language, generation_version=VERSION, status='partial')
            session.add(batch); session.flush()
            mapping, covered = {}, set()
            for question in review.get('questions', []) if isinstance(review, dict) else []:
                related = question.get('related_knowledge_point_ids', [])
                options = question.get('options', [])
                if (len(related) != 1 or related[0] not in ui_ids or related[0] in covered
                        or not isinstance(options, list) or len(options) != 4 or any(not isinstance(o, str) or not o.strip() for o in options)
                        or len(set(options)) != 4 or type(question.get('correct_answer')) is not int or question['correct_answer'] not in range(4)
                        or not question.get('question') or not question.get('explanation')
                        or question.get('question_type') not in {'vocabulary_in_context', 'expression_usage', 'grammar_understanding'}):
                    continue
                payload = deepcopy(question); payload['related_knowledge_point_ids'] = [ui_ids[related[0]]]
                row = ReadingQuestion(question_set_id=batch.id, knowledge_point_id=int(ui_ids[related[0]].split(':')[1]), payload=payload)
                session.add(row); session.flush()
                covered.add(related[0]); mapping[question['question_id']] = f'rq:{row.id}'
            batch.status = 'completed' if len(covered) == len(ui_ids) else 'partial'
            question_maps[language] = mapping
        if study and study.get('status') in {'completed', 'in_progress'}:
            checkpoint = deepcopy(study)
            for field in ('known', 'learningIds'):
                checkpoint[field] = [ui_ids[i] for i in checkpoint.get(field, []) if i in ui_ids]
            qmap = question_maps.get(study.get('uiLanguage', 'English'), {})
            checkpoint['answers'] = {qmap[q]: a for q, a in checkpoint.get('answers', {}).items() if q in qmap}
            checkpoint['confirmedAnswers'] = [qmap[q] for q in checkpoint.get('confirmedAnswers', []) if q in qmap]
            checkpoint['quizOptionOrders'] = [[qmap[q], order] for q, order in checkpoint.get('quizOptionOrders', []) if q in qmap]
            if checkpoint.get('reviewOriginalAnswers'):
                checkpoint['reviewOriginalAnswers'] = {qmap[q]: a for q, a in checkpoint['reviewOriginalAnswers'].items() if q in qmap}
            questions = []
            for q in checkpoint.get('reviewQuestions', []):
                if q.get('question_id') in qmap:
                    q = deepcopy(q); q['question_id'] = qmap[q['question_id']]
                    q['related_knowledge_point_ids'] = [ui_ids[i] for i in q['related_knowledge_point_ids']]
                    questions.append(q)
            checkpoint['reviewQuestions'] = questions
            checkpoint['quizIndex'] = min(checkpoint.get('quizIndex', 0), len(questions))
            checkpoint['reviewQueue'] = [i for i in checkpoint.get('reviewQueue', []) if isinstance(i, int) and i < len(questions)]
            checkpoint['reviewQueueIndex'] = min(checkpoint.get('reviewQueueIndex', 0), len(checkpoint['reviewQueue']))
            if checkpoint.get('view') not in {'prepView', 'readingView', 'quizView'}:
                checkpoint['view'] = 'prepView'
            write_study(session, user_id, run.text_id, study['status'], checkpoint)
        # Only explicit encounters recorded by the new Reading client migrate.
        # Extraction, legacy mastery, and overall article completion are not proof
        # of first exposure and must not enroll every point into Daily Review.
        from backend.services.review_entities import lock_user, expose_point
        from backend.services.review_scheduler import utc
        from database_system.business_logic.models import ArticleKnowledgePoint
        lock_user(session, user_id)
        exposures = article.get('reading_exposures', [])
        if isinstance(exposures, list):
            for exposure in exposures[:1000]:
                if not isinstance(exposure, dict):
                    continue
                pid = point_ids.get(str(exposure.get('knowledge_point_id')))
                sid = exposure.get('sentence_id')
                if pid is None or type(sid) is not int:
                    continue
                try:
                    at = datetime.fromtimestamp(float(exposure.get('at')) / 1000, timezone.utc)
                    at = min(at, utc())
                    expose_point(session, user_id, session.get(ArticleKnowledgePoint, pid), sid, at)
                except (TypeError, ValueError, OverflowError, OSError, HTTPException):
                    continue
        session.commit()
    result = article_result(session, run, user_id)
    return {'article': result, 'point_id_map': point_ids, 'ui_id_map': ui_ids}
