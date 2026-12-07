"""Dossier narrativo versionato, consultazione e revisione del libro completo."""
from __future__ import annotations

import difflib
import json
import re
import time
import uuid

from . import store as B

KINDS = ("characters", "timeline", "scenes", "promises", "relationships")
FULL_PASSES = ("structure", "arcs", "rhythm", "payoffs", "ending")
MAX_RECORDS = 2000


def _tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS editorial_cards(
        kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, status TEXT NOT NULL,
        sha256 TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(kind,id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS editorial_versions(
        version INTEGER PRIMARY KEY, kind TEXT NOT NULL, id TEXT NOT NULL,
        data TEXT NOT NULL, status TEXT NOT NULL, sha256 TEXT NOT NULL, reason TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS whole_reviews(
        pass_name TEXT PRIMARY KEY, snapshot TEXT NOT NULL, verdict TEXT NOT NULL,
        reason TEXT NOT NULL, findings TEXT NOT NULL)""")


def _exists(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _kind(kind):
    if kind not in KINDS:
        raise ValueError("Tipo di scheda non valido")


def _id(record_id):
    if not isinstance(record_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,95}", record_id):
        raise ValueError("Identificativo scheda non valido")


def _decode(row):
    return {**dict(row), "data": json.loads(row["data"])}


def _records(db):
    if not _exists(db, "editorial_cards"):
        return []
    return [_decode(row) for row in db.execute("SELECT * FROM editorial_cards ORDER BY kind,id LIMIT ?", (MAX_RECORDS,))]


def _validate(kind, data, db):
    if not isinstance(data, dict):
        raise ValueError("Dati della scheda richiesti")
    B._json(data, 16000)
    required = {
        "characters": ("name", "desire", "voice"),
        "timeline": ("title", "time_label", "location"),
        "scenes": ("title", "pov", "location", "goal", "obstacle", "turn", "consequence", "emotional_function"),
        "promises": ("title", "setup"),
        "relationships": ("source", "target", "description"),
    }
    for field in required[kind]:
        B._text(data.get(field), field, 4000)
    if kind != "characters":
        B._number(data.get("chapter"), 1, B.MAX_CHAPTERS)
        outline = B._meta(db)["outline"]
        if outline and data["chapter"] > len(outline):
            raise ValueError("Capitolo della scheda fuori dalla scaletta")
    elif "introduced_chapter" in data:
        B._number(data["introduced_chapter"], 1, B.MAX_CHAPTERS)
    if "order" in data:
        B._number(data["order"], 1, 1000)
    for field in ("start_day", "duration_days"):
        if data.get(field) is not None:
            B._number(data[field], 0, 1_000_000)
    for field in ("characters", "causes", "knowledge"):
        if field in data and (not isinstance(data[field], list) or len(data[field]) > 100 or
                              any(not isinstance(item, str) or len(item) > 2000 for item in data[field])):
            raise ValueError(f"{field}: elenco di testi non valido")
    states = data.get("states", [])
    if not isinstance(states, list) or len(states) > 100:
        raise ValueError("Massimo cento stati evolutivi per scheda")
    positions = set()
    for state in states:
        if not isinstance(state, dict):
            raise ValueError("Stato evolutivo non valido")
        B._number(state.get("chapter"), 0, B.MAX_CHAPTERS)
        B._number(state.get("scene_order", 0), 0, 1000)
        position = (state["chapter"], state.get("scene_order", 0))
        if position in positions:
            raise ValueError("Due stati evolutivi nella stessa posizione")
        positions.add(position)
        if "knowledge" in state and (not isinstance(state["knowledge"], list) or
                                     any(not isinstance(item, str) for item in state["knowledge"])):
            raise ValueError("Le conoscenze dello stato devono essere un elenco di testi")
        if "forgotten" in state and (not isinstance(state["forgotten"], list) or
                                     any(not isinstance(item, str) for item in state["forgotten"])):
            raise ValueError("Le conoscenze superate devono essere un elenco di testi")
    evidence = data.get("evidence", [])
    if not isinstance(evidence, list) or len(evidence) > 20:
        raise ValueError("Massimo venti citazioni per scheda")
    for source in evidence:
        if not isinstance(source, dict):
            raise ValueError("Fonte non valida")
        B._number(source.get("chapter"), 1, B.MAX_CHAPTERS)
        quote = B._text(source.get("quote"), "Citazione", 2000)
        chapter = B._chapter(db, source["chapter"])
        if quote not in chapter["text"]:
            raise ValueError("Citazione della scheda assente dal capitolo")
        source["sha256"] = chapter["sha256"]
    if kind == "promises":
        if data.get("state", "open") not in ("open", "developing", "resolved", "abandoned"):
            raise ValueError("Stato della promessa non valido")
        payoff = data.get("payoff_chapter")
        if payoff is not None:
            B._number(payoff, data["chapter"], B.MAX_CHAPTERS)
        if data.get("state") == "resolved":
            if payoff is None or not any(source["chapter"] == payoff for source in evidence):
                raise ValueError("Una promessa risolta richiede una citazione dal capitolo di risoluzione")
        if data.get("state") == "abandoned":
            B._text(data.get("resolution"), "Motivo dell'abbandono", 2000)


def save_card(book_id: str, kind: str, data: dict, expected_revision: int,
              expected_sha256: str, reason: str, record_id: str = "", status: str = "proposed") -> dict:
    _kind(kind)
    record_id = record_id or uuid.uuid4().hex
    _id(record_id)
    B._number(expected_revision, 0, 1_000_000)
    B._text(reason, "Motivo della modifica", 1500)
    if status not in ("confirmed", "proposed", "archived"):
        raise ValueError("Stato della scheda non valido")
    # La validazione arricchisce le citazioni con gli hash, senza mutare l'input.
    data = json.loads(B._json(data, 16000))
    with B._db(book_id, True) as db:
        _tables(db)
        meta = B._meta(db)
        if meta["revision"] != expected_revision:
            raise ValueError("Contesto modificato: rileggere il dossier")
        old = db.execute("SELECT * FROM editorial_cards WHERE kind=? AND id=?", (kind, record_id)).fetchone()
        if (old["sha256"] if old else "") != expected_sha256:
            raise ValueError("Scheda modificata: rileggere prima di scrivere")
        if not old and db.execute("SELECT COUNT(*) FROM editorial_cards").fetchone()[0] >= MAX_RECORDS:
            raise ValueError("Limite di schede raggiunto")
        _validate(kind, data, db)
        encoded = B._json(data, 16000)
        sha = B.digest(B._json([status, data]))
        db.execute("INSERT OR REPLACE INTO editorial_cards VALUES (?,?,?,?,?,?)",
                   (kind, record_id, encoded, status, sha, time.time()))
        version = db.execute("INSERT INTO editorial_versions(kind,id,data,status,sha256,reason) VALUES (?,?,?,?,?,?)",
                             (kind, record_id, encoded, status, sha, reason)).lastrowid
        affected = data.get("chapter", data.get("introduced_chapter", 1))
        if old:
            previous = json.loads(old["data"])
            affected = min(affected, previous.get("chapter", previous.get("introduced_chapter", 1)))
            if kind in ("characters", "relationships") and old["status"] == status and \
                    {k: v for k, v in previous.items() if k != "states"} == {k: v for k, v in data.items() if k != "states"}:
                changed = [state["chapter"] for state in previous.get("states", []) if state not in data.get("states", [])]
                changed += [state["chapter"] for state in data.get("states", []) if state not in previous.get("states", [])]
                affected = min(changed) if changed else B.MAX_CHAPTERS + 1
        affected = max(1, affected)
        # Le scene future non devono riaprire capitoli il cui contesto non cambia.
        db.execute("UPDATE reviews SET revision=? WHERE revision=? AND number<?",
                   (expected_revision + 1, expected_revision, affected))
        db.execute("DELETE FROM reviews WHERE number>=?", (affected,))
        B._put_meta(db, "revision", expected_revision + 1)
    return {"record_id": record_id, "kind": kind, "sha256": sha, "version": version,
            "revision": expected_revision + 1, "reviews_invalidated": True, "reviews_invalidated_from": affected}


def _at_position(record, chapter, scene_order):
    result = {**record, "data": dict(record["data"])}
    states = record["data"].get("states", [])
    position = lambda state: (state["chapter"], state.get("scene_order", 0) or 1001)
    cutoff = (chapter, 1001 if scene_order == 1000 else scene_order)
    visible = sorted((state for state in states if position(state) <= cutoff), key=position)
    result["data"]["states"] = visible
    current, knowledge = {}, []
    for state in visible:
        current.update(state)
        knowledge = [item for item in knowledge if item not in state.get("forgotten", [])]
        knowledge.extend(item for item in state.get("knowledge", []) if item not in knowledge)
    if visible:
        current["knowledge"] = knowledge
    result["current_state"] = current if visible else None
    result["omitted_future_states"] = len(states) - len(visible)
    return result


def dossier(book_id: str, kind: str = "all", record_id: str = "", chapter: int = 0,
            as_of_chapter: int = -1, scene_order: int = 1000, offset: int = 0, limit: int = 30,
            ordering: str = "narrative") -> dict:
    if kind != "all":
        _kind(kind)
    if record_id:
        _id(record_id)
    B._number(chapter, 0, B.MAX_CHAPTERS)
    B._number(as_of_chapter, -1, B.MAX_CHAPTERS)
    B._number(scene_order, 0, 1000)
    B._number(offset, 0, MAX_RECORDS)
    B._number(limit, 1, 50)
    if ordering not in ("narrative", "chronological"):
        raise ValueError("Ordinamento non valido")
    with B._db(book_id) as db:
        records = [row for row in _records(db) if (kind == "all" or row["kind"] == kind) and
                   (not record_id or row["id"] == record_id) and
                   (not chapter or row["data"].get("chapter") == chapter)]
        if kind in ("timeline", "scenes", "promises"):
            if kind == "timeline" and ordering == "chronological":
                records.sort(key=lambda row: (row["data"].get("start_day") is None,
                    row["data"].get("start_day", row["data"]["chapter"]) if row["data"].get("start_day") is not None else row["data"]["chapter"],
                    row["data"].get("order", 1), row["id"]))
            else:
                records.sort(key=lambda row: (row["data"]["chapter"], row["data"].get("order", 1), row["id"]))
        selected, size = [], 0
        for row in records[offset:offset + limit]:
            projected = _at_position(row, as_of_chapter, scene_order) if as_of_chapter >= 0 else row
            encoded = B._json(projected)
            if selected and size + len(encoded) > 24000:
                break
            selected.append(projected)
            size += len(encoded)
        end = offset + len(selected)
        return {"records": selected, "revision": B._meta(db)["revision"], "total": len(records),
                "has_more": end < len(records), "next_offset": end if end < len(records) else None}


def card_versions(book_id: str, kind: str, record_id: str, version: int = 0) -> dict:
    _kind(kind)
    _id(record_id)
    B._number(version, 0, 1_000_000)
    with B._db(book_id) as db:
        if not _exists(db, "editorial_versions"):
            return {"versions": [], "truncated": False}
        if version:
            row = db.execute("SELECT * FROM editorial_versions WHERE kind=? AND id=? AND version=?",
                             (kind, record_id, version)).fetchone()
            if row is None:
                raise ValueError("Versione della scheda non trovata")
            return {"record": _decode(row)}
        rows = db.execute("SELECT version,sha256,reason,status FROM editorial_versions WHERE kind=? AND id=? ORDER BY version DESC LIMIT 51",
                          (kind, record_id)).fetchall()
        return {"versions": [dict(row) for row in rows[:50]], "truncated": len(rows) > 50}


def chapter_context(db, chapter):
    records = [row for row in _records(db) if row["status"] != "archived"]
    selected, size, omitted = [], 0, 0
    for row in records:
        data, kind = row["data"], row["kind"]
        include = kind in ("characters", "relationships") or (kind == "scenes" and data["chapter"] == chapter) or \
                  (kind in ("timeline", "promises") and data["chapter"] <= chapter)
        if not include:
            continue
        value = _at_position(row, max(0, chapter - 1), 1000) if kind in ("characters", "relationships") else row
        if size + len(B._json(value)) > 24000:
            omitted += 1
            continue
        size += len(B._json(value))
        selected.append(value)
    return {"records": selected, "omitted_records": omitted,
            "knowledge_as_of_end_of_chapter": max(0, chapter - 1),
            "notice": "Gli stati dei personaggi precedono il capitolo. Schede di scene, promesse e archi sono materiali dell'autore: non sono conoscenze del personaggio."}


def search(book_id: str, query: str, scope: str = "all", chapter: int = 0, offset: int = 0, limit: int = 30) -> dict:
    B._text(query, "Ricerca", 200)
    B._number(chapter, 0, B.MAX_CHAPTERS)
    B._number(offset, 0, 2000)
    B._number(limit, 1, 50)
    if scope not in ("all", "manuscript", "dossier"):
        raise ValueError("Ambito di ricerca non valido")
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    results = []
    deadline, incomplete = time.monotonic() + 3, False
    with B._db(book_id) as db:
        sources = []
        if scope in ("all", "manuscript"):
            sources.extend((str(row["number"]), "chapter", row["number"], row["text"], row["sha256"])
                           for row in db.execute("SELECT number,text,sha256 FROM chapters WHERE (?=0 OR number=?) ORDER BY number", (chapter, chapter)))
        if scope in ("all", "dossier"):
            sources.extend((row["id"], row["kind"], row["data"].get("chapter"), B._json(row["data"]), row["sha256"])
                           for row in _records(db) if not chapter or row["data"].get("chapter") == chapter)
        for source_id, kind, number, text, sha in sources:
            if time.monotonic() >= deadline:
                incomplete = True
                break
            for match in pattern.finditer(text):
                results.append({"source_id": source_id, "kind": kind, "chapter": number,
                                "offset": match.start(), "quote": match.group(),
                                "excerpt": text[max(0, match.start() - 120):match.end() + 180], "sha256": sha})
                if len(results) >= offset + limit + 1:
                    break
            if len(results) >= offset + limit + 1:
                break
    return {"results": results[offset:offset + limit], "has_more": len(results) > offset + limit,
            "next_offset": offset + limit if len(results) > offset + limit else None,
            "partial": incomplete}


def diff(book_id: str, chapter: int, from_version: int, to_version: int = 0, offset: int = 0, limit: int = 50) -> dict:
    B._number(chapter, 1, B.MAX_CHAPTERS)
    B._number(from_version, 1, 1_000_000)
    B._number(to_version, 0, 1_000_000)
    B._number(offset, 0, 10000)
    B._number(limit, 1, 100)
    with B._db(book_id) as db:
        old = db.execute("SELECT * FROM versions WHERE number=? AND id=?", (chapter, from_version)).fetchone()
        new = db.execute("SELECT * FROM versions WHERE number=? AND id=?", (chapter, to_version)).fetchone() if to_version else db.execute("SELECT * FROM chapters WHERE number=?", (chapter,)).fetchone()
        if old is None or new is None:
            raise ValueError("Versione non trovata nel capitolo richiesto")
        left, right = old["text"].splitlines(), new["text"].splitlines()
        if max(len(left), len(right)) > 4000:
            raise ValueError("Troppe righe per il confronto: leggere le versioni con finestre mirate")
        changes = []
        for group in difflib.SequenceMatcher(None, left, right, autojunk=True).get_grouped_opcodes(2):
            for tag, a, b, c, d in group:
                for i in range(max(b - a, d - c)):
                    changes.append({"kind": tag, "before_line": a + i + 1 if a + i < b else None,
                                    "after_line": c + i + 1 if c + i < d else None,
                                    "before": left[a + i][:2000] if a + i < b else "",
                                    "after": right[c + i][:2000] if c + i < d else "",
                                    "line_truncated": (a + i < b and len(left[a + i]) > 2000) or (c + i < d and len(right[c + i]) > 2000)})
        selected, size = [], 0
        for change in changes[offset:offset + limit]:
            length = len(B._json(change))
            if selected and size + length > 24000:
                break
            selected.append(change)
            size += length
        end = offset + len(selected)
        return {"changes": selected, "total_changes": len(changes), "has_more": end < len(changes),
                "next_offset": end if end < len(changes) else None, "before_sha256": old["sha256"],
                "after_sha256": new["sha256"], "metadata_changes": {key: {"before": old[key], "after": new[key]}
                    for key in ("title", "summary") if old[key] != new[key]}}


def restore(book_id: str, chapter: int, version: int, expected_sha256: str, expected_revision: int) -> dict:
    B._number(chapter, 1, B.MAX_CHAPTERS)
    B._number(version, 1, 1_000_000)
    B._number(expected_revision, 0, 1_000_000)
    with B._db(book_id, True) as db:
        current = B._chapter(db, chapter)
        old = db.execute("SELECT * FROM versions WHERE number=? AND id=?", (chapter, version)).fetchone()
        if old is None:
            raise ValueError("Versione non trovata nel capitolo")
        meta = B._meta(db)
        if current["sha256"] != expected_sha256 or meta["revision"] != expected_revision:
            raise ValueError("Testo o contesto modificato: rileggere il confronto")
        if meta["outline"] and old["title"] != meta["outline"][chapter - 1]["title"]:
            raise ValueError("Il titolo storico non coincide con la scaletta: ripristinare il testo con book_save_chapter")
        size = db.execute("SELECT COALESCE(SUM(length(text)),0) FROM chapters WHERE number<>?", (chapter,)).fetchone()[0]
        if size + len(old["text"]) > B.MAX_MANUSCRIPT:
            raise ValueError("Il ripristino supera il limite del manoscritto")
        db.execute("UPDATE chapters SET title=?,text=?,summary=?,sha256=? WHERE number=?",
                   (old["title"], old["text"], old["summary"], old["sha256"], chapter))
        restored = db.execute("INSERT INTO versions(number,title,text,summary,sha256,reason) VALUES (?,?,?,?,?,?)",
                              (chapter, old["title"], old["text"], old["summary"], old["sha256"], f"Ripristino della versione {version}")).lastrowid
        db.execute("DELETE FROM reviews WHERE number>=?", (chapter,))
    return {"chapter": chapter, "version": restored, "sha256": old["sha256"], "reviews_invalidated_from": chapter}


def _snapshot(db):
    meta = B._meta(db)
    chapters = [dict(row) for row in db.execute("SELECT number,sha256 FROM chapters ORDER BY number")]
    return B.digest(B._json([meta["title"], meta["revision"], chapters])), chapters


def _full_status(db):
    snapshot, chapters = _snapshot(db)
    reviews = {}
    if _exists(db, "whole_reviews"):
        reviews = {row["pass_name"]: {**dict(row), "findings": json.loads(row["findings"])}
                   for row in db.execute("SELECT * FROM whole_reviews WHERE snapshot=?", (snapshot,))}
    return {"snapshot": snapshot, "chapters": chapters, "reviews": reviews,
            "complete": all(reviews.get(key, {}).get("verdict") == "pass" for key in FULL_PASSES)}


def whole_status(book_id: str, pass_name: str = "") -> dict:
    if pass_name and pass_name not in FULL_PASSES:
        raise ValueError("Passaggio editoriale non valido")
    with B._db(book_id) as db:
        result = _full_status(db)
        if pass_name:
            return {"snapshot": result["snapshot"], "review": result["reviews"].get(pass_name)}
        result["reviews"] = {key: {"verdict": review["verdict"], "reason": review["reason"][:500],
                                    "findings_count": len(review["findings"])}
                             for key, review in result["reviews"].items()}
        return result


def audit(book_id: str) -> dict:
    with B._db(book_id) as db:
        records = [row for row in _records(db) if row["status"] != "archived"]
        characters = {row["id"] for row in records if row["kind"] == "characters"}
        events = {row["id"]: row for row in records if row["kind"] == "timeline"}
        chapters = {row["number"]: dict(row) for row in db.execute("SELECT number,text,sha256 FROM chapters")}
        issues, positions = [], set()
        deadline, incomplete = time.monotonic() + 5, False
        def problem(row, message, severity="error"):
            issues.append({"kind": row["kind"], "record_id": row["id"], "severity": severity, "message": message})
        for row in records:
            if time.monotonic() >= deadline:
                incomplete = True
                break
            data, kind = row["data"], row["kind"]
            refs = list(data.get("characters", []))
            if kind == "scenes":
                refs.append(data["pov"])
                position = (data["chapter"], data.get("order", 1))
                if position in positions:
                    problem(row, "Due scene hanno lo stesso ordine nel capitolo")
                positions.add(position)
            if kind == "relationships":
                refs.extend((data["source"], data["target"]))
            for ref in refs:
                if ref not in characters:
                    problem(row, f"Personaggio non presente nel dossier: {ref}")
            for source in data.get("evidence", []):
                chapter = chapters.get(source["chapter"])
                if not chapter or source["quote"] not in chapter["text"]:
                    problem(row, "Una citazione non è più presente nel testo")
                elif source.get("sha256") != chapter["sha256"]:
                    problem(row, "Il capitolo della citazione è cambiato: ricontrollare il riferimento", "warning")
            if kind == "timeline":
                for cause_id in data.get("causes", []):
                    cause = events.get(cause_id)
                    if not cause:
                        problem(row, f"Evento causale non trovato: {cause_id}")
                    elif data.get("start_day") is not None and cause["data"].get("start_day") is not None and cause["data"]["start_day"] > data["start_day"]:
                        problem(row, "La causa è collocata dopo l'effetto nella cronologia dichiarata")
            if kind == "promises" and row["status"] == "confirmed" and isinstance(data.get("payoff_chapter"), int) and data["payoff_chapter"] <= max(chapters, default=0) and data.get("state", "open") not in ("resolved", "abandoned"):
                problem(row, "Promessa ancora aperta oltre il capitolo previsto per la risoluzione")
        # La visita iterativa evita ricorsioni profonde anche con dossier grandi.
        graph = {key: value["data"].get("causes", []) for key, value in events.items()}
        remaining = set(graph)
        while remaining:
            if time.monotonic() >= deadline:
                incomplete = True
                break
            removable = {key for key in remaining if not (set(graph[key]) & remaining)}
            if not removable:
                for key in sorted(remaining):
                    problem(events[key], "Dipendenza causale circolare o dipendente da un ciclo")
                break
            remaining -= removable
        return {"issues": issues[:200], "omitted_issues": max(0, len(issues) - 200),
                "errors": sum(row["severity"] == "error" for row in issues),
                "warnings": sum(row["severity"] == "warning" for row in issues),
                "records_checked": len(records), "partial": incomplete,
                "notice": "Controlli strutturali; non valutano la qualità della narrazione"}


def review_whole(book_id: str, expected_snapshot: str, pass_name: str, verdict: str,
                 reason: str, findings: list, read_chapters: list) -> dict:
    if pass_name not in FULL_PASSES or verdict not in ("pass", "revise"):
        raise ValueError("Revisione del libro non valida")
    B._text(reason, "Motivazione editoriale", 6000)
    B._json(findings, 16000)
    if not isinstance(findings, list) or len(findings) > 50 or (verdict == "pass" and findings) or (verdict == "revise" and not findings):
        raise ValueError("Le correzioni richiedono problemi documentati; pass non ammette problemi aperti")
    structural = audit(book_id)
    if verdict == "pass" and (structural["errors"] or structural["partial"]):
        raise ValueError("Risolvere i problemi strutturali del dossier prima di approvare il libro")
    with B._db(book_id, True) as db:
        _tables(db)
        status = _full_status(db)
        meta = B._meta(db)
        index = B._index(db, meta["revision"])
        if expected_snapshot != status["snapshot"]:
            raise ValueError("Il libro è cambiato: rileggere prima di registrare la revisione")
        if not index or len(index) != len(meta["outline"]) or not all(row["reviewed"] for row in index):
            raise ValueError("Completare prima i capitoli e i loro passaggi editoriali")
        if not isinstance(read_chapters, list) or any(type(n) is not int for n in read_chapters) or sorted(read_chapters) != [row["number"] for row in index]:
            raise ValueError("Dichiarare la lettura di tutti i capitoli della versione corrente")
        for finding in findings:
            if not isinstance(finding, dict):
                raise ValueError("Osservazione non valida")
            B._number(finding.get("chapter"), 1, B.MAX_CHAPTERS)
            quote = B._text(finding.get("quote"), "Citazione", 2000)
            B._text(finding.get("issue"), "Problema", 2000)
            B._text(finding.get("suggestion"), "Proposta", 2000)
            if quote not in B._chapter(db, finding["chapter"])["text"]:
                raise ValueError("Citazione assente dal capitolo indicato")
        db.execute("INSERT OR REPLACE INTO whole_reviews VALUES (?,?,?,?,?)",
                   (pass_name, expected_snapshot, verdict, reason, B._json(findings)))
    return {"pass_name": pass_name, "verdict": verdict, "snapshot": expected_snapshot}
