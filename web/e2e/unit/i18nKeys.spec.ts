import { test, expect } from '@playwright/test';
import { readFileSync, readdirSync, statSync } from 'fs';
import { join, relative } from 'path';

// Every literal translation key the code asks for exists in English and Swedish. A missing key
// shows its raw name in the UI (`workspace.notes`, `common.close` and `reports.letterheadDeleted`
// did), and nothing else catches it: the build passes and vue-i18n only warns in the console.
// Keys built at run time (t(`kinds.${kind}`)) are not literal and are not checked here.

const SRC = join(__dirname, '../../src');

function sourceFiles(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (name !== 'locales') sourceFiles(path, out);
    } else if (/\.(vue|js|ts)$/.test(name)) out.push(path);
  }
  return out;
}

const lookup = (dict: any, key: string) =>
  key.split('.').reduce((node, part) => (node && typeof node === 'object' ? node[part] : undefined), dict);

test('every translation key used in the code exists in both languages', async () => {
  // the transpiler may wrap the ES default export once more
  const unwrap = (m: { default: any }) => (m.default?.common ? m.default : m.default?.default);
  const en = unwrap(await import('../../src/i18n/locales/en.js'));
  const sv = unwrap(await import('../../src/i18n/locales/sv.js'));

  const used = new Map<string, string>();
  for (const file of sourceFiles(SRC)) {
    const text = readFileSync(file, 'utf8');
    // t('a.b'), $t('a.b'), te('a.b') with a dotted literal key
    for (const m of text.matchAll(/(?<![\w.])(?:t|\$t|te)\(\s*['"]([a-zA-Z]\w*(?:\.\w+)+)['"]/g)) {
      if (!used.has(m[1])) used.set(m[1], relative(SRC, file));
    }
  }
  expect(used.size).toBeGreaterThan(1000); // the scan found the code (guards against a broken regex)

  const missing = [...used]
    .flatMap(([key, file]) => [
      typeof lookup(en, key) === 'string' ? null : `en: ${key} (${file})`,
      typeof lookup(sv, key) === 'string' ? null : `sv: ${key} (${file})`,
    ])
    .filter(Boolean);
  expect(missing).toEqual([]);
});
