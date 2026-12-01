// Shared lexical contract for analysis rendering, local storage and review requests.
const LEXICAL_POLICY_VERSION=2;
const LEXICAL_CONTEXT_REASONS=new Set(['sense_selection','form_mapping','usage_difference']);
function normalizeLexicalText(value){return String(value||'').normalize('NFC').trim().replace(/\s+/gu,' ')}
function normalizeArticleText(value){return String(value||'').normalize('NFC').replace(/\r\n?/g,'\n').split('\n').map(line=>line.trim().replace(/[^\S\n]+/gu,' ')).join('\n').trim()}
function articleContentKey(text,language){return JSON.stringify([normalizeContentLanguage(language||'de'),normalizeArticleText(text)])}
function normalizeContentLanguage(value){
  const raw=normalizeLexicalText(value).toLowerCase().replaceAll('_','-');
  const aliases={german:'de',english:'en',chinese:'zh',japanese:'ja',french:'fr',spanish:'es',italian:'it',portuguese:'pt',korean:'ko',arabic:'ar',russian:'ru','德文':'de','德语':'de','中文':'zh','英文':'en','英语':'en','日语':'ja','日文':'ja','日本語':'ja','法语':'fr','法文':'fr','西班牙语':'es','西班牙文':'es','意大利语':'it','意大利文':'it','葡萄牙语':'pt','葡萄牙文':'pt','韩语':'ko','韩文':'ko','阿拉伯语':'ar','俄语':'ru','俄文':'ru','泰文':'th','越南文':'vi'};
  return aliases[raw]||raw.split('-')[0];
}
function lexicalKind(point){return point.lexical_type==='expression'?'expression':point.lexical_type==='word'?'vocabulary':'lexical'}
function lexicalTypeLabel(point){return point.lexical_type==='expression'?'固定表达':point.lexical_type==='word'?'重点词汇':'词汇表达'}
function lexicalIdentity(point,language){
  const lang=normalizeContentLanguage(point.language||language),canonical=normalizeLexicalText(point.canonical_form||point.vocab_body);
  if(!lang||!canonical)return null;
  return 'lex:v2:'+JSON.stringify([lang,canonical,normalizeLexicalText(point.part_of_speech).toUpperCase(),normalizeLexicalText(point.sense_key)]);
}
function validLexicalContext(example,explanation,sentence){
  const text=example?.context_explanation;
  const compare=value=>String(value||'').normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]/gu,'');
  return example?.context_quality_checked===true&&LEXICAL_CONTEXT_REASONS.has(example?.context_reason)&&typeof text==='string'&&text.trim()&&text.length<=600&&compare(text)&&compare(text)!==compare(explanation)&&Array.isArray(example.context_evidence)&&example.context_evidence.length>0&&example.context_evidence.every(part=>typeof part==='string'&&part.trim()&&String(sentence||'').includes(part))?text.trim():null;
}
function codepointOffsetToUtf16(text,offset){return Array.from(String(text)).slice(0,offset).join('').length}
function articleExampleSentence(article,example,sentenceById){
  const byId=sentenceById||new Map((article.sentences||[]).map(s=>[Number(s.sentence_id),s]));
  let text=byId.get(Number(example.sentence_id))?.sentence_body;
  // Legacy records without a sentence table may use a cached body only when
  // it can still be verified verbatim against their own raw article.
  if(!byId.size&&typeof article.raw_text==='string'&&typeof example.sentence_body==='string')text=example.sentence_body;
  if(typeof text!=='string'||!text.trim())return '';
  if(typeof article.raw_text==='string'&&!normalizeLexicalText(article.raw_text).includes(normalizeLexicalText(text)))return '';
  return text;
}
function normalizeReadingArticle(article){
  const language=normalizeContentLanguage(article.content_language||article.language||article.language_code||'de');
  article.content_language=language;
  const byId=new Map((article.sentences||[]).map(s=>[Number(s.sentence_id),s]));
  // Historical paragraph_v1 payloads used Python code-point offsets.
  const convert=article.offset_encoding!=='utf-16'&&article.analysis_version==='paragraph_v1';
  for(const group of ['vocab_knowledge_points','grammar_knowledge_points'])for(const point of article[group]||[]){
    if(group==='vocab_knowledge_points'){
      if(!['word','expression'].includes(point.lexical_type))point.lexical_type='unknown';
      point.language=normalizeContentLanguage(point.language||language);
      point.lexical_identity=lexicalIdentity(point,language);
    }
    for(const example of point.examples||[]){
      const sentence=articleExampleSentence(article,example,byId);
      const changed=example.sentence_body&&normalizeLexicalText(example.sentence_body)!==normalizeLexicalText(sentence);
      if(changed||!sentence){
        if(example.context_explanation)example.legacy_context_explanation??=example.context_explanation;
        if(example.explanation_context)example.legacy_explanation_context??=example.explanation_context;
        example.context_explanation=null;example.context_reason=null;example.context_evidence=[];
        example.context_quality_checked=false;example.explanation_context='';
      }
      example.sentence_body=sentence;
      example.source_validated=!!sentence;
      if(article.text_id!=null)example.text_id=article.text_id;
      if(convert){
        for(const anchor of example.anchors||[]){
          for(const field of ['char_start','char_end'])if(Number.isInteger(anchor[field]))anchor[field]=codepointOffsetToUtf16(sentence,anchor[field]);
          for(const field of ['source_char_start','source_char_end'])if(article.raw_text&&Number.isInteger(anchor[field]))anchor[field]=codepointOffsetToUtf16(article.raw_text,anchor[field]);
        }
        if(article.raw_text&&example.source_span)for(const field of ['char_start','char_end'])if(Number.isInteger(example.source_span[field]))example.source_span[field]=codepointOffsetToUtf16(article.raw_text,example.source_span[field]);
      }
      if(group==='vocab_knowledge_points'&&!validLexicalContext(example,point.explanation,sentence)){
        // Keep historical model output for inspection; do not present it as verified context.
        if(example.context_explanation&&!example.legacy_context_explanation)example.legacy_context_explanation=example.context_explanation;
        example.context_explanation=null;example.context_reason=null;example.context_evidence=[];
      }
    }
  }
  if(convert){if(article.raw_text)for(const sentence of article.sentences||[])for(const field of ['source_char_start','source_char_end'])if(Number.isInteger(sentence[field]))sentence[field]=codepointOffsetToUtf16(article.raw_text,sentence[field]);article.offset_encoding='utf-16'}
  return article;
}
function reviewPointPayload(point,kind,sentenceById){
  return {id:`${kind==='grammar'?'grammar':'vocab'}:${kind==='grammar'?point.rule_id:point.vocab_id}`,
    type:kind==='grammar'?'grammar':lexicalKind(point),lexical_type:point.lexical_type,
    display_name:point.display_name||point.vocab_body,explanation:point.explanation,
    sentence_contexts:(point.examples||[]).map(e=>sentenceById.get(Number(e.sentence_id))||e.sentence_body).filter(Boolean),
    occurrences:(point.examples||[]).map(e=>{const text=sentenceById.get(Number(e.sentence_id))||e.sentence_body||'';return {sentence_body:text,context_reason:e.context_reason||null,context_explanation:kind==='grammar'?(e.explanation_context||null):validLexicalContext(e,point.explanation,text),context_evidence:e.context_evidence||[]}})};
}

function contentLanguage(){return normalizeContentLanguage(document.getElementById?.('contentLanguage')?.value||'de')}
function contentLanguageName(code=contentLanguage()){try{return new Intl.DisplayNames(['en'],{type:'language'}).of(code)||code}catch{return code}}
function updateContentLanguage(){const label=document.getElementById('contentLanguageLabel');if(label)label.textContent=contentLanguageName()}
