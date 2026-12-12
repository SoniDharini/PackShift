import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { compileTemplates, translateText } from '../src/i18n/localize.ts'
import { formatReduction, formatSaving } from '../src/lib/format.ts'
import { buildQuotation } from '../src/lib/quotation.ts'

type Tree = { [key: string]: string | Tree }
const NAMESPACES = ['common', 'dashboard', 'packaging', 'optimization', 'vendors', 'validation']

function load(path: string): Tree {
  // Run from the frontend folder by `npm test`.
  return JSON.parse(readFileSync(`src/locales/${path}.json`, 'utf8')) as Tree
}

function flatten(tree: Tree, prefix = ''): Map<string, string> {
  const result = new Map<string, string>()
  for (const [key, value] of Object.entries(tree)) {
    if (typeof value === 'string') result.set(prefix + key, value)
    else for (const [inner, text] of flatten(value, `${prefix}${key}.`)) result.set(inner, text)
  }
  return result
}

function placeholders(text: string) {
  return [...text.matchAll(/\{\{\$?(\w+)\}\}/g)].map((match) => match[1]).sort()
}

function translator(language: 'en' | 'hi') {
  const vendors = flatten(load(`${language}/vendors`))
  return (key: string, values: Record<string, string> = {}) => {
    const text = vendors.get(key.replace('vendors:', ''))
    assert.ok(text, `missing ${key}`)
    return text.replace(/\{\{(\w+)\}\}/g, (_all, name: string) => values[name] ?? '')
  }
}

const hindi = compileTemplates(load('hi/generated') as Record<string, string>)

test('every English string has a Hindi string with the same placeholders', () => {
  for (const namespace of NAMESPACES) {
    const english = flatten(load(`en/${namespace}`))
    const translated = flatten(load(`hi/${namespace}`))
    assert.deepEqual([...translated.keys()].sort(), [...english.keys()].sort(), namespace)
    for (const [key, text] of english) {
      const other = translated.get(key) ?? ''
      assert.ok(other.trim(), `${namespace}:${key} is empty in Hindi`)
      assert.deepEqual(placeholders(other), placeholders(text), `${namespace}:${key}`)
    }
  }
})

test('Hindi strings are written in Devanagari, apart from names and codes', () => {
  for (const namespace of NAMESPACES) {
    for (const [key, text] of flatten(load(`hi/${namespace}`))) {
      if (key.startsWith('categories.') && !/[\u0900-\u097F]/.test(text)) assert.fail(`${namespace}:${key}`)
      const plain = text.replace(/\{\{\w+\}\}/g, '').replace(/PackShift|Google Maps|Google|WhatsApp|FEFCO|API|SVG|RSC|2D|3D|[₹%·—…“”0-9/.,:()| -]/g, '')
      if (plain && !/[\u0900-\u097F]/.test(plain)) assert.fail(`${namespace}:${key} has no Hindi text: ${text}`)
    }
  }
})

test('generated templates only use values that the English sentence carries', () => {
  for (const [source, output] of Object.entries(load('hi/generated') as Record<string, string>)) {
    const available = new Set(placeholders(source))
    for (const name of placeholders(output)) assert.ok(available.has(name), `${source} → ${name}`)
  }
})

test('calculator text is translated with its numbers unchanged', () => {
  assert.deepEqual(translateText(hindi, 'No change'), { text: 'कोई बदलाव नहीं', translated: true })
  assert.equal(translateText(hindi, formatReduction(12.5)).text, '12.5% छोटा')
  const saving = formatSaving({ per_box_inr: 2.5, total_inr: 250, percent: 10, direction: 'decrease' }, 'per_box_inr')
  const result = translateText(hindi, saving)
  assert.equal(result.translated, true)
  for (const number of saving.match(/\d+(\.\d+)?/g) ?? []) assert.ok(result.text.includes(number), `${number} kept in ${result.text}`)
  assert.match(result.text, /[\u0900-\u097F]/)
})

test('text without a template is returned exactly as written and reported', () => {
  const original = 'Bagasse clamshells from Acme Mills were listed at a trade fair.'
  assert.deepEqual(translateText(hindi, original), { text: original, translated: false })
  assert.deepEqual(translateText(hindi, 'PET Plastic'), { text: 'PET Plastic', translated: false })
})

test('a known sentence is translated even when an unknown one follows it', () => {
  const unknown = 'Acme Mills quoted this at a trade fair.'
  const result = translateText(hindi, `No change. ${unknown}`)
  assert.equal(result.translated, false)
  const mixed = translateText(compileTemplates({ 'No change.': 'कोई बदलाव नहीं।' }), `No change. ${unknown}`)
  assert.deepEqual(mixed, { text: `कोई बदलाव नहीं। ${unknown}`, translated: true })
})

test('identifiers, codes and units stay as they are', () => {
  assert.equal(translateText(hindi, 'Regular slotted carton · FEFCO 0201').text, 'सामान्य शिपिंग बॉक्स · FEFCO 0201')
  assert.equal(translateText(hindi, '0%').text, '0%')
})

const requirement = { productName: 'Ceramic Mug', quantity: '500', material: 'Corrugated cardboard', inside: '120 × 100 × 110 mm', outside: '126 × 106 × 122 mm', fragility: 'high' as const }

test('quotation message states the requirement in English', () => {
  const message = buildQuotation(requirement, translator('en'))
  assert.equal(
    message,
    [
      'Hello, I require 500 boxes (regular slotted carton, FEFCO 0201) for packing Ceramic Mug.',
      'Material: Corrugated cardboard.',
      'Required internal dimensions: 120 × 100 × 110 mm.',
      'Approximate external dimensions: 126 × 106 × 122 mm.',
      'The product is fragile and needs protective packaging.',
      'Please confirm manufacturing availability, material specifications, price per box, minimum order quantity, delivery time and delivery charges.',
    ].join('\n'),
  )
  assert.doesNotMatch(message, /₹/)
})

test('quotation message in Hindi keeps the name, sizes and quantity as entered', () => {
  const message = buildQuotation({ ...requirement, productName: 'चाय का कप', fragility: 'low' }, translator('hi'))
  for (const value of ['चाय का कप', '500', '120 × 100 × 110 mm', '126 × 106 × 122 mm', 'FEFCO 0201']) assert.ok(message.includes(value), value)
  assert.match(message, /^नमस्ते/)
  assert.equal(message.split('\n').length, 5)
  assert.doesNotMatch(message, /₹/)
})
