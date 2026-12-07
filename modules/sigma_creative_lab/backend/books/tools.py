"""Un solo catalogo di strumenti per MCP e harness; nessuna inferenza implicita."""
from pathlib import Path
import sqlite3

from core.logger import get_logger
from . import store
from . import editorial
from . import jobs
from .roles import BOOK_ROLES

log = get_logger("creative_books")


def _s(name, description, properties, required=()):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(required), "additionalProperties": False}}}


STRING = {"type": "string"}
BOOK = {"book_id": {"type": "string", "pattern": "^[a-f0-9]{32}$"}}
CHAPTER = {**BOOK, "chapter": {"type": "integer", "minimum": 1, "maximum": 512}}
WINDOW = {"offset": {"type": "integer", "minimum": 0},
          "limit": {"type": "integer", "minimum": 1, "maximum": 24000}}

SCHEMAS = (
    _s("book_create", "Crea un libro o importa un manoscritto Markdown con capitoli numerati. Non modifica la sorgente.",
       {"title": STRING, "manuscript": STRING}, ("title",)),
    _s("book_list", "Elenca i libri nell'area Creative/libri, senza avviare modelli.", {}),
    _s("book_get", "Legge bibbia e indice, oppure un capitolo paginato. Continua fino a has_more=false. Restituisce gli hash per le correzioni.",
       {**BOOK, "chapter": {"type": "integer", "minimum": 0}, **WINDOW}, ("book_id",)),
    _s("book_set_brief", "Salva canone, stile, confine del libro e scaletta completa. Invalida le revisioni precedenti del canone.",
       {**BOOK, "brief": {"type": "object", "required": ["canon", "style", "scope", "characters", "narrative"]},
        "outline": {"type": "array", "minItems": 1, "maxItems": 512,
                    "items": {"type": "object", "properties": {
                        "number": {"type": "integer"}, "title": STRING, "objective": STRING},
                        "required": ["number", "title", "objective"]}},
        "expected_revision": {"type": "integer", "minimum": 0}},
       ("book_id", "brief", "outline", "expected_revision")),
    _s("book_context", "Contesto mirato per il capitolo: bibbia, scaletta, riepiloghi e coda precedente. Segnala esplicitamente omissioni e riepiloghi mancanti.",
       CHAPTER, ("book_id", "chapter")),
    _s("book_save_chapter", "Salva un solo corpo di capitolo con riepilogo e motivo. Conserva ogni versione e rifiuta hash obsoleti; invalida le revisioni a valle.",
       {**CHAPTER, "title": STRING, "text": STRING, "summary": STRING,
        "expected_sha256": STRING, "expected_revision": {"type": "integer", "minimum": 0}, "reason": STRING},
       ("book_id", "chapter", "title", "text", "summary", "expected_sha256", "expected_revision", "reason")),
    _s("book_review", "Registra una lettura editoriale del testo corrente, separata per continuità, chiarezza e stile. Non è un controllo automatico di qualità.",
       {**CHAPTER, "expected_sha256": STRING, "expected_revision": {"type": "integer", "minimum": 0},
        "pass_name": {"type": "string", "enum": list(store.PASSES)},
        "verdict": {"type": "string", "enum": ["pass", "revise"]}, "reason": STRING,
        "findings": {"type": "array", "maxItems": 50, "items": {"type": "object", "properties": {
            "quote": STRING, "issue": STRING, "suggestion": STRING},
            "required": ["quote", "issue", "suggestion"]}}},
       ("book_id", "chapter", "expected_sha256", "expected_revision", "pass_name", "verdict", "reason", "findings")),
    _s("book_next", "Indica il prossimo compito riprendibile: pianificare, riepilogare, revisionare, correggere o scrivere. Non avvia alcun modello o ciclo in background.",
       BOOK, ("book_id",)),
    _s("book_versions", "Elenca le versioni immutabili o legge una versione paginata. Per ripristinarla salvarla come nuova revisione con l'hash corrente.",
       {**CHAPTER, "version": {"type": "integer", "minimum": 0}, **WINDOW}, ("book_id", "chapter")),
    _s("book_export", "Esporta PDF impaginato, Markdown o una preview HTML autonoma con indice, senza sovrascrivere file. Distingue la bozza dai passaggi editoriali completati.",
       {**BOOK, "format": {"type": "string", "enum": ["md", "html", "pdf"]}}, ("book_id",)),
)

