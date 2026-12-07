"""Le route manuali usano gli stessi esecutori dell'harness e di MCP."""
from urllib.parse import parse_qs, urlparse
import sqlite3

from .tools import execute


def _read(handler, tool):
    arguments = {key: values[0] for key, values in parse_qs(urlparse(handler.path).query).items()}
    try:
        for key in ("chapter", "offset", "limit", "version", "as_of_chapter", "scene_order", "from_version", "to_version"):
            if key in arguments:
                arguments[key] = int(arguments[key])
    except ValueError:
        handler.send_json_response({"success": False, "error": "Parametro numerico non valido"}, 400)
        return
    result = execute(tool, arguments)
    handler.send_json_response(result, 200 if result["success"] else 400)


def _write(handler, tool):
    arguments = handler.read_json_body()
    if not isinstance(arguments, dict):
        handler.send_json_response({"success": False, "error": "Oggetto JSON richiesto"}, 400)
        return
    result = execute(tool, arguments)
    handler.send_json_response(result, 200 if result["success"] else 400)


def handle_books_list(self):
    _read(self, "book_list")


def handle_book_get(self):
    _read(self, "book_get")


def handle_book_next(self):
    _read(self, "book_next")


def handle_book_context(self):
    _read(self, "book_context")


def handle_book_versions(self):
    _read(self, "book_versions")


def handle_book_create(self):
    _write(self, "book_create")


def handle_book_brief(self):
    _write(self, "book_set_brief")


def handle_book_save(self):
    _write(self, "book_save_chapter")


def handle_book_review(self):
    _write(self, "book_review")


def handle_book_export(self):
    _write(self, "book_export")


def handle_book_dossier(self):
    _read(self, "book_dossier")


def handle_book_card_versions(self):
    _read(self, "book_card_versions")


def handle_book_search(self):
    _read(self, "book_search")


def handle_book_diff(self):
    _read(self, "book_diff")


def handle_book_audit(self):
    _read(self, "book_audit")


def handle_book_whole_status(self):
    _read(self, "book_whole_status")


def handle_book_jobs(self):
    _read(self, "book_jobs")


def handle_book_card_save(self):
    _write(self, "book_save_card")


def handle_book_restore(self):
    _write(self, "book_restore")


def handle_book_review_whole(self):
    _write(self, "book_review_whole")


def handle_book_run(self):
    _write(self, "book_run")


def handle_book_stop(self):
    _write(self, "book_stop")


def handle_book_paragraph(self):
    from .paragraphs import propose
    body = self.read_json_body()
    if not isinstance(body, dict):
        self.send_json_response({"success": False, "error": "Oggetto JSON richiesto"}, 400)
        return
    try:
        self.send_json_response({"success": True, **propose(**body)})
    except (ValueError, TypeError) as exc:
        self.send_json_response({"success": False, "error": str(exc)}, 400)
    except (RuntimeError, OSError, sqlite3.Error) as exc:
        self.send_json_response({"success": False, "error": str(exc)}, 503)
    except Exception:
        from core.logger import get_logger
        get_logger("creative_book_paragraphs").exception("Generazione del paragrafo non riuscita")
        self.send_json_response({"success": False, "error": "Sigma non ha completato la proposta. La bozza non è stata modificata"}, 503)


GET_ROUTES = {
    "/api/creative/books": handle_books_list,
    "/api/creative/books/get": handle_book_get,
    "/api/creative/books/next": handle_book_next,
    "/api/creative/books/context": handle_book_context,
    "/api/creative/books/versions": handle_book_versions,
    "/api/creative/books/dossier": handle_book_dossier,
    "/api/creative/books/card-versions": handle_book_card_versions,
    "/api/creative/books/search": handle_book_search,
    "/api/creative/books/diff": handle_book_diff,
    "/api/creative/books/audit": handle_book_audit,
    "/api/creative/books/whole-status": handle_book_whole_status,
    "/api/creative/books/jobs": handle_book_jobs,
}
POST_ROUTES = {
    "/api/creative/books/paragraph": handle_book_paragraph,
    "/api/creative/books/create": handle_book_create,
    "/api/creative/books/brief": handle_book_brief,
    "/api/creative/books/chapter": handle_book_save,
    "/api/creative/books/review": handle_book_review,
    "/api/creative/books/export": handle_book_export,
    "/api/creative/books/card": handle_book_card_save,
    "/api/creative/books/restore": handle_book_restore,
    "/api/creative/books/review-whole": handle_book_review_whole,
    "/api/creative/books/run": handle_book_run,
    "/api/creative/books/stop": handle_book_stop,
}
