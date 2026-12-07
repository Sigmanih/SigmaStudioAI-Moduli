"""Formattazione limitata e condivisa fra HTML stampabile e PDF, senza HTML arbitrario."""
import html
import re

INLINE = re.compile(r'\*+|<u>|</u>|~~')
ALIGNED = re.compile(r'^<p align="(left|center|right|justify)">(.*)</p>$', re.S)
FORMAT_CSS = """
.align-left { text-align: left; } .align-center { text-align: center; }
.align-right { text-align: right; } .align-justify { text-align: justify; }
.quotation { margin-left: 20pt; padding-left: 12pt; border-left: 2pt solid #999; font-style: italic; }
u { text-decoration: underline; } s { text-decoration: line-through; }
"""


def inline_html(text: str) -> str:
    stack = [{'pieces': []}]

    def append(value):
        stack[-1]['pieces'].append(value)

    def start(marker, tag):
        if len(stack) >= 9:
            append(html.escape(marker))
        else:
            stack.append({'marker': marker, 'tag': tag, 'pieces': []})

    def close():
        frame = stack.pop()
        append(f'<{frame["tag"]}>{"".join(frame["pieces"])}</{frame["tag"]}>')

    offset = 0
    for match in INLINE.finditer(text):
        append(html.escape(text[offset:match.start()]))
        marker = match[0]
        top = stack[-1].get('marker')
        if marker == '</u>':
            if top == '<u>':
                close()
            else:
                append(html.escape(marker))
        elif marker == '<u>':
            start(marker, 'u')
        elif marker == '~~':
            if top == marker:
                close()
            else:
                start(marker, 's')
        elif len(marker) > 3:
            append(marker)
        else:
            count = len(marker)
            while count:
                top = stack[-1].get('marker')
                if (top == '*' and count != 2) or (top == '**' and count >= 2):
                    count -= len(top)
                    close()
                else:
                    size = 2 if count >= 2 else 1
                    start('*' * size, 'strong' if size == 2 else 'em')
                    count -= size
        offset = match.end()
    append(html.escape(text[offset:]))
    while len(stack) > 1:
        frame = stack.pop()
        append(html.escape(frame['marker']) + ''.join(frame['pieces']))
    return ''.join(stack[0]['pieces'])


def prose_html(text: str) -> str:
    blocks = []
    for paragraph in re.split(r'\n\s*\n', text):
        value = paragraph.strip()
        if not value:
            continue
        if value in ('***', '---'):
            blocks.append('<div class="scene" aria-label="Cambio di scena">* * *</div>')
            continue
        match = ALIGNED.fullmatch(value)
        alignment = match[1] if match else 'left'
        if match:
            value = match[2]
        quote = value.startswith('> ')
        if quote:
            value = value[2:]
        content = inline_html(value).replace('\n', '<br>')
        classes = f'align-{alignment}' + (' quotation' if quote else '')
        blocks.append(f'<p class="{classes}">{content}</p>')
    return '\n'.join(blocks)
