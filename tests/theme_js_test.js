// Node checks for the shared THEME-01 resolver (no DOM required).
const assert = require('assert');
const T = require('../app/static/theme.js');

const parchment = T.bundledParchment();
const glacier = {
  '@id': 'themes/glacier', schemaVersion: 1, name: 'Glacier', appearance: 'light',
  colors: { background: '#EDF3F7', surface: '#FFFFFF', text: '#192F40',
    primary: '#215C8D', accent: '#846016' }, // extension roles intentionally missing
};
const midnight = {
  '@id': 'themes/midnight', schemaVersion: 1, name: 'Midnight', appearance: 'dark',
  colors: { background: '#101B2D', surface: '#1C2A40', text: '#F2F5FA',
    primary: '#9CBFFF', accent: '#FFCA73' },
};
const themes = [parchment, glacier, midnight];

// validation
assert.ok(T.validateTheme(parchment));
assert.strictEqual(T.validateTheme({ ...parchment, schemaVersion: 2 }), null);
assert.strictEqual(T.validateTheme({ ...parchment, appearance: 'auto' }), null);
assert.strictEqual(T.validateTheme({ ...parchment, colors: { ...parchment.colors, text: 'red' } }), null);
assert.strictEqual(T.validateTheme({ ...parchment, colors: { background: '#FFFFFF' } }), null);
assert.strictEqual(T.validateTheme({ ...parchment, colors: { ...parchment.colors, text: '#12345' } }), null);

// extension defaults and sanitisation
const resolved = T.resolveColors(T.validateTheme(glacier));
assert.strictEqual(resolved.colors.mutedText, '#526074');
assert.strictEqual(resolved.colors.controlBorder, '#667487');
assert.strictEqual(resolved.colors.focus, '#215C8D');
assert.ok(resolved.flags.includes('default:mutedText'));
assert.strictEqual(resolved.colors.onPrimary, '#EDF3F7');

// missing onPrimary and low-contrast background → contrast-tested pick
const odd = T.validateTheme({
  '@id': 'themes/odd', schemaVersion: 1, name: 'Odd', appearance: 'light',
  colors: { background: '#777777', surface: '#FFFFFF', text: '#000000',
    primary: '#808080', accent: '#000000' },
});
const oddRes = T.resolveColors(odd);
assert.ok(oddRes.flags.includes('adjusted:onPrimary'));
assert.ok(T.contrastRatio(oddRes.colors.onPrimary, '#808080') >= 4.5);

// precedence: explicit app > global > suggested > bundled fallback
let r = T.resolveTheme({ applications: { mail: 'themes/midnight' }, globalTheme: 'themes/glacier' }, themes, 'mail');
assert.strictEqual(r.theme.id, 'themes/midnight'); assert.strictEqual(r.source, 'app');
r = T.resolveTheme({ applications: {}, globalTheme: 'themes/midnight' }, themes, 'horizon');
assert.strictEqual(r.theme.id, 'themes/midnight'); assert.strictEqual(r.source, 'global');
r = T.resolveTheme({ applications: {}, globalTheme: null }, themes, 'mail');
assert.strictEqual(r.theme.id, 'themes/midnight'); assert.strictEqual(r.source, 'suggested');
// missing/invalid references never block opening
r = T.resolveTheme({ applications: { mail: 'themes/missing' }, globalTheme: 'themes/nope' }, themes, 'mail');
assert.strictEqual(r.theme.id, 'themes/midnight'); assert.ok(r.flags.includes('missing:app-reference'));
r = T.resolveTheme({ applications: {}, globalTheme: null }, [], 'mail');
assert.strictEqual(r.theme.id, 'themes/parchment'); assert.strictEqual(r.source, 'fallback');
r = T.resolveTheme({ applications: {}, globalTheme: null }, [parchment], 'mail');
assert.strictEqual(r.theme.id, 'themes/parchment');

// unknown extension roles are not carried into CSS tokens
const unknownRole = T.resolveTheme({ applications: {}, globalTheme: null }, [{
  ...parchment, colors: { ...parchment.colors, arbitraryCss: '#000000' },
}], 'mail');
const css = T.resolveCssColors(unknownRole.theme);
assert.ok(Object.keys(css).every((k) => k.startsWith('--color-')));
assert.ok(!Object.keys(css).some((k) => k.includes('arbitrary')));

// app id mapping and preference normalisation
assert.strictEqual(T.appIdFromPath('/mail/'), 'mail');
assert.strictEqual(T.appIdFromPath('/horizon/'), 'horizon');
assert.strictEqual(T.appIdFromPath('/radars/'), 'radar-explorer');
assert.deepStrictEqual(T.normalizePrefs({ globalTheme: 'themes/x', applications: { a: 'themes/y', bad: 3 } }),
  { globalTheme: 'themes/x', applications: { a: 'themes/y' } });

console.log('theme.js tests passed');
