"""Impaginazione CPU del manoscritto con il motore PDF già usato dallo studio."""
import html
from io import BytesIO
from time import monotonic
from .formatting import FORMAT_CSS, prose_html


def render_pdf(title: str, chapters: list[dict]) -> bytes:
    try:
        import fitz
    except ImportError as exc:
        raise ValueError("Esportazione PDF non disponibile: PyMuPDF mancante. Puoi usare Stampa e Salva come PDF.") from exc

    sections = []
    for chapter in chapters:
        part = f'<p class="part">{html.escape(chapter["part_title"])}</p>' if chapter.get("part_title") else ""
        sections.append(f'<section>{part}<p class="label">CAPITOLO {chapter["number"]}</p>'
                        f'<h1>{html.escape(chapter["title"])}</h1>{prose_html(chapter["text"])}</section>')
    sections.insert(0, f'<h1 class="cover">{html.escape(title)}</h1>')
    css = """
    body { font-family: serif; font-size: 11pt; line-height: 1.5; color: #242424; }
    .cover { text-align: center; padding-top: 160pt; font-size: 30pt; }
    h1 { font-size: 23pt; text-align: center; margin-bottom: 32pt; }
    .label, .part, .scene { text-align: center; }
    .label { font-size: 9pt; margin-top: 30pt; }
    p { margin: 0 0 10pt; orphans: 3; widows: 3; }
    .scene { text-align: center; margin: 15pt 0; }
    """ + FORMAT_CSS
    output = BytesIO()
    deadline = monotonic() + 120
    pages = 0
    try:
        page = fitz.paper_rect("a4")
        frame = page + (58, 60, -58, -60)
        with fitz.DocumentWriter(output) as writer:
            # Ogni capitolo usa una nuova sequenza di pagine: il motore non applica i salti CSS.
            for source in sections:
                story = fitz.Story(html=source, user_css=css)
                more = True
                while more:
                    if monotonic() > deadline or pages >= 6000:
                        raise ValueError("Limite di tempo o pagine raggiunto durante l'impaginazione")
                    pages += 1
                    device = writer.begin_page(page)
                    more, _filled = story.place(frame)
                    story.draw(device)
                    writer.end_page()
        with fitz.open(stream=output.getvalue(), filetype="pdf") as document:
            document.set_metadata({"title": title, "creator": "Sigma Studio - Libri"})
            for number, sheet in enumerate(document, 1):
                if number > 1:
                    sheet.insert_textbox(fitz.Rect(58, page.height - 42, page.width - 58, page.height - 22),
                                         str(number - 1), fontname="Times-Roman", fontsize=9, align=1)
            return document.tobytes(garbage=4, deflate=True)
    except Exception as exc:
        raise ValueError("Impossibile impaginare il PDF; puoi usare Stampa e Salva come PDF.") from exc
