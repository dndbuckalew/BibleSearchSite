// Normalize Scripture input before submitting a lookup.
const book = '(?:[1-3]\\s*)?\\p{L}[\\p{L}\\p{M}]*(?:[ .]+\\p{L}[\\p{L}\\p{M}]*)*';
const spokenReference = new RegExp(
  '^(' + book + ')[\\s,.:;]+chapter[\\s,.:;]+(\\d+|[a-z -]+?)(?:[\\s,.:;]+verses?[\\s,.:;]+(\\d+|[a-z -]+?)(?:\\s+(?:through|to)\\s*(\\d+|[a-z -]+?))?)?[\\s.!?,;]*$',
  'iu',
);
const smallNumbers = ' one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');
const tens = '  twenty thirty forty fifty sixty seventy eighty ninety'.split(' ');

function spokenNumber(value: string): string | undefined {
  if (/^\d+$/.test(value)) return value;
  let words = value.toLowerCase().trim().split(/[\s-]+/);
  let hundreds = 0;
  const first = smallNumbers.indexOf(words[0]);
  if (first > 0 && first < 10 && words[1] === 'hundred') {
    hundreds = first * 100;
    words = words.slice(2);
    if (!words.length) return String(hundreds);
    if (words[0] === 'and') words = words.slice(1);
  }
  if (words.length === 1) {
    const small = smallNumbers.indexOf(words[0]);
    if (small > 0) return String(hundreds + small);
  }
  const ten = tens.indexOf(words[0]);
  if (ten < 2) return undefined;
  if (words.length === 1) return String(hundreds + ten * 10);
  const unit = smallNumbers.indexOf(words[1]);
  if (words.length === 2 && unit > 0 && unit < 10) return String(hundreds + ten * 10 + unit);
}

export function prepareScriptureQuestion(original: string) {
  const question = original.trim();
  const spoken = spokenReference.exec(question);
  if (spoken) {
    const [, name, chapterWords, verseWords, endWords] = spoken;
    const chapter = spokenNumber(chapterWords);
    if (chapter && verseWords === undefined) return { lookup: name + ' ' + chapter };
    const verse = verseWords === undefined ? undefined : spokenNumber(verseWords);
    if (chapter && verse) {
      const start = name + ' ' + chapter + ':' + verse;
      if (endWords === undefined) return { lookup: start };
      const end = spokenNumber(endWords);
      if (end && Number(end) >= Number(verse)) return { lookup: start + '-' + end };
    }
  }
  return { lookup: original };
}

export type ReferenceChapters = Record<string, Record<string, number>>;

const dictatedCompactReference = /^((?:[1-3]\s*)?\p{L}+(?:\s+\p{L}+)*)\s*,?\s*([0-9]{3,})(?:\s+through\s+([0-9]{1,3}))?[.!?,;]*$/iu;

const dictatedDashRange = /^((?:[1-3]\s*)?\p{L}+(?:\s+\p{L}+)*)\s+([1-9][0-9]{0,2})\s*[-–]\s*([1-9][0-9]{0,2})\s*[-–]\s*([1-9][0-9]{0,2})[.!?,;]*$/iu;

const dictatedMergedRange = /^((?:[1-3]\s*)?\p{L}+(?:\s+\p{L}+)*)\s+([1-9][0-9]{0,2}):([1-9][0-9]{3,5})[.!?,;]*$/iu;

export function formatDictatedReference(question: string, books?: ReferenceChapters): string {
  const spoken = prepareScriptureQuestion(question).lookup;
  if (!books) return spoken;

  const text = spoken.trim();
  const mergedRange = dictatedMergedRange.exec(text);
  if (!mergedRange && spoken !== question) return spoken;

  const range = dictatedDashRange.exec(text);
  const match = mergedRange ?? range ?? dictatedCompactReference.exec(text);
  if (!match) return spoken;

  const bookText = match[1].replace(/\s+/g, ' ').toLowerCase();
  const book = Object.keys(books).find(name => name.toLowerCase() === bookText);
  if (!book) return spoken;

  if (mergedRange) {
    const [, , chapter, digits] = mergedRange;
    const verseCount = books[book][chapter];
    const ranges: string[] = [];
    for (let boundary = 1; boundary <= 3 && boundary < digits.length; boundary++) {
      const first = digits.slice(0, boundary);
      const last = digits.slice(boundary);
      if (last.startsWith('0') || last.length > 3) continue;
      if (Number(first) < Number(last) && Number(last) <= verseCount) {
        ranges.push(book + ' ' + chapter + ':' + first + '-' + last);
      }
    }
    return ranges.length === 1 ? ranges[0] : spoken;
  }

  if (range) {
    const [, , chapter, first, last] = range;
    return Number(first) <= Number(last) && Number(last) <= books[book][chapter]
      ? book + ' ' + chapter + ':' + first + '-' + last
      : question;
  }

  const [, , spokenDigits, spokenEnd] = match;
  const digits = spokenDigits.replace(/^0+/, '');
  const end = spokenEnd === undefined ? undefined : Number(spokenEnd);
  if (end === undefined && Number(digits) <= 150) return question;

  const valid: string[] = [];
  for (let boundary = 1; boundary <= 3 && boundary < digits.length; boundary++) {
    const chapter = digits.slice(0, boundary);
    const verseText = digits.slice(boundary);
    if (verseText.length > 3 || verseText.startsWith('0')) continue;
    const verse = Number(verseText);
    const lastVerse = end ?? verse;
    if (verse <= lastVerse && lastVerse <= books[book][chapter]) {
      valid.push(book + ' ' + chapter + ':' + verse + (end === undefined ? '' : '-' + end));
    }
  }
  return valid.length === 1 ? valid[0] : question;
}
