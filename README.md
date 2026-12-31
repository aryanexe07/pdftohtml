# SpatiaTable AI — PDF to HTML Table Engine

A personal open-source project by **Aryan** that converts digital PDF invoices and structured documents into layout-accurate, responsive HTML tables using spatial coordinate clustering and 3-zone semantic separation.

## Features

- **Dual Extraction Modes**:
  - **Grid Layout (`grid`)**: Reconstructs visual cell boundaries, `colspan`/`rowspan` merges, and text alignment using PDF drawn lines/rectangles with a text-coordinate clustering fallback.
  - **Semantic Tables (`semantic`)**: Isolates pure tabular data into clean `<table>` structures.
- **3-Zone Invoice Separation**: Automatically separates Header, Line Items (`<thead>` / `<tbody>`), and Footer sections.
- **Interactive Web Dashboard & CLI**:
  - Flask-based split-view web UI ([app.py](app.py)) with live parameter tuning (row/column tolerance, word gap, font scale) and 4 CSS themes (`modern`, `classic`, `minimal`, `warm`).
  - Command-line & batch converter ([verify_conversion.py](verify_conversion.py)).
- **Fast Single-Pass Word Extraction**: Pre-extracts and caches page words once per page to avoid repeated `page.crop()` overhead.

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Web Interface

```bash
python app.py
```

Open `http://127.0.0.1:5000` in your browser, upload a PDF, tune alignment sliders if needed, and export the generated HTML.

### CLI / Batch Mode

```bash
python verify_conversion.py path/to/invoice.pdf output.html -m grid -t modern
```

Options:
- `-m, --mode {grid,semantic}` — Extraction algorithm (default: `grid`)
- `-p, --page NUM` — Page number to convert (default: `1`)
- `-b, --batch` — Convert all pages in the PDF
- `-t, --theme {modern,classic,minimal,warm}` — CSS preset theme

## License

This project is open source under the [MIT License](LICENSE) — Copyright (c) 2026 Aryan.
