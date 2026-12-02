import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

test('the app entry declares a favicon backed by a public SVG', () => {
  const html = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
  assert.match(html, /<link\b(?=[^>]*\brel="icon")(?=[^>]*\bhref="\/favicon\.svg")[^>]*>/)

  const svg = readFileSync(new URL('../../public/favicon.svg', import.meta.url), 'utf8')
  assert.match(svg, /<svg\b[^>]*\bxmlns="http:\/\/www\.w3\.org\/2000\/svg"/)
})