CARD = {**BOOK, "kind": {"type": "string", "enum": list(editorial.KINDS)}, "record_id": STRING}
SCHEMAS += (
    _s("book_run", "Avvia esplicitamente un ciclo durevole di scrittura/revisione attraverso l'harness esistente. Limiti di passaggi e tempo, arresto cooperativo, stato salvato. Può usare il modello configurato: non è una simulazione.",
       {**BOOK, "max_steps": {"type": "integer", "minimum": 1, "maximum": 256},
        "max_seconds": {"type": "integer", "minimum": 30, "maximum": 7200}, "model": STRING}, ("book_id",)),
    _s("book_jobs", "Legge i cicli del libro senza avviare l'esecutore. I cicli interrotti non vengono ripetuti automaticamente.",
       {**BOOK, "job_id": STRING}, ("book_id",)),
    _s("book_stop", "Richiede l'arresto cooperativo del ciclo del libro, conservando i passaggi salvati.",
       {**BOOK, "job_id": STRING}, ("book_id", "job_id")),
    _s("book_dossier", "Consulta personaggi, cronologia, scene, promesse e relazioni. as_of_chapter filtra gli stati futuri; knowledge si accumula e forgotten ritira conoscenze superate. -1 mostra il dossier autoriale. ordering=chronological ordina prima gli eventi con giorno noto. Rispetta has_more.",
       {**BOOK, "kind": {"type": "string", "enum": ["all", *editorial.KINDS]}, "record_id": STRING,
        "chapter": {"type": "integer", "minimum": 0}, "as_of_chapter": {"type": "integer", "minimum": -1},
        "scene_order": {"type": "integer", "minimum": 0}, "offset": {"type": "integer", "minimum": 0},
        "ordering": {"type": "string", "enum": ["narrative", "chronological"]},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, ("book_id",)),
    _s("book_save_card", "Salva una scheda con storico e controllo di concorrenza. Tipi: characters (name/desire/voice/states), timeline (title/chapter/time_label/location/causes), scenes (title/chapter/pov/location/goal/obstacle/turn/consequence/emotional_function), promises (title/chapter/setup/state/payoff_chapter), relationships (source/target/chapter/description/states). Le citazioni evidence sono verificate sul testo.",
       {**CARD, "data": {"type": "object"}, "expected_revision": {"type": "integer", "minimum": 0},
        "expected_sha256": STRING, "reason": STRING, "status": {"type": "string", "enum": ["confirmed", "proposed", "archived"]}},
       ("book_id", "kind", "data", "expected_revision", "expected_sha256", "reason")),
    _s("book_card_versions", "Elenca o legge le versioni di una scheda. Nessuna cancellazione dello storico.",
       {**CARD, "version": {"type": "integer", "minimum": 0}}, ("book_id", "kind", "record_id")),
    _s("book_search", "Cerca testo letterale nel manoscritto e nel dossier; restituisce citazioni, posizione e hash, con paginazione.",
       {**BOOK, "query": STRING, "scope": {"type": "string", "enum": ["all", "manuscript", "dossier"]},
        "chapter": {"type": "integer", "minimum": 0}, "offset": {"type": "integer", "minimum": 0},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, ("book_id", "query")),
    _s("book_diff", "Confronta due revisioni di un capitolo, oppure una revisione con il testo corrente. Restituisce righe prima/dopo e cambiamenti di titolo e riepilogo.",
       {**CHAPTER, "from_version": {"type": "integer", "minimum": 1}, "to_version": {"type": "integer", "minimum": 0},
        "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}},
       ("book_id", "chapter", "from_version")),
    _s("book_restore", "Ripristina una versione del capitolo come nuova revisione, preservando tutto lo storico. Se manca il riepilogo storico il prossimo compito sarà ricostruirlo.",
       {**CHAPTER, "version": {"type": "integer", "minimum": 1}, "expected_sha256": STRING,
        "expected_revision": {"type": "integer", "minimum": 0}},
       ("book_id", "chapter", "version", "expected_sha256", "expected_revision")),
    _s("book_audit", "Controlli strutturali: riferimenti ai personaggi, citazioni cambiate, ordine delle scene, dipendenze cronologiche e promesse scadute. Non giudica la qualità letteraria.",
       BOOK, ("book_id",)),
    _s("book_whole_status", "Impronta del libro corrente e stato delle cinque letture complessive. Con pass_name legge il rapporto di quel passaggio.",
       {**BOOK, "pass_name": {"type": "string", "enum": ["", *editorial.FULL_PASSES]}}, ("book_id",)),
    _s("book_review_whole", "Registra la lettura del libro completo: struttura, archi, ritmo, risoluzioni e finale. Richiede tutti i capitoli revisionati e citazioni per le correzioni.",
       {**BOOK, "expected_snapshot": STRING, "pass_name": {"type": "string", "enum": list(editorial.FULL_PASSES)},
        "verdict": {"type": "string", "enum": ["pass", "revise"]}, "reason": STRING,
        "findings": {"type": "array", "items": {"type": "object", "properties": {
            "chapter": {"type": "integer"}, "quote": STRING, "issue": STRING, "suggestion": STRING},
            "required": ["chapter", "quote", "issue", "suggestion"]}},
        "read_chapters": {"type": "array", "items": {"type": "integer"}}},
       ("book_id", "expected_snapshot", "pass_name", "verdict", "reason", "findings", "read_chapters")),
)

EXECUTORS = {
    "book_create": store.create, "book_list": store.list_books, "book_get": store.get,
    "book_set_brief": store.set_brief, "book_context": store.context,
    "book_save_chapter": store.save_chapter, "book_review": store.review,
    "book_next": store.next_work, "book_versions": store.versions, "book_export": store.export,
    "book_dossier": editorial.dossier, "book_save_card": editorial.save_card,
    "book_card_versions": editorial.card_versions, "book_search": editorial.search,
    "book_diff": editorial.diff, "book_audit": editorial.audit,
    "book_restore": editorial.restore,
    "book_whole_status": editorial.whole_status, "book_review_whole": editorial.review_whole,
    "book_run": jobs.submit, "book_jobs": jobs.status, "book_stop": jobs.cancel,
}
READ_TOOLS = frozenset({"book_list", "book_get", "book_context", "book_next", "book_versions",
                        "book_dossier", "book_card_versions", "book_search", "book_diff", "book_audit", "book_whole_status", "book_jobs"})
WRITE_TOOLS = frozenset(EXECUTORS) - READ_TOOLS


def execute(name: str, arguments: dict | None = None) -> dict:
    if name not in EXECUTORS:
        return {"success": False, "tool": name, "error": "Strumento sconosciuto"}
    try:
        return {"success": True, "tool": name, **EXECUTORS[name](**(arguments or {}))}
    except (ValueError, TypeError, OSError, sqlite3.Error, RuntimeError) as exc:
        log.warning("%s: %s", name, exc)
        return {"success": False, "tool": name, "error": str(exc)}


def register() -> list[str]:
    from core.harness.tool_providers import ToolProvider, register as register_provider
    return register_provider(ToolProvider(
        id="sigma_creative_books", label="Libri e revisione editoriale",
        schemas=SCHEMAS, execute=execute, read_only=READ_TOOLS, write=WRITE_TOOLS,
        aliases={name: name for name in EXECUTORS}, roles=BOOK_ROLES,
    ))


def workflow() -> str:
    return (Path(__file__).parent / "workflow.md").read_text(encoding="utf-8")
