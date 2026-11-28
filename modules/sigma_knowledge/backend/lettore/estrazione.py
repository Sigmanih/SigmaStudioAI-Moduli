"""Dal file alle pagine e ai capitoli, e dai capitoli ai blocchi che sigma legge in un colpo."""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger

log = get_logger(__name__)

#: Un blocco sta sotto i ~8k token: con il prompt e gli appunti resta largo nella finestra
#: anche a 32k, e la lettura di un blocco costa pochi secondi.
CARATTERI_BLOCCO = 24000
#: Capitoli piu' corti si uniscono al successivo: un blocco da mezza pagina costa una
#: generazione intera per due righe di appunti.
CARATTERI_MINIMI = 3000
#: Pagina virtuale per i testi senza pagine (txt, md): le citazioni hanno comunque un riferimento.
CARATTERI_PAGINA = 3000
FORMATI = (".pdf", ".epub", ".txt", ".md")


def _pulisci(testo: str) -> str:
    testo = testo.replace("­", "")          # trattini morbidi a fine riga
    testo = re.sub(r"-\n(?=[a-zàèéìòù])", "", testo)  # parole spezzate a capo
    testo = re.sub(r"[ \t]+", " ", testo)
    return re.sub(r"\n{3,}", "\n\n", testo).strip()


