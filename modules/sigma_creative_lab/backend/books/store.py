"""Manoscritti versionati: transazioni locali, revisioni legate al testo e ripresa."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import html
from itertools import islice
import json
from pathlib import Path
import re
import sqlite3
import uuid

from core import paths

MAX_CHAPTERS = 512
MAX_TEXT = 200_000
MAX_MANUSCRIPT = 4_000_000
PASSES = ("continuity", "clarity", "dramaturgy", "style")
HEADING = re.compile(r"^#{2,3} Capitolo (\d+)\s*[—–-]\s*(.+?)\s*$", re.MULTILINE)
PART = re.compile(r"^## (?!Capitolo\s)(.+?)\s*$", re.MULTILINE)


def books_dir() -> Path:
    return paths.works_area("creative/libri")


def _text(value, label: str, maximum: int, empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()):
        raise ValueError(f"{label}: testo richiesto, massimo {maximum} caratteri")
    return value


def _number(value, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"Intero richiesto fra {minimum} e {maximum}")
    return value


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _chapter_hash(title: str, text: str, summary: str) -> str:
    return digest(json.dumps([title, text, summary], ensure_ascii=False))


def _title(value, label="Titolo") -> str:
    value = _text(value, label, 300)
    if "\n" in value or "\r" in value:
        raise ValueError(f"{label}: usare una sola riga")
    return value


def _json(value, maximum=100_000) -> str:
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if len(encoded) > maximum:
        raise ValueError("Contesto troppo grande: ridurre i dati prima del salvataggio")
    return encoded


def _folder(book_id: str) -> Path:
    if not isinstance(book_id, str) or not re.fullmatch(r"[a-f0-9]{32}", book_id):
        raise ValueError("Identificativo libro non valido")
    root = books_dir().resolve()
    folder = (root / book_id).resolve()
    if folder.parent != root or (folder / "book.sqlite3").resolve().parent != folder:
        raise ValueError("Percorso libro fuori dall'area consentita")
    return folder


@contextmanager
def _db(book_id: str, write: bool = False):
    target = _folder(book_id) / "book.sqlite3"
    if not target.is_file():
        raise ValueError("Libro non trovato")
    if target.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("Archivio oltre il limite di lettura")
    connection = sqlite3.connect(target, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        if write:
            connection.execute("BEGIN IMMEDIATE")
        else:
            connection.execute("PRAGMA query_only=ON")
            connection.execute("BEGIN")
        yield connection
        if write:
            connection.commit()
    except Exception:
        if write:
            connection.rollback()
        raise
    finally:
        connection.close()


def _meta(db) -> dict:
    return {row["key"]: json.loads(row["value"]) for row in db.execute("SELECT key,value FROM metadata")}


def _put_meta(db, key, value):
    db.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (key, _json(value)))


def _chapter(db, number: int) -> dict:
    row = db.execute("SELECT * FROM chapters WHERE number=?", (number,)).fetchone()
    if row is None:
        raise ValueError(f"Capitolo {number} non trovato")
    return dict(row)


def _reviews(db, number: int, sha256: str, revision: int) -> dict:
    return {row["pass_name"]: {**dict(row), "findings": json.loads(row["findings"])}
            for row in db.execute("SELECT * FROM reviews WHERE number=? AND sha256=? AND revision=?",
                                  (number, sha256, revision))}


def _index(db, revision: int) -> list[dict]:
    result = []
    for row in db.execute("SELECT number,title,summary,sha256,length(text) AS characters FROM chapters ORDER BY number"):
        chapter = dict(row)
        chapter["summary_preview"] = chapter.pop("summary")[:240]
        reviews = _reviews(db, row["number"], row["sha256"], revision)
        chapter["reviews"] = {key: value["verdict"] for key, value in reviews.items()}
        chapter["reviewed"] = all(reviews.get(p, {}).get("verdict") == "pass" for p in PASSES)
        result.append(chapter)
    return result


def create(title: str, manuscript: str = "") -> dict:
    title = _title(title)
    manuscript = _text(manuscript, "Manoscritto", MAX_MANUSCRIPT, empty=True)
    headings = list(HEADING.finditer(manuscript))
    if manuscript.strip() and not headings:
        raise ValueError("Importare capitoli con intestazioni '### Capitolo 1 — Titolo'")
    if len(headings) > MAX_CHAPTERS:
        raise ValueError("Troppi capitoli")
    chapters = []
    parts = {}
    part_markers = list(PART.finditer(manuscript))
    previous_part = None
    for i, match in enumerate(headings):
        number = int(match.group(1))
        if number != i + 1:
            raise ValueError("I capitoli importati devono essere consecutivi a partire da 1")
        end = headings[i + 1].start() if i + 1 < len(headings) else len(manuscript)
        following_parts = [p for p in part_markers if match.end() <= p.start() < end]
        if following_parts:
            if i + 1 == len(headings):
                raise ValueError("Intestazione di parte senza un capitolo successivo")
            end = following_parts[0].start()
        preceding_parts = [p for p in part_markers if p.start() < match.start()]
        current_part = preceding_parts[-1].group(1) if preceding_parts else None
        if current_part and current_part != previous_part:
            parts[str(number)] = current_part
            previous_part = current_part
        body = manuscript[match.end():end].strip()
        chapters.append((number, _title(match.group(2), "Titolo capitolo"),
                         _text(body, "Capitolo", MAX_TEXT)))
    book_id = uuid.uuid4().hex
    folder = _folder(book_id)
    folder.mkdir(parents=True, exist_ok=False)
    connection = sqlite3.connect(folder / "book.sqlite3", timeout=5)
    try:
        connection.executescript("""
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE chapters(number INTEGER PRIMARY KEY, title TEXT NOT NULL,
                text TEXT NOT NULL, summary TEXT NOT NULL, sha256 TEXT NOT NULL);
            CREATE TABLE versions(id INTEGER PRIMARY KEY, number INTEGER NOT NULL,
                title TEXT NOT NULL, text TEXT NOT NULL, summary TEXT NOT NULL,
                sha256 TEXT NOT NULL, reason TEXT NOT NULL);
            CREATE TABLE reviews(number INTEGER NOT NULL, pass_name TEXT NOT NULL,
                sha256 TEXT NOT NULL, revision INTEGER NOT NULL, verdict TEXT NOT NULL,
                reason TEXT NOT NULL, findings TEXT NOT NULL, PRIMARY KEY(number,pass_name));
        """)
        for key, value in {"title": title, "revision": 0, "brief": {}, "outline": [],
                           "source_sha256": digest(manuscript), "parts": parts}.items():
            _put_meta(connection, key, value)
        for number, chapter_title, body in chapters:
            sha = _chapter_hash(chapter_title, body, "")
            connection.execute("INSERT INTO chapters VALUES (?,?,?,?,?)", (number, chapter_title, body, "", sha))
            connection.execute("INSERT INTO versions(number,title,text,summary,sha256,reason) VALUES (?,?,?,?,?,?)",
                               (number, chapter_title, body, "", sha, "Importazione originale"))
        connection.commit()
    finally:
        connection.close()
    return {"book_id": book_id, "title": title, "chapters": len(chapters), "revision": 0,
            "source_sha256": digest(manuscript), "path": str(folder)}


def list_books() -> dict:
    root = books_dir()
    if not root.exists():
        return {"books": [], "truncated": False}
    result = []
    entries = list(islice(root.iterdir(), 501))
    for folder in entries[:500]:
        if folder.is_symlink() or not re.fullmatch(r"[a-f0-9]{32}", folder.name):
            continue
        try:
            with _db(folder.name) as db:
                meta = _meta(db)
                result.append({"book_id": folder.name, "title": meta["title"], "revision": meta["revision"]})
        except (OSError, sqlite3.Error, ValueError):
            result.append({"book_id": folder.name, "error": "Archivio non leggibile"})
    return {"books": result, "truncated": len(entries) > 500}


def get(book_id: str, chapter: int = 0, offset: int = 0, limit: int = 12_000) -> dict:
    _number(chapter, 0, MAX_CHAPTERS)
    _number(offset, 0, MAX_TEXT)
    _number(limit, 1, 24_000)
    with _db(book_id) as db:
        meta = _meta(db)
        if not chapter:
            index = _index(db, meta["revision"])
            outline = meta.pop("outline")
            end = offset + 40
            more = end < max(len(index), len(outline))
            return {"book_id": book_id, **meta, "chapters": index[offset:end],
                    "outline": outline[offset:end], "total_chapters": len(index),
                    "total_planned": len(outline), "has_more": more,
                    "next_offset": end if more else None}
        data = _chapter(db, chapter)
        text = data.pop("text")
        end = min(offset + limit, len(text))
        part = meta.get("parts", {}).get(str(chapter))
        if chapter <= len(meta["outline"]):
            part = meta["outline"][chapter - 1].get("part_title") or part
        return {"book_id": book_id, **data, "part_title": part, "text": text[offset:end], "offset": offset,
                "total_characters": len(text), "has_more": end < len(text),
                "next_offset": end if end < len(text) else None,
                "reviews": _reviews(db, chapter, data["sha256"], meta["revision"])}


def set_brief(book_id: str, brief: dict, outline: list, expected_revision: int) -> dict:
    if not isinstance(brief, dict) or not all(brief.get(k) for k in ("canon", "style", "scope", "characters", "narrative")):
        raise ValueError("La bibbia deve contenere canon, style, scope, characters e narrative")
    if not isinstance(outline, list) or not 1 <= len(outline) <= MAX_CHAPTERS:
        raise ValueError("Scaletta richiesta, da 1 a 512 capitoli")
    _json(brief, 24_000)
    _json(outline, 64_000)
    for i, item in enumerate(outline):
        if not isinstance(item, dict) or item.get("number") != i + 1:
            raise ValueError("Scaletta consecutiva a partire da 1")
        _number(item.get("number"), 1, MAX_CHAPTERS)
        _title(item.get("title"), "Titolo scaletta")
        if item.get("part_title"):
            _title(item["part_title"], "Titolo parte")
        _text(item.get("objective"), "Obiettivo del capitolo", 6000)
    _number(expected_revision, 0, 1_000_000)
    with _db(book_id, True) as db:
        meta = _meta(db)
        if meta["revision"] != expected_revision:
            raise ValueError("Bibbia modificata: rileggere il libro prima di aggiornare")
        if db.execute("SELECT COALESCE(MAX(number),0) FROM chapters").fetchone()[0] > len(outline):
            raise ValueError("La scaletta non può eliminare capitoli già scritti")
        for key, value in (("brief", brief), ("outline", outline), ("revision", expected_revision + 1)):
            _put_meta(db, key, value)
    return {"revision": expected_revision + 1, "reviews_invalidated": True}


def save_chapter(book_id: str, chapter: int, title: str, text: str, summary: str,
                 expected_sha256: str, expected_revision: int, reason: str) -> dict:
    _number(chapter, 1, MAX_CHAPTERS)
    _title(title, "Titolo capitolo")
    _text(text, "Capitolo", MAX_TEXT)
    _text(summary, "Riepilogo di continuità", 4000)
    _text(reason, "Motivo della modifica", 1500)
    if HEADING.search(text):
        raise ValueError("Salvare un solo corpo di capitolo, senza intestazioni di altri capitoli")
    _number(expected_revision, 0, 1_000_000)
    sha = _chapter_hash(title, text, summary)
    with _db(book_id, True) as db:
        meta = _meta(db)
        if meta["revision"] != expected_revision:
            raise ValueError("Bibbia modificata: rileggere il contesto prima di scrivere")
        current = db.execute("SELECT sha256 FROM chapters WHERE number=?", (chapter,)).fetchone()
        if (current[0] if current else "") != expected_sha256:
            raise ValueError("Testo modificato: rileggere il capitolo prima di scrivere")
        maximum = db.execute("SELECT COALESCE(MAX(number),0) FROM chapters").fetchone()[0]
        if not current and chapter != maximum + 1:
            raise ValueError("Non si possono saltare capitoli")
        total = db.execute("SELECT COALESCE(SUM(length(text)),0) FROM chapters WHERE number<>?", (chapter,)).fetchone()[0]
        if total + len(text) > MAX_MANUSCRIPT:
            raise ValueError("Manoscritto oltre il limite di dimensione")
        outline = meta["outline"]
        if outline and (chapter > len(outline) or title != outline[chapter - 1]["title"]):
            raise ValueError("Titolo o numero non corrispondente alla scaletta")
        db.execute("INSERT OR REPLACE INTO chapters VALUES (?,?,?,?,?)", (chapter, title, text, summary, sha))
        cursor = db.execute("INSERT INTO versions(number,title,text,summary,sha256,reason) VALUES (?,?,?,?,?,?)",
                            (chapter, title, text, summary, sha, reason))
        # Le correzioni a monte cambiano anche il contesto delle revisioni successive.
        db.execute("DELETE FROM reviews WHERE number>=?", (chapter,))
        version = cursor.lastrowid
    return {"chapter": chapter, "sha256": sha, "version": version,
            "reviews_invalidated_from": chapter, "characters": len(text)}


def review(book_id: str, chapter: int, expected_sha256: str, expected_revision: int,
           pass_name: str, verdict: str, reason: str, findings: list) -> dict:
    _number(chapter, 1, MAX_CHAPTERS)
    _number(expected_revision, 0, 1_000_000)
    if pass_name not in PASSES or verdict not in ("pass", "revise"):
        raise ValueError("Passaggio o verdetto non valido")
    _text(reason, "Motivazione editoriale", 4000)
    if not isinstance(findings, list) or len(findings) > 50:
        raise ValueError("Massimo 50 osservazioni per revisione")
    if verdict == "revise" and not findings:
        raise ValueError("Indicare almeno un problema con citazione del testo")
    if verdict == "pass" and findings:
        raise ValueError("Risolvere i problemi prima di segnare pass")
    with _db(book_id, True) as db:
        data = _chapter(db, chapter)
        revision = _meta(db)["revision"]
        if data["sha256"] != expected_sha256 or revision != expected_revision:
            raise ValueError("Revisione obsoleta: rileggere testo e bibbia")
        for item in findings:
            if not isinstance(item, dict):
                raise ValueError("Osservazione non valida")
            quote = _text(item.get("quote"), "Citazione", 2000)
            _text(item.get("issue"), "Problema", 2000)
            _text(item.get("suggestion"), "Correzione proposta", 2000)
            if quote not in data["text"]:
                raise ValueError("Citazione assente dal capitolo corrente")
        db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?)",
                   (chapter, pass_name, data["sha256"], revision, verdict, reason, _json(findings)))
    return {"chapter": chapter, "pass_name": pass_name, "verdict": verdict,
            "notice": "Valutazione editoriale registrata; non è una certificazione automatica della qualità"}


def next_work(book_id: str) -> dict:
    with _db(book_id) as db:
        meta = _meta(db)
        if not meta["brief"] or not meta["outline"]:
            return {"action": "plan", "role": "book_editor", "reason": "Definire bibbia, stile e confine del libro"}
        index = _index(db, meta["revision"])
        for chapter in index:
            if not chapter["summary_preview"]:
                return {"action": "summarize", "chapter": chapter["number"], "role": "book_author"}
            reviews = _reviews(db, chapter["number"], chapter["sha256"], meta["revision"])
            for pass_name in PASSES:
                result = reviews.get(pass_name)
                if result and result["verdict"] == "revise":
                    return {"action": "revise", "chapter": chapter["number"], "role": "book_author", "review": result}
                if not result:
                    return {"action": "review", "chapter": chapter["number"], "role": "book_editor", "pass_name": pass_name}
        if len(index) < len(meta["outline"]):
            from .editorial import _records
            cards = _records(db)
            if cards and not any(row["kind"] == "scenes" and row["status"] != "archived" and
                                 row["data"]["chapter"] == len(index) + 1 for row in cards):
                return {"action": "prepare_chapter", "chapter": len(index) + 1, "role": "book_editor",
                        "plan": meta["outline"][len(index)]}
            return {"action": "draft", "chapter": len(index) + 1, "role": "book_author",
                    "plan": meta["outline"][len(index)]}
        from .editorial import FULL_PASSES, _full_status
        whole = _full_status(db)
        for pass_name in FULL_PASSES:
            result = whole["reviews"].get(pass_name)
            if result and result["verdict"] == "revise":
                return {"action": "revise_book", "role": "book_author", "review": result}
            if not result:
                return {"action": "review_book", "role": "book_editor", "pass_name": pass_name,
                        "snapshot": whole["snapshot"]}
        return {"action": "complete", "chapters": len(index),
                "notice": "Scaletta, letture dei capitoli e revisioni del libro completate sulla stessa versione"}


def context(book_id: str, chapter: int) -> dict:
    _number(chapter, 1, MAX_CHAPTERS)
    with _db(book_id) as db:
        meta = _meta(db)
        if not meta["outline"] or chapter > len(meta["outline"]):
            raise ValueError("Capitolo fuori dalla scaletta")
        summaries = [dict(row) for row in db.execute(
            "SELECT number,title,summary FROM chapters WHERE number<? ORDER BY number", (chapter,))]
        previous = db.execute("SELECT text FROM chapters WHERE number=?", (chapter - 1,)).fetchone()
        # Il budget viene esposto, non si lascia credere all'agente di aver letto tutto.
        selected = summaries[-12:]
        from .editorial import chapter_context
        return {"book_id": book_id, "revision": meta["revision"], "brief": meta["brief"],
                "plan": meta["outline"][chapter - 1], "recent_summaries": selected,
                "omitted_summaries": max(0, len(summaries) - len(selected)),
                "missing_summaries": [row["number"] for row in summaries if not row["summary"]],
                "previous_tail": previous[0][-6000:] if previous else "",
                "previous_tail_truncated": bool(previous and len(previous[0]) > 6000),
                "editorial": chapter_context(db, chapter),
                "instruction": "Leggere con book_get ogni capitolo e riferimento necessario; questo pacchetto non sostituisce il manoscritto"}


def versions(book_id: str, chapter: int, version: int = 0, offset: int = 0, limit: int = 12_000) -> dict:
    _number(chapter, 1, MAX_CHAPTERS)
    _number(version, 0, 1_000_000)
    _number(offset, 0, MAX_TEXT)
    _number(limit, 1, 24_000)
    with _db(book_id) as db:
        if not version:
            rows = db.execute("SELECT id,sha256,reason FROM versions WHERE number=? ORDER BY id DESC LIMIT 51", (chapter,)).fetchall()
            return {"versions": [dict(row) for row in rows[:50]], "truncated": len(rows) > 50}
        row = db.execute("SELECT * FROM versions WHERE number=? AND id=?", (chapter, version)).fetchone()
        if row is None:
            raise ValueError("Versione non trovata")
        data = dict(row)
        text = data.pop("text")
        end = min(offset + limit, len(text))
        return {**data, "text": text[offset:end], "total_characters": len(text),
                "has_more": end < len(text), "next_offset": end if end < len(text) else None}


def _html_export(title: str, chapters: list[dict]) -> str:
    from .formatting import FORMAT_CSS, prose_html as prose
    links = "".join(f'<a href="#cap-{row["number"]}"><span>{row["number"]:02d}</span> {html.escape(row["title"])}</a>' for row in chapters)
    articles = "".join(f'<article id="cap-{row["number"]}"><header>{"<p class=part>" + html.escape(row["part_title"]) + "</p>" if row.get("part_title") else ""}<small>CAPITOLO {row["number"]}</small><h1>{html.escape(row["title"])}</h1></header>{prose(row["text"])}</article>' for row in chapters)
    return f"""<!doctype html>
