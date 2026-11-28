"""Rotte HTTP del lettore: /api/lettore/*."""
from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from core.logger import get_logger

from . import lavori as L

log = get_logger(__name__)
router = APIRouter()


class NuovoLibro(BaseModel):
    nome_file: str
    #: Il file in base64 (anche data URL) oppure il percorso di un file gia' in data/ o works/.
    dati: Optional[str] = None
    percorso: Optional[str] = None


class Domanda(BaseModel):
    domanda: str


def _errore(exc: Exception) -> HTTPException:
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail="Libro non trovato")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    log.exception("[Lettore] errore nella rotta")
    return HTTPException(status_code=500, detail=str(exc))


@router.post("/libri")
def crea(body: NuovoLibro) -> Dict[str, Any]:
    try:
        if body.percorso:
            from core import paths
            sorgente = Path(body.percorso)
            # Solo file dell'utente: la rotta non deve diventare un modo per leggere il disco.
            if not paths.is_user_path(sorgente) or not sorgente.is_file():
                raise ValueError("Il percorso deve essere un file dentro data/ o works/")
            return {"id": L.nuovo_libro(body.nome_file or sorgente.name, sorgente=sorgente)}
        if not body.dati:
            raise ValueError("Serve il file (dati) oppure il suo percorso")
        grezzo = body.dati.split(",", 1)[1] if body.dati.startswith("data:") else body.dati
        try:
            contenuto = base64.b64decode(grezzo, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("Il file non e' in base64 valido")
        return {"id": L.nuovo_libro(body.nome_file, dati=contenuto)}
    except Exception as exc:
        raise _errore(exc)


@router.get("/libri")
def elenco() -> Dict[str, Any]:
    return {"libri": L.elenco()}


@router.get("/libri/{libro_id}")
def dettaglio(libro_id: str) -> Dict[str, Any]:
    try:
        return L.dettaglio(libro_id)
    except Exception as exc:
        raise _errore(exc)


@router.get("/libri/{libro_id}/appunti.md", response_class=PlainTextResponse)
def appunti_md(libro_id: str) -> str:
    try:
        percorso = L._cartella(libro_id) / "appunti.md"
        if not percorso.exists():
            raise FileNotFoundError(libro_id)
        return percorso.read_text(encoding="utf-8")
    except Exception as exc:
        raise _errore(exc)


@router.post("/libri/{libro_id}/domanda")
def domanda(libro_id: str, body: Domanda) -> Dict[str, Any]:
    if not body.domanda.strip():
        raise HTTPException(status_code=400, detail="Domanda vuota")
    try:
        return L.domanda(libro_id, body.domanda.strip())
    except Exception as exc:
        raise _errore(exc)


@router.post("/libri/{libro_id}/annulla")
def annulla(libro_id: str) -> Dict[str, Any]:
    return {"annullato": L.annulla(libro_id)}


@router.post("/libri/{libro_id}/riprendi")
def riprendi(libro_id: str) -> Dict[str, Any]:
    try:
        L.riprendi(libro_id)
        return {"ripreso": True}
    except Exception as exc:
        raise _errore(exc)


@router.delete("/libri/{libro_id}")
def elimina(libro_id: str) -> Dict[str, Any]:
    try:
        L.elimina(libro_id)
        return {"eliminato": True}
    except Exception as exc:
        raise _errore(exc)