def _da_pymupdf(percorso: Path, cache_ocr: Optional[Path] = None,
                avanzamento: Optional[Callable[[int, int, int], None]] = None,
                fermo: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    import fitz  # PyMuPDF: legge PDF ed EPUB

    from . import ocr

    doc = fitz.open(str(percorso))
    info_ocr: Dict[str, Any] = {}
    try:
        pagine = [{"n": i + 1, "testo": _pulisci(p.get_text("text") or "")} for i, p in enumerate(doc)]
        # Pagina per pagina: un libro puo' avere il testo vero e qualche tavola scansionata.
        scansionate = [p["n"] for p in pagine if ocr.serve_ocr(doc[p["n"] - 1], p["testo"])]
        if scansionate and ocr.disponibile():
            t0 = time.monotonic()
            riconosciute = ocr.riconosci_pagine(doc, scansionate, cache_ocr, avanzamento, fermo)
            for n, r in riconosciute.items():
                pagine[n - 1].update(testo=_pulisci(r.get("testo") or ""), fonte=r.get("fonte"),
                                     confidenza=r.get("confidenza"))
            info_ocr = {"pagine": len(scansionate),
                        "visione": sum(1 for r in riconosciute.values() if r.get("fonte") == "visione"),
                        "incerte": sum(1 for r in riconosciute.values()
                                       if r.get("motivo") and r.get("fonte") != "visione"),
                        "secondi": round(time.monotonic() - t0)}
        elif scansionate:
            info_ocr = {"pagine": len(scansionate), "mancante": True}
        indice = doc.get_toc(simple=True) or []
        titolo = (doc.metadata or {}).get("title") or percorso.stem
    finally:
        doc.close()
    # Il livello dell'indice che divide il libro in capitoli: il primo con almeno tre voci.
    capitoli: List[Dict[str, Any]] = []
    for livello in (1, 2):
        voci = [(t, max(1, int(p))) for lv, t, p in indice if lv == livello and p and int(p) > 0]
        if len(voci) >= 3:
            for i, (t, da) in enumerate(voci):
                a = voci[i + 1][1] - 1 if i + 1 < len(voci) else len(pagine)
                if a >= da:
                    capitoli.append({"titolo": str(t).strip(), "da": da, "a": a})
            break
    libro = {"titolo": str(titolo).strip(), "pagine": pagine, "capitoli": capitoli}
    if info_ocr:
        libro["ocr"] = info_ocr
    return libro


def _da_testo(percorso: Path) -> Dict[str, Any]:
    testo = percorso.read_text(encoding="utf-8", errors="replace")
    pagine, buffer, n = [], "", 0
    for paragrafo in testo.split("\n\n"):
        buffer += paragrafo + "\n\n"
        if len(buffer) >= CARATTERI_PAGINA:
            n += 1
            pagine.append({"n": n, "testo": _pulisci(buffer)})
            buffer = ""
    if buffer.strip():
        pagine.append({"n": n + 1, "testo": _pulisci(buffer)})
    capitoli: List[Dict[str, Any]] = []
    if percorso.suffix.lower() == ".md":
        for p in pagine:
            for riga in p["testo"].splitlines():
                m = re.match(r"^#{1,2}\s+(.+)", riga)
                if m:
                    capitoli.append({"titolo": m.group(1).strip(), "da": p["n"]})
        for i, c in enumerate(capitoli):
            c["a"] = max(c["da"], capitoli[i + 1]["da"] - 1) if i + 1 < len(capitoli) else len(pagine)
        if len(capitoli) < 2:
            capitoli = []
    return {"titolo": percorso.stem, "pagine": pagine, "capitoli": capitoli}


def estrai(percorso: Path, cache_ocr: Optional[Path] = None,
          avanzamento: Optional[Callable[[int, int, int], None]] = None,
          fermo: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Pagine e capitoli del file. Senza indice, i capitoli sono gruppi di pagine.

    Le pagine scansionate passano dall'OCR; `cache_ocr` le salva una per una,
    `avanzamento(fatte, totale, in_visione)` ne racconta il progresso.
    """
    percorso = Path(percorso)
    estensione = percorso.suffix.lower()
    if estensione not in FORMATI:
        raise ValueError(f"Formato non supportato: {estensione}. Formati letti: {', '.join(FORMATI)}")
    libro = _da_pymupdf(percorso, cache_ocr, avanzamento, fermo) if estensione in (".pdf", ".epub")         else _da_testo(percorso)
    caratteri = sum(len(p["testo"]) for p in libro["pagine"])
    if caratteri < 200:
        if (libro.get("ocr") or {}).get("mancante"):
            raise ValueError("Il file e' una scansione e l'OCR non e' installato: serve Tesseract "
                             "(Windows: winget install UB-Mannheim.TesseractOCR; "
                             "Raspberry Pi: apt install tesseract-ocr tesseract-ocr-ita).")
        raise ValueError("Il file non contiene testo leggibile: ne' testo selezionabile ne' testo "
                         "riconoscibile nelle immagini.")
    if not libro["capitoli"]:
        # Senza indice le parti sono gruppi di pagine grandi quanto un blocco: un capitolo
        # per pagina costava una lettura per pagina.
        parti, da, accumulo = [], None, 0
        for p in libro["pagine"]:
            da = p["n"] if da is None else da
            accumulo += len(p["testo"])
            if accumulo >= CARATTERI_BLOCCO:
                parti.append({"titolo": f"Pagine {da}-{p['n']}", "da": da, "a": p["n"]})
                da, accumulo = None, 0
        if da is not None:
            ultima = libro["pagine"][-1]["n"]
            parti.append({"titolo": f"Pagine {da}-{ultima}", "da": da, "a": ultima})
        libro["capitoli"] = parti
    libro["caratteri"] = caratteri
    return libro


def blocchi(libro: Dict[str, Any]) -> List[Dict[str, Any]]:
    """I pezzi da leggere uno alla volta, ciascuno con il suo capitolo e le sue pagine.

    Un capitolo lungo si spezza ai confini di pagina; quelli corti si uniscono al
    successivo finche' il blocco non ha abbastanza testo.
    """
    pagine = {p["n"]: p["testo"] for p in libro["pagine"]}
    uscita: List[Dict[str, Any]] = []
    for indice, cap in enumerate(libro["capitoli"]):
        numeri = [n for n in range(cap["da"], cap["a"] + 1) if pagine.get(n)]
        if not numeri:
            continue
        pezzo: List[int] = []
        for n in numeri:
            if pezzo and sum(len(pagine[x]) for x in pezzo) + len(pagine[n]) > CARATTERI_BLOCCO:
                uscita.append({"capitolo": indice, "pagine": pezzo})
                pezzo = []
            pezzo.append(n)
        uscita.append({"capitolo": indice, "pagine": pezzo})
    # Unione dei blocchi troppo corti con il successivo (anche fra capitoli: il blocco tiene l'elenco).
    uniti: List[Dict[str, Any]] = []
    for b in uscita:
        b.setdefault("capitoli", [b["capitolo"]])
        if uniti and sum(len(pagine[n]) for n in uniti[-1]["pagine"]) < CARATTERI_MINIMI \
                and sum(len(pagine[n]) for n in uniti[-1]["pagine"] + b["pagine"]) <= CARATTERI_BLOCCO:
            uniti[-1]["pagine"] += b["pagine"]
            if b["capitolo"] not in uniti[-1]["capitoli"]:
                uniti[-1]["capitoli"].append(b["capitolo"])
            continue
        uniti.append(b)
    for i, b in enumerate(uniti):
        b["id"] = i
        b["testo"] = "\n\n".join(f"[p. {n}]\n{pagine[n]}" for n in b["pagine"])
    return uniti