<html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{html.escape(title)} — Lettura</title><style>
*{{box-sizing:border-box}}html{{scroll-behavior:smooth}}body{{margin:0;background:#e8e4dc;color:#302c27}}
aside{{position:fixed;inset:0 auto 0 0;width:250px;overflow:auto;background:#202733;color:#e8e6e1;padding:35px 22px;font:14px/1.6 system-ui,sans-serif}}
aside h2{{font:25px Georgia,serif;margin:0 0 8px}}aside p{{color:#aab4c2;font-size:12px;margin-bottom:28px}}nav a{{display:block;color:inherit;text-decoration:none;padding:11px 5px;border-bottom:1px solid #ffffff15}}nav a:hover{{color:#a5d9ef}}nav span{{color:#96b9d1;margin-right:8px;font-size:12px}}
main{{margin-left:250px;padding:45px 35px}}article{{max-width:760px;margin:0 auto 45px;padding:65px 75px;background:#f8f3e8;box-shadow:0 8px 35px #0000000c;font:19px/1.9 Georgia,'Times New Roman',serif;scroll-margin-top:25px;overflow-wrap:break-word}}
header{{text-align:center;margin-bottom:48px}}header small{{font:11px system-ui,sans-serif;letter-spacing:.2em;color:#82735e}}h1{{font-size:35px;font-weight:400;line-height:1.25;margin:18px 0}}p{{margin:0 0 1em;white-space:pre-line}}.scene{{text-align:center;color:#a18d70;padding:18px 0 32px}}
@media(max-width:850px){{aside{{position:static;width:auto}}aside nav{{display:flex;flex-wrap:wrap;gap:6px 16px}}nav a{{padding:7px}}main{{margin:0;padding:20px 10px}}article{{padding:40px 28px;font-size:18px}}}}
@page{{size:A4;margin:20mm 22mm}}
@media print{{html{{scroll-behavior:auto}}body{{background:white;color:black}}aside{{display:none}}main{{margin:0;padding:0}}article{{margin:0;padding:0;box-shadow:none;background:white;break-before:page;max-width:none;font-size:11pt;line-height:1.5}}article:first-child{{break-before:auto}}header{{break-inside:avoid;break-after:avoid}}p{{orphans:3;widows:3}}}}
{FORMAT_CSS}</style></head><body><aside><h2>{html.escape(title)}</h2><p>Manoscritto di lavoro · lettura per capitoli</p><nav aria-label="Indice">{links}</nav></aside><main>{articles}</main></body></html>"""


def export(book_id: str, format: str = "md") -> dict:
    if format not in ("md", "html", "pdf"):
        raise ValueError("Formato non valido: scegliere md, html o pdf")
    with _db(book_id) as db:
        meta = _meta(db)
        index = _index(db, meta["revision"])
        if not index:
            raise ValueError("Il libro non contiene capitoli")
        from .editorial import _full_status
        chapter_passes = bool(meta["brief"] and len(index) == len(meta["outline"]) and all(c["reviewed"] and c["summary_preview"] for c in index))
        ready = chapter_passes and _full_status(db)["complete"]
        chunks = [f"# {meta['title']}\n"]
        chapters = [dict(row) for row in db.execute("SELECT number,title,text FROM chapters ORDER BY number")]
        for row in chapters:
            part = meta.get("parts", {}).get(str(row["number"]))
            if row["number"] <= len(meta["outline"]):
                part = meta["outline"][row["number"] - 1].get("part_title") or part
            if part:
                row["part_title"] = _title(part, "Titolo parte")
                chunks.append(f"## {part}\n")
            chunks.append(f"### Capitolo {row['number']} — {row['title']}\n\n{row['text']}\n")
        text = "\n".join(chunks)
        if len(text) > MAX_MANUSCRIPT:
            raise ValueError("Esportazione oltre il limite del manoscritto")
        if format == "html":
            text = _html_export(meta["title"], chapters)
    folder = _folder(book_id)
    out = folder / "exports"
    if out.resolve().parent != folder:
        raise ValueError("Cartella di esportazione fuori dal libro")
    out.mkdir(exist_ok=True)
    target = out / f"{'reviewed' if ready else 'draft'}_{uuid.uuid4().hex}.{format}"
    if format == "pdf":
        from .pdf_export import render_pdf
        content = render_pdf(meta["title"], chapters)
    else:
        content = text.encode("utf-8")
    with target.open("xb") as stream:
        stream.write(content)
    return {"path": str(target), "url": paths.public_url(target), "sha256": hashlib.sha256(content).hexdigest(),
            "editorial_passes_complete": ready, "chapters": len(index),
            "chapter_passes_complete": chapter_passes,
            "format": format, "notice": "Le revisioni registrate non sostituiscono la lettura finale"}
