export function paragraphFormat(source) {
  let text = source.trim();
  const aligned = text.match(/^<p align="(left|center|right|justify)">([\s\S]*)<\/p>$/);
  const alignment = aligned?.[1] || 'left';
  if (aligned) text = aligned[2];
  const quote = text.startsWith('> ');
  return { text: quote ? text.slice(2) : text, alignment, quote };
}

export function inlineTokens(text) {
  const stack = [{ children: [] }];
  const append = value => stack[stack.length - 1].children.push(value);
  const open = (marker, tag) => {
    if (stack.length >= 9) append(marker);
    else stack.push({ marker, tag, children: [] });
  };
  const close = () => { const frame = stack.pop(); append({ tag: frame.tag, children: frame.children }); };
  let offset = 0;
  for (const match of text.matchAll(/\*+|<u>|<\/u>|~~/g)) {
    append(text.slice(offset, match.index));
    const marker = match[0];
    if (marker === '</u>') {
      if (stack[stack.length - 1].marker === '<u>') close(); else append(marker);
    } else if (marker === '<u>') open(marker, 'u');
    else if (marker === '~~') {
      if (stack[stack.length - 1].marker === marker) close(); else open(marker, 's');
    } else if (marker.length > 3) append(marker);
    else {
      let count = marker.length;
      while (count) {
        const top = stack[stack.length - 1].marker;
        if ((top === '*' && count !== 2) || (top === '**' && count >= 2)) { count -= top.length; close(); }
        else { const size = count >= 2 ? 2 : 1; open('*'.repeat(size), size === 2 ? 'strong' : 'em'); count -= size; }
      }
    }
    offset = match.index + marker.length;
  }
  append(text.slice(offset));
  while (stack.length > 1) { const frame = stack.pop(); append(frame.marker); frame.children.forEach(append); }
  return stack[0].children;
}

export function formatSelection(text, start, end, command) {
  start = Math.max(0, Math.min(start, text.length));
  end = Math.max(start, Math.min(end, text.length));
  const marks = { bold: ['**', '**'], italic: ['*', '*'], underline: ['<u>', '</u>'], strike: ['~~', '~~'] };
  if (marks[command]) {
    const [left, right] = marks[command];
    const selected = text.slice(start, end);
    const italicSelected = command !== 'italic' || ((selected.match(/^\*+/)?.[0].length || 0) % 2 === 1 && (selected.match(/\*+$/)?.[0].length || 0) % 2 === 1);
    const italicAround = command !== 'italic' || ((text.slice(0, start).match(/\*+$/)?.[0].length || 0) % 2 === 1 && (text.slice(end).match(/^\*+/)?.[0].length || 0) % 2 === 1);
    if (italicSelected && selected.startsWith(left) && selected.endsWith(right) && selected.length > left.length + right.length) {
      const value = selected.slice(left.length, -right.length);
      return { text: text.slice(0, start) + value + text.slice(end), start, end: start + value.length };
    }
    if (italicAround && text.slice(start - left.length, start) === left && text.slice(end, end + right.length) === right) {
      return { text: text.slice(0, start - left.length) + selected + text.slice(end + right.length), start: start - left.length, end: end - left.length };
    }
    const value = selected || 'testo';
    return { text: text.slice(0, start) + left + value + right + text.slice(end), start: start + left.length, end: start + left.length + value.length };
  }
  if (command === 'scene') {
    const before = text.slice(0, start).trimEnd();
    const after = text.slice(start).trimStart();
    const prefix = `${before}${before ? '\n\n' : ''}***\n\n`;
    return { text: prefix + after, start: prefix.length, end: prefix.length };
  }
  const alignment = { left: 'left', center: 'center', right: 'right', justify: 'justify' }[command];
  if (!alignment && command !== 'quote') return { text, start, end };
  let offset = 0;
  let difference = 0;
  const parts = text.split(/(\n\s*\n)/).map((part, index) => {
    const begin = offset;
    offset += part.length;
    if (index % 2 || !part.trim() || begin > end || (start !== end && begin === end) || offset < start) return part;
    const parsed = paragraphFormat(part);
    let value = command === 'quote' ? `${parsed.quote ? '' : '> '}${parsed.text}` : `${parsed.quote ? '> ' : ''}${parsed.text}`;
    const align = alignment || parsed.alignment;
    if (align !== 'left') value = `<p align="${align}">${value}</p>`;
    difference += value.length - part.length;
    return value;
  });
  return { text: parts.join(''), start: Math.max(0, Math.min(start, text.length + difference)), end: Math.max(0, end + difference) };
}
