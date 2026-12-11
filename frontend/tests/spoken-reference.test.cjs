const assert = require('node:assert/strict');
const {test} = require('node:test');
const {prepareScriptureQuestion: prepare, formatDictatedReference} = require('../app/lib/prepareScriptureQuestion.ts');

test('spoken Scripture formatting preserves explicit boundaries', () => {
  for (const [input, expected] of [
    ['John Chapter 3', 'John 3'],
    ['John chapter three.', 'John 3'],
    ['John chapter 3 verses 16 to18', 'John 3:16-18'],
    ['John chapter three verses sixteen through eighteen', 'John 3:16-18'],
    ['John, chapter 3, verse 16.', 'John 3:16'],
    ['John chapter three verse sixteen', 'John 3:16'],
    ['JOHN CHAPTER THREE, VERSE THIRTY-SIX!', 'JOHN 3:36'],
    ['1 John chapter four verse seven', '1 John 4:7'],
    ['Psalm chapter one hundred and nineteen verse one hundred seventy-six', 'Psalm 119:176'],
  ]) assert.deepEqual(prepare(input), {lookup: expected});
});

test('compact references reach the server for validation', () => {
  for (const input of ['John 316','John, 316','john316 through 18','John 3:16','1 John 4:7','Psalm 150','What does John say about love?','What happened in 2020?']) {
    assert.deepEqual(prepare(input), {lookup: input});
  }
});

test('dictation displays only a unique, validated compact reference', () => {
  const books = { John: { 2: 25, 3: 36, 21: 25 }, Psalm: { 119: 176, 150: 6 } };
  assert.equal(formatDictatedReference('John Chapter 3', books), 'John 3');
  assert.equal(formatDictatedReference('John Chapter 3 verse 16', books), 'John 3:16');
  assert.equal(formatDictatedReference('John chapter 3 verses 16 to18', books), 'John 3:16-18');
  assert.equal(formatDictatedReference('John, 316', books), 'John 3:16');
  assert.equal(formatDictatedReference('john316 through 18', books), 'John 3:16-18');
  assert.equal(formatDictatedReference('John 3-16-18', books), 'John 3:16-18');
  assert.equal(formatDictatedReference('john chapter 3 verses 1618', books), 'John 3:16-18');
  assert.equal(formatDictatedReference('john 3:1618', books), 'John 3:16-18');
  for (const input of ['John 216', 'Psalm 119:1112', 'Psalm 119:176', 'John 3:9999', 'John 3-18-16', 'John chapter 3 verses 18 to 16', 'John 3-16-99', 'Jon 3-16-18', 'john316 through 15', 'Psalm 150', '316', 'What does God say about love?', 'What does John chapter 3 mean?']) {
    assert.equal(formatDictatedReference(input, books), input);
  }
  assert.equal(formatDictatedReference('John, 316'), 'John, 316');
});
