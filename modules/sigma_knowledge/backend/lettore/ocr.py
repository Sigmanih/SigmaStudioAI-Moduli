"""Le pagine scansionate: Tesseract su tutti i core, Qwen3-VL solo sulle pagine difficili.

Tesseract e' veloce, gira sulla CPU (anche sul Raspberry Pi) e dice da solo quanto e'
sicuro di ogni parola: e' il motore di tutte le pagine. Sbaglia pero' formule, tabelle e
scansioni rovinate, che Qwen3-VL legge molto meglio; il modello di visione costa decine di
secondi a pagina e occupa la GPU, quindi lo si chiama solo dove Tesseract si dichiara
incerto o vede simboli da formula.

I due lavorano insieme: mentre i processi Tesseract avanzano sulla CPU, la prima pagina
difficile e' gia' sulla GPU. La trascrizione di Qwen3-VL si tiene solo se contiene le parole
che Tesseract aveva letto con sicurezza: un modello di visione che «completa» una pagina
con frasi plausibili perde parole vere, e quel controllo lo scopre.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.logger import get_logger

log = get_logger(__name__)

#: 300 dpi e' la risoluzione su cui Tesseract e' addestrato: a 200 perde i pedici e le
#: note, oltre cresce solo il tempo.
DPI = 300
#: Una pagina con meno testo di cosi', coperta per meta' da un'immagine, e' una scansione.
TESTO_MINIMO = 120
COPERTURA_MINIMA = 0.5
#: Sotto questa confidenza media (pesata sui caratteri) la pagina va al modello di visione.
CONFIDENZA_BUONA = 80.0
#: Oppure se piu' di questa quota di parole e' sotto 60.
QUOTA_INCERTE = 0.15
#: Oppure se i simboli matematici superano questa quota dei caratteri: Tesseract li
#: legge come lettere sbagliate con confidenza alta.
QUOTA_SIMBOLI = 0.03
SIMBOLI = set("=+<>^_{}~∑∫√±×÷∂∞≤≥≈≠∈∉⊂∪∩→←↔αβγδεθλμπρστφχψωΔΣΩ∇")
#: La trascrizione del modello di visione si tiene se contiene almeno questa quota delle
#: parole che Tesseract ha letto con sicurezza.
ACCORDO_MINIMO = 0.7
#: Lato lungo dell'immagine per Qwen3-VL: una pagina A4 a 1600 px e' ~190 dpi, ancora
#: leggibile nelle note; oltre crescono i token visivi senza guadagno.
LATO_VISTA = 1600
TIMEOUT_PAGINA_S = 180

PROMPT_VISTA = """Questa e' la scansione di una pagina di un libro. Trascrivila.
Regole:
- Tutto il testo, nell'ordine di lettura, parola per parola, nella lingua originale. Non correggere, non tradurre, non riassumere.
- Formule in LaTeX fra $...$ (o $$...$$ se su una riga a se').
- Tabelle in Markdown.
- Figure e grafici come [Figura: descrizione breve], con le eventuali didascalie trascritte.
- Parole illeggibili come [illeggibile]: non indovinare.
- Niente commenti tuoi: rispondi solo con il testo della pagina."""


class Annullato(RuntimeError):
    """La lettura e' stata fermata durante l'OCR."""


# --------------------------------------------------------------------------- motore

def tesseract() -> Optional[Path]:
    """L'eseguibile: `SIGMA_TESSERACT`, poi il PATH, poi le cartelle d'installazione note."""
    candidati: List[Optional[str]] = [os.environ.get("SIGMA_TESSERACT"), shutil.which("tesseract")]
    if sys.platform.startswith("win"):
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                     os.environ.get("LOCALAPPDATA") and str(Path(os.environ["LOCALAPPDATA"]) / "Programs")):
            if base:
                candidati.append(str(Path(base) / "Tesseract-OCR" / "tesseract.exe"))
    for c in candidati:
        if c and Path(c).is_file():
            return Path(c)
    return None


def cartella_lingue() -> Optional[Path]:
    """I dati delle lingue fuori dall'installazione: l'installer di Windows mette solo
    l'inglese in Program Files, che senza amministratore non si puo' arricchire."""
    scelta = os.environ.get("SIGMA_TESSDATA")
    if scelta and Path(scelta).is_dir():
        return Path(scelta)
    try:
        from core import paths
        propria = paths.models_dir() / "tesseract" / "tessdata"
    except Exception:
        return None
    return propria if any(propria.glob("*.traineddata")) else None


_lingue_cache: Dict[str, Optional[str]] = {}


def _comando_base() -> List[str]:
    exe = tesseract()
    if exe is None:
        return []
    cmd = [str(exe)]
    dati = cartella_lingue()
    if dati is not None:
        cmd += ["--tessdata-dir", str(dati)]
    return cmd


def lingue() -> Optional[str]:
    """Le lingue da usare insieme (italiano e inglese se ci sono), o None senza Tesseract."""
    base = _comando_base()
    if not base:
        return None
    chiave = " ".join(base)
    if chiave not in _lingue_cache:
        try:
            uscita = subprocess.run(base + ["--list-langs"], capture_output=True, text=True, timeout=30,
                                    creationflags=_senza_finestra()).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("[OCR] Tesseract non risponde: %s", exc)
            return None
        presenti = {r.strip() for r in uscita.splitlines()[1:] if r.strip()}
        voluto = os.environ.get("SIGMA_OCR_LINGUE", "ita+eng")
        scelte = [l for l in voluto.split("+") if l in presenti] or sorted(presenti - {"osd"})[:1]
        _lingue_cache[chiave] = "+".join(scelte) or None
    return _lingue_cache[chiave]


def disponibile() -> bool:
    return lingue() is not None


def _senza_finestra() -> int:
    return subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0


def processi() -> int:
    """Quanti Tesseract in parallelo: uno per core lasciandone uno al resto dello Studio."""
    try:
        scelto = int(os.environ.get("SIGMA_OCR_PROCESSI", "0"))
    except ValueError:
        scelto = 0
    return scelto if scelto > 0 else max(1, min((os.cpu_count() or 2) - 1, 16))


# --------------------------------------------------------------------------- Tesseract

def _testo_da_tsv(tsv: str) -> Dict[str, Any]:
    """Testo ricostruito per righe e paragrafi, confidenza media e quota di parole incerte."""
    righe: Dict[Tuple[int, int, int], List[str]] = {}
    parole: List[Tuple[str, float]] = []
    for riga in tsv.splitlines()[1:]:
        campi = riga.split("\t")
        if len(campi) < 12 or campi[0] != "5":
            continue
        parola = campi[11].strip()
        if not parola:
            continue
        try:
            conf = float(campi[10])
            chiave = (int(campi[2]), int(campi[3]), int(campi[4]))
        except ValueError:
            continue
        righe.setdefault(chiave, []).append(parola)
        if conf >= 0:
            parole.append((parola, conf))
    pezzi: List[str] = []
    paragrafo_prima: Optional[Tuple[int, int]] = None
    for (blocco, par, _linea), ws in sorted(righe.items()):
        if paragrafo_prima is not None and (blocco, par) != paragrafo_prima:
            pezzi.append("")
        pezzi.append(" ".join(ws))
        paragrafo_prima = (blocco, par)
    caratteri = sum(len(p) for p, _ in parole) or 1
    return {
        "testo": "\n".join(pezzi).strip(),
        "confidenza": round(sum(len(p) * c for p, c in parole) / caratteri, 1) if parole else 0.0,
        "incerte": round(sum(1 for _, c in parole if c < 60) / len(parole), 3) if parole else 1.0,
        "sicure": [p for p, c in parole if c >= 90],
    }


def riconosci_immagine(png: bytes) -> Dict[str, Any]:
    """Una pagina (PNG) con Tesseract: testo, confidenza, parole incerte e parole sicure."""
    base, lingua = _comando_base(), lingue()
    if not base or not lingua:
        raise RuntimeError("Tesseract non installato")
    env = dict(os.environ)
    # Un thread per processo: con un Tesseract per core, l'OpenMP interno si pesta i piedi
    # e rallenta tutti invece di accelerare.
    env["OMP_THREAD_LIMIT"] = "1"
    esito = subprocess.run(base + ["stdin", "stdout", "-l", lingua, "--psm", "3",
                                  # Le opzioni al posto della configurazione `tsv`: la cartella
                                  # delle lingue fuori dall'installazione non ha `configs/`.
                                  "-c", "tessedit_create_tsv=1", "-c", "tessedit_create_txt=0"], input=png,
                           capture_output=True, timeout=TIMEOUT_PAGINA_S, env=env,
                           creationflags=_senza_finestra())
    if esito.returncode != 0:
        raise RuntimeError(esito.stderr.decode("utf-8", "replace")[-300:] or f"codice {esito.returncode}")
    return _testo_da_tsv(esito.stdout.decode("utf-8", "replace"))


def motivo_difficile(r: Dict[str, Any]) -> Optional[str]:
    """Perche' la pagina merita il modello di visione, o None se Tesseract basta."""
    testo = r.get("testo") or ""
    if len(testo) < 40:
        # Poche parole su una pagina scansionata: di solito la didascalia di una figura,
        # che il modello di visione sa anche descrivere. Una pagina bianca resta com'e'.
        return "figura" if testo else None
    if r["confidenza"] < CONFIDENZA_BUONA:
        return f"confidenza {r['confidenza']:.0f}"
    if r["incerte"] > QUOTA_INCERTE:
        return f"{r['incerte']:.0%} parole incerte"
    simboli = sum(1 for ch in testo if ch in SIMBOLI)
    if simboli / max(len(testo), 1) > QUOTA_SIMBOLI:
        return "formule"
    return None


def _parole(testo: str) -> Set[str]:
    return {p.lower() for p in re.findall(r"\w{4,}", testo)}


def accordo(trascrizione: str, sicure: List[str]) -> Optional[float]:
    """Quota delle parole lette con sicurezza da Tesseract presenti nella trascrizione.

    None se Tesseract ne aveva troppo poche per giudicare (una pagina di sole formule o
    una figura): li' non c'e' riscontro e si tiene la visione.
    """
    attese = {p.lower() for p in sicure if len(re.sub(r"\W", "", p)) >= 4}
    attese = {re.sub(r"\W", "", p) for p in attese}
    if len(attese) < 15:
        return None
    trovate = _parole(trascrizione)
    return sum(1 for p in attese if p in trovate) / len(attese)


# --------------------------------------------------------------------------- visione

def modalita_vista() -> str:
    """`SIGMA_OCR_VISTA`: auto (solo con una GPU da almeno 7 GB), sempre, mai."""
    scelta = os.environ.get("SIGMA_OCR_VISTA", "auto").strip().lower()
    return scelta if scelta in ("auto", "sempre", "mai") else "auto"


def vista_utilizzabile() -> bool:
    modo = modalita_vista()
    if modo == "mai":
        return False
    try:
        from core.harness import vista
    except Exception:
        return False
    if vista.file_modello() is None:
        return False
    if modo == "sempre":
        return True
    # Sulla CPU (il Raspberry Pi) Qwen3-VL impiega minuti a pagina: meglio il solo Tesseract.
    return any(g["vram_gb"] >= 7.0 for g in vista._inventario_gpu())


def trascrivi_con_vista(jpeg: bytes) -> str:
    from core.harness import vista
    testo, _modello = vista.occhio.guarda(jpeg, PROMPT_VISTA)
    return testo


# --------------------------------------------------------------------------- libro

def copertura_immagini(pagina) -> float:
    """Quota della pagina coperta da immagini (PyMuPDF)."""
    area = abs(pagina.rect) or 1.0
    coperta = 0.0
    for info in pagina.get_image_info():
        try:
            import fitz
            coperta += abs(fitz.Rect(info["bbox"]) & pagina.rect)
        except Exception:
            continue
    return min(1.0, coperta / area)


def serve_ocr(pagina, testo: str) -> bool:
    return len(testo.strip()) < TESTO_MINIMO and copertura_immagini(pagina) >= COPERTURA_MINIMA


def _leggi_cache(percorso: Optional[Path]) -> Dict[int, Dict[str, Any]]:
    if percorso is None or not percorso.exists():
        return {}
    uscita: Dict[int, Dict[str, Any]] = {}
    for riga in percorso.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(riga)
            uscita[int(r["n"])] = r
        except (ValueError, KeyError, TypeError):
            continue
    return uscita


def riconosci_pagine(doc, numeri: List[int], cache: Optional[Path] = None,
                     avanzamento: Optional[Callable[[int, int, int], None]] = None,
                     fermo: Optional[Callable[[], bool]] = None) -> Dict[int, Dict[str, Any]]:
    """OCR delle pagine indicate (numeri da 1) di un documento PyMuPDF gia' aperto.

    Il documento si tocca solo da questo thread (PyMuPDF non e' thread-safe): qui si
    disegnano le pagine, i processi Tesseract e il modello di visione ricevono byte.
    Ogni pagina finita va subito nella cache, cosi' una lettura interrotta non rifa' l'OCR.
    """
    fatte = _leggi_cache(cache)
    da_fare = [n for n in numeri if n not in fatte]
    if not da_fare:
        return {n: fatte[n] for n in numeri}
    con_vista = vista_utilizzabile()
    lavoratori = processi()
    log.info("[OCR] %d pagine con Tesseract (%s, %d processi)%s", len(da_fare), lingue(), lavoratori,
             ", Qwen3-VL sulle difficili" if con_vista else "")
    scrittura = threading.Lock()
    uscita_cache = cache.open("a", encoding="utf-8") if cache is not None else None
    risultati: Dict[int, Dict[str, Any]] = dict(fatte)
    stato = {"vista_in_coda": 0, "vista_fatte": 0}

    def salva(n: int, r: Dict[str, Any]) -> None:
        r = {k: v for k, v in r.items() if k != "sicure"}
        with scrittura:
            risultati[n] = dict(r, n=n)
            if uscita_cache is not None:
                uscita_cache.write(json.dumps(risultati[n], ensure_ascii=False) + "\n")
                uscita_cache.flush()

    def segnala() -> None:
        if avanzamento is not None:
            with scrittura:
                finite = sum(1 for n in numeri if n in risultati)
            avanzamento(finite, len(numeri), stato["vista_in_coda"] - stato["vista_fatte"])

    coda_vista: "queue.Queue[Optional[Tuple[int, bytes, Dict[str, Any]]]]" = queue.Queue()

    def lavora_vista() -> None:
        from core.harness import vista
        with vista.occhio.su_gpu():
            while True:
                voce = coda_vista.get()
                if voce is None:
                    return
                n, jpeg, r = voce
                if fermo is not None and fermo():
                    stato["vista_fatte"] += 1
                    continue  # la pagina non va in cache: alla ripresa si rifa'
                t0 = time.monotonic()
                try:
                    trascrizione = trascrivi_con_vista(jpeg)
                except Exception as exc:
                    log.warning("[OCR] pagina %d: modello di visione fallito (%s), resta Tesseract", n, exc)
                    trascrizione = ""
                quota = accordo(trascrizione, r.get("sicure") or []) if trascrizione else 0.0
                tenuta = bool(trascrizione) and "[il modello ha cominciato a ripetersi" not in trascrizione \
                    and (quota is None or quota >= ACCORDO_MINIMO)
                log.info("[OCR] pagina %d (%s): visione in %.0f s, accordo %s -> %s", n, r.get("motivo"),
                         time.monotonic() - t0, "n/d" if quota is None else f"{quota:.2f}",
                         "visione" if tenuta else "Tesseract")
                if tenuta:
                    salva(n, dict(r, testo=trascrizione, fonte="visione",
                                  accordo=None if quota is None else round(quota, 2)))
                else:
                    salva(n, dict(r, fonte="tesseract", accordo=None if quota is None else round(quota, 2)))
                stato["vista_fatte"] += 1
                segnala()

    filo_vista: Optional[threading.Thread] = None
    if con_vista:
        filo_vista = threading.Thread(target=lavora_vista, name="ocr-vista", daemon=True)
        filo_vista.start()

    def disegna(n: int, dpi: int, formato: str, colore: bool = False) -> bytes:
        import fitz
        pix = doc[n - 1].get_pixmap(dpi=dpi, colorspace=fitz.csRGB if colore else fitz.csGRAY)
        return pix.tobytes(formato)

    try:
        with ThreadPoolExecutor(max_workers=lavoratori, thread_name_prefix="ocr") as pool:
            in_corso: Dict[Future, int] = {}
            prossime = iter(da_fare)
            esaurite = False
            while in_corso or not esaurite:
                # Al massimo due pagine disegnate in attesa per processo: un libro di 600
                # pagine a 300 dpi non deve stare tutto in memoria (il Pi ha 8 GB).
                while not esaurite and len(in_corso) < lavoratori * 2:
                    n = next(prossime, None)
                    if n is None:
                        esaurite = True
                        break
                    in_corso[pool.submit(riconosci_immagine, disegna(n, DPI, "png"))] = n
                if fermo is not None and fermo():
                    for f in in_corso:
                        f.cancel()
                    raise Annullato("lettura fermata durante l'OCR")
                finiti, _ = wait(list(in_corso), timeout=1.0, return_when=FIRST_COMPLETED)
                for f in finiti:
                    n = in_corso.pop(f)
                    try:
                        r = f.result()
                    except Exception as exc:
                        log.warning("[OCR] pagina %d non riconosciuta: %s", n, exc)
                        r = {"testo": "", "confidenza": 0.0, "incerte": 1.0, "sicure": []}
                    r["fonte"] = "tesseract"
                    motivo = motivo_difficile(r)
                    if motivo and con_vista:
                        r["motivo"] = motivo
                        pagina = doc[n - 1]
                        lato = max(pagina.rect.width, pagina.rect.height) or 842
                        dpi = max(72, int(LATO_VISTA / lato * 72))
                        stato["vista_in_coda"] += 1
                        coda_vista.put((n, disegna(n, dpi, "jpeg", colore=True), r))
                    else:
                        if motivo:
                            r["motivo"] = motivo
                        salva(n, r)
                    segnala()
        if filo_vista is not None:
            coda_vista.put(None)
            # Il modello di visione e' piu' lento: si aspetta che finisca le pagine in coda.
            while filo_vista.is_alive():
                filo_vista.join(timeout=1.0)
                if fermo is not None and fermo():
                    raise Annullato("lettura fermata durante l'OCR")
    finally:
        if filo_vista is not None and filo_vista.is_alive():
            coda_vista.put(None)
        if uscita_cache is not None:
            uscita_cache.close()
    return {n: risultati[n] for n in numeri if n in risultati}
