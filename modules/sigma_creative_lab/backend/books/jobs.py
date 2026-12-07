"""Il ciclo editoriale usa il worker durevole e i ruoli dell'harness esistenti."""
from __future__ import annotations

import json
import threading
import time

from core.job_store import JobStore
from core.job_worker import JobCancelled, PersistentJobWorker, public_job
from . import store as B
from . import editorial

_lock = threading.RLock()
_worker = None
_root = None


def _job_store(root):
    root = root.resolve()
    target = root / "book_jobs.sqlite3"
    if target.resolve().parent != root:
        raise ValueError("Registro lavori fuori dall'area libri")
    return JobStore(target, max_pending=8, max_running=1)


def _run_harness(book_id, task, cancel, model, session_id):
    from core.harness.roles import RoleEngine
    prompt = (f"Libro {book_id}. Esegui soltanto questo compito editoriale e salva il risultato con i tool del libro:\n"
              f"{json.dumps(task, ensure_ascii=False)}\n"
              "Rileggi book_get, book_context e le schede pertinenti. Non cambiare il canone per aggirare un problema. "
              "Il worker verifica il salvataggio e conclude questo incarico: non servono comandi di test del codice "
              "né complete_goal per attestare una scelta editoriale. Non avviare altri cicli.")
    engine = RoleEngine()
    before = _progress_key(book_id)
    events = engine.generate_with_role(task["role"], prompt, workspace_root=str(B._folder(book_id)),
                                       model_name=model or None, should_cancel=cancel, session_id=session_id)
    try:
        for event in events:
            if cancel():
                raise JobCancelled("Ciclo interrotto; i passaggi già salvati sono conservati")
            # La prova di dominio è lo stato salvato, non il cancello dei test software.
            if event.get("type") == "tool_result" and _progress_key(book_id) != before:
                return
            if event.get("type") in ("error", "node_failed"):
                raise RuntimeError(str(event.get("error") or event.get("text") or "Errore dell'harness"))
    finally:
        events.close()


def _progress_key(book_id):
    status = editorial.whole_status(book_id)
    return B.digest(B._json([status["snapshot"], B.next_work(book_id)]))


def _cycle(context, job):
    args = job["args"]
    book_id = job["scope"]
    deadline = time.monotonic() + args["max_seconds"]
    attempts = {}
    completed = 0
    runner = context or _run_harness
    def cancelled():
        return job["cancel_event"].is_set() or time.monotonic() >= deadline
    for step in range(args["max_steps"]):
        if cancelled():
            raise JobCancelled("Interruzione o limite di tempo raggiunto; ripresa dallo stato salvato")
        task = B.next_work(book_id)
        if task["action"] == "complete":
            return {"book_complete": True, "steps_completed": completed, "next": task}
        if task["action"] in ("revise", "revise_book"):
            key = (task["action"], task.get("chapter"))
            attempts[key] = attempts.get(key, 0) + 1
            if attempts[key] > 3:
                raise ValueError("Tre correzioni senza superare la revisione: riformulare la diagnosi editoriale prima di riprendere")
        before = _progress_key(book_id)
        job["message"] = f"Passaggio {step + 1}: {task['action']}" + (f" · capitolo {task['chapter']}" if task.get("chapter") else "")
        runner(book_id, task, cancelled, args.get("model", ""), f"{job['id']}_{step}")
        if cancelled():
            raise JobCancelled("Interruzione o limite di tempo raggiunto; i risultati salvati restano disponibili")
        if _progress_key(book_id) == before:
            raise ValueError("L'agente non ha prodotto un avanzamento verificabile nel libro; nessun completamento simulato")
        completed += 1
        job["progress"] = completed / args["max_steps"]
    following = B.next_work(book_id)
    return {"book_complete": following["action"] == "complete", "steps_completed": completed,
            "next": following, "stop_reason": "step_limit"}


def close_worker():
    global _worker, _root
    with _lock:
        if _worker is not None:
            if not _worker.close():
                raise RuntimeError("Il ciclo è ancora in arresto")
            _worker = None
            _root = None


def submit(book_id: str, max_steps: int = 12, max_seconds: int = 1800, model: str = "") -> dict:
    global _worker, _root
    B.get(book_id)
    B._number(max_steps, 1, 256)
    B._number(max_seconds, 30, 7200)
    B._text(model, "Modello", 300, empty=True)
    from .tools import register
    register()
    root = B.books_dir().resolve()
    with _lock:
        if _worker is not None and _root != root:
            close_worker()
        if _worker is None:
            _worker = PersistentJobWorker(_job_store(root), {"editorial_cycle": _cycle}, None, id_prefix="bookjob")
            _root = root
        _worker.store.recover()
        if any(job["scope"] == book_id and job["status"] in ("queued", "running") for job in _worker.store.list()):
            raise ValueError("Questo libro ha già un ciclo attivo o in coda")
        job = _worker.submit(book_id, "editorial_cycle", {"max_steps": max_steps, "max_seconds": max_seconds, "model": model})
    return {"job": public_job(job)}


def status(book_id: str, job_id: str = "") -> dict:
    B.get(book_id)
    root = B.books_dir().resolve()
    if not (root / "book_jobs.sqlite3").exists():
        return {"jobs": []}
    store = _job_store(root)
    store.recover()
    jobs = [public_job(job) for job in store.list() if job["scope"] == book_id and (not job_id or job["id"] == job_id)]
    return {"jobs": jobs[:20], "truncated": len(jobs) > 20}


def cancel(book_id: str, job_id: str) -> dict:
    B.get(book_id)
    B._text(job_id, "Lavoro", 100)
    root = B.books_dir().resolve()
    with _lock:
        if not (root / "book_jobs.sqlite3").exists():
            raise ValueError("Lavoro non trovato")
        store = _job_store(root)
        job = store.get(job_id)
        if not job or job["scope"] != book_id:
            raise ValueError("Lavoro non appartenente al libro")
        changed = _worker.cancel(job_id) if _worker is not None and _root == root else store.cancel(job_id)
    return {"cancel_requested": changed}
