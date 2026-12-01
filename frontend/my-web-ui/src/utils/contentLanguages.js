import languages from '../../public/analyze-text/languages.json'

export const CONTENT_LANGUAGE_NAMES = languages.map(row => row.legacy)
export const LANGUAGE_CODE_TO_NAME = Object.fromEntries(languages.map(row => [row.code, row.legacy]))
const aliases = Object.fromEntries(languages.flatMap(row =>
  [row.code, row.name, row.legacy, ...row.aliases].map(alias => [alias.toLowerCase(), row.code])))
export const languageNameToCode = value => {
  const raw = String(value || '').trim().toLowerCase().replaceAll('_', '-')
  return aliases[raw] || aliases[raw.split('-')[0]] || 'de'
}
