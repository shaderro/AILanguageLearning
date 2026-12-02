"""Opt-in provider check using synthetic passages only; never touches account data.

python -m scripts.checks.check_live_reading_preparation --live --output docs/guides/reading-preparation-live.json
"""
import argparse
import json
from pathlib import Path
from datetime import datetime, timezone
from backend.services.reading_preparation import preparation_candidates, validate_plan, VERSION


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true',help='Explicitly call the configured model provider')
    parser.add_argument('--output',default='tmp/reading-preparation-live.json')
    args=parser.parse_args()
    if not args.live:
        print('No model called. Pass --live to test the synthetic passages against the configured provider.')
        return
    from backend.assistants.reading_preparation import ReadingPreparationAssistant
    cases=json.loads(Path('scripts/checks/fixtures/reading_preparation.json').read_text(encoding='utf-8'))
    report=dict(version=VERSION,created_at=datetime.now(timezone.utc).isoformat(),cases=[])
    for case in cases:
        candidates=preparation_candidates(case['text'],case['language'])
        assistant=ReadingPreparationAssistant();assistant.max_retries=1
        result=dict(name=case['name'],language=case['language'],source=case['text'],
                    baseline_units=[c['text'] for c in candidates],model=assistant.model)
        try:
            response=assistant.run(candidates=candidates,language=case['language'],reading_mode='paragraph',user_id=None,session=None)
            result['response']=response
            plan=validate_plan(case['text'],candidates,response,case['language'])
            result['plan']=plan
            result['body_preserved']=all(fragment in plan['prepared_text'] for fragment in case['body'])
            result['noise_removed']=sum(fragment not in plan['prepared_text'] for fragment in case['noise'])
            result['noise_total']=len(case['noise'])
            result['source_preserved']=all(span['text']==case['text'][span['start']:span['end']] for span in plan['units']+plan['excluded'])
            body_candidates=sum(any(c['text'] in fragment for fragment in case['body']) for c in candidates)
            result['short_units_grouped']=plan['unit_count']<body_candidates
            result['passed']=result['body_preserved'] and result['source_preserved'] and result['noise_removed']==len(case['noise']) and result['short_units_grouped']
            print(f"{case['name']}: body={result['body_preserved']}, noise={result['noise_removed']}/{len(case['noise'])}, grouped={result['short_units_grouped']}, exact_source={result['source_preserved']}",flush=True)
        except Exception as error:
            result.update(passed=False,error=type(error).__name__+': '+str(error))
            print(f"{case['name']}: failed ({type(error).__name__})",flush=True)
        report['cases'].append(result)
        Path(args.output).parent.mkdir(parents=True,exist_ok=True)
        Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report['passed']=all(result['passed'] for result in report['cases'])
    Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if not report['passed']:raise SystemExit(1)


if __name__=='__main__':main()
