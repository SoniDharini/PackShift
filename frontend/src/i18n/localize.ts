/**
 * Turns sentences that the calculators and the API already produce in English into another
 * language by matching them against templates. Nothing is recalculated and nothing is invented:
 * a sentence without a template is returned exactly as it was written.
 *
 * A template is the English sentence with {{name}} where a value sits. A placeholder written as
 * {{$name}} must itself have a translation, otherwise the template is not used.
 */
export type Templates = Record<string, string>

interface Pattern {
  pattern: RegExp
  names: string[]
  output: string
  weight: number
}

export interface Compiled {
  exact: Map<string, string>
  patterns: Pattern[]
}

const PLACEHOLDER = /\{\{(\$?\w+)\}\}/g
const SENTENCE = /(?<=[.!?])\s+(?=[A-Z₹0-9"“(])/
const LIST_SEPARATORS = ['; ', ', ', /, | and /] as const

function escape(text: string) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function compileTemplates(templates: Templates): Compiled {
  const exact = new Map<string, string>()
  const patterns: Pattern[] = []
  for (const [source, output] of Object.entries(templates)) {
    const names: string[] = []
    let body = ''
    let weight = 0
    let last = 0
    for (const match of source.matchAll(PLACEHOLDER)) {
      const chunk = source.slice(last, match.index)
      weight += chunk.length
      body += `${escape(chunk)}(.+?)`
      names.push(match[1] ?? '')
      last = (match.index ?? 0) + match[0].length
    }
    if (!names.length) {
      exact.set(source, output)
      continue
    }
    const tail = source.slice(last)
    patterns.push({ pattern: new RegExp(`^${body}${escape(tail)}$`, 's'), names, output, weight: weight + tail.length })
  }
  patterns.sort((left, right) => right.weight - left.weight)
  return { exact, patterns }
}

function whole(compiled: Compiled, text: string, depth: number): string | null {
  const exact = compiled.exact.get(text)
  if (exact !== undefined) return exact
  if (depth > 3) return null
  for (const item of compiled.patterns) {
    const match = item.pattern.exec(text)
    if (!match) continue
    const values: Record<string, string> = {}
    let usable = true
    item.names.forEach((name, index) => {
      const raw = match[index + 1] ?? ''
      const inner = phrase(compiled, raw, depth + 1)
      if (name.startsWith('$') && inner === null) usable = false
      values[name] = inner ?? raw
    })
    if (usable) return item.output.replace(PLACEHOLDER, (_all, name: string) => values[name] ?? '')
  }
  return null
}

function phrase(compiled: Compiled, raw: string, depth: number): string | null {
  const direct = whole(compiled, raw, depth) ?? whole(compiled, raw.charAt(0).toLowerCase() + raw.slice(1), depth)
  if (direct !== null) return direct
  for (const separator of LIST_SEPARATORS) {
    const parts = raw.split(separator)
    if (parts.length < 2) continue
    const translated = parts.map((part) => whole(compiled, part, depth))
    if (translated.every((part) => part !== null)) return translated.join(', ')
  }
  return null
}

/** `translated` is false when not one sentence of the text had a template. */
export function translateText(compiled: Compiled, text: string): { text: string; translated: boolean } {
  const trimmed = text.trim()
  if (!trimmed) return { text, translated: true }
  const full = whole(compiled, trimmed, 0)
  if (full !== null) return { text: full, translated: true }
  const sentences = trimmed.split(SENTENCE)
  if (sentences.length < 2) return { text, translated: false }
  let translated = false
  const parts = sentences.map((sentence) => {
    const next = whole(compiled, sentence.trim(), 0)
    if (next === null) return sentence
    translated = true
    return next
  })
  return { text: parts.join(' '), translated }
}
