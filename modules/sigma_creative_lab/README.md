# Creative Lab 3D/2D — SigmaStudioAI Module

Modulo open-source per la generazione e manipolazione multimodale in **SigmaStudioAI**.

## Funzionalità
- 🎨 Text-to-Image (FLUX.1, SDXL, SD 1.5) via ComfyUI o API cloud
- 🖼️ Img2Img, Inpainting, Upscale, Style Transfer
- ✂️ Rimozione sfondo con SAM2 e rembg
- 🧊 Generazione 3D da immagine (Hunyuan3D, TripoSR)
- 🔧 Mesh Lab: ottimizzazione geometria con Blender headless
- 🎨 Materiali PBR (albedo, normal, roughness, metallic, AO)
- 🎬 Generazione video Text→Video e Image→Video (Wan2.1, LTX-Video)
- 🔗 Pipeline a nodi DAG multi-step
- 🤖 11 tool MCP per agenti AI

## Libri e revisione narrativa

La sezione **Libri** importa manoscritti Markdown e offre una preview per capitoli
con indice, corsivi, stacchi di scena e note editoriali separate. I progetti vivono
in `works/creative/libri/`: ogni archivio conserva bibbia, scaletta, personaggi,
testi, versioni e revisioni. L'originale importato non viene modificato.

I tool `book_*` sono condivisi fra MCP, harness e route HTTP. I ruoli
`book_author` e `book_editor` coprono stesura e letture separate di continuità,
chiarezza, drammaturgia e stile. `book_next` indica il prossimo lavoro salvato;
non avvia un generatore in background. Per continuazioni lunghe si usa l'harness
esistente. `book_export` produce Markdown o HTML autonomo con indice.
`book_run` avvia esplicitamente un ciclo durevole con limiti, arresto e ripresa.
Il dossier comprende personaggi evolutivi, cronologia, scene, promesse e relazioni;
ricerca, confronto e ripristino sono disponibili nella sezione Libri. La revisione
finale dell'intero libro copre struttura, archi, ritmo, risoluzioni e finale.
Le revisioni registrate non sono una certificazione automatica della qualità.
Contratto operativo: [`books/workflow.md`](books/workflow.md).

## Installazione
Dal **Hub Moduli & Estensioni** di SigmaStudioAI → Installa "Creative Lab 3D/2D"

## Struttura
```
sigma_creative_lab/
├── manifest.json
├── requirements.txt
├── frontend/          ← 28 componenti React + CSS
└── backend/           ← 44 file Python, 36 route HTTP, 11 MCP tool
```

---
Parte di [SigmaStudioAI-Moduli](https://github.com/Sigmanih/SigmaStudioAI-Moduli)
