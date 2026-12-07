export function insertAtBoundary(text, offset, paragraph) {
  if (!Number.isInteger(offset) || offset < 0 || offset > text.length) throw new Error('Punto di inserimento non valido.');
  const value = paragraph.trim();
  if (!value) throw new Error('Scrivi il paragrafo da inserire.');
  const before = text.slice(0, offset);
  const after = text.slice(offset);
  const leading = before && !/\r?\n[\t ]*\r?\n$/.test(before) ? '\n\n' : '';
  const trailing = after && !/^\r?\n[\t ]*\r?\n/.test(after) ? '\n\n' : '';
  return before + leading + value + trailing + after;
}

export function removeParagraph(text, start, end) {
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start || end > text.length) throw new Error('Paragrafo non valido.');
  const before = text.slice(0, start);
  const after = text.slice(end);
  if (!after) return before.replace(/\r?\n[\t ]*\r?\n$/, '');
  return before + after.replace(/^\r?\n[\t ]*\r?\n/, '');
}
