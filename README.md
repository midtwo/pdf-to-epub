# Scanned PDF → EPUB3

A local-first pipeline for converting scanned Chinese/bilingual PDF books into clean, readable **EPUB3** files on Apple Silicon (macOS), combining **MinerU OCR**, structural Markdown cleanup, and **Pandoc**.

![PDF to EPUB desktop interface](./assets/screenshot.png)

## Pipeline Overview

1. **OCR & Layout Analysis (`pipeline.py`)**: Runs `mineru-kit` locally on Apple Silicon (MPS + `llama.cpp` VLM) to parse scanned pages into Markdown while extracting book title/author metadata via `pdfinfo`.
2. **Book-Structure Markdown Cleanup (`clean_md.py`)**:
   - Strips running headers, Arabic & full-width page numbers, and blank-page OCR artifacts.
   - Merges split chapter headings and normalizes section levels (`#` / `##`).
   - Converts MinerU HTML footnotes into standard Markdown footnotes (`[^f1]`).
   - Promotes plain-text bullet lines (`·`, `•`, escaped `\-`) into proper Markdown lists and cleans repeated decorative/label headings.
3. **EPUB3 Packaging (`epub.css` + Pandoc)**: Generates a styled EPUB3 with table of contents (`--toc`, `--toc-depth=2`, `--split-level=1`) and embedded metadata.
4. **Desktop Drag-and-Drop GUI (`app.py`) & CLI (`convert.sh`)**: Queue multiple PDFs via a native Tkinter drag-and-drop window or run headless from the terminal.

## Usage

### CLI

```bash
# Convert a page range
./convert.sh "/path/to/book.pdf" 8-14 out/sample

# Convert the entire book
./convert.sh "/path/to/book.pdf" all out/book
```

### Desktop GUI

```bash
.venv/bin/python app.py
```

## Requirements

- macOS (Apple Silicon recommended for local MinerU MPS acceleration)
- Python 3.10+ with `mineru-kit` in `.venv/` (and optional `tkinterdnd2` for drag-and-drop)
- `pandoc` and `poppler` (`pdfinfo`)
