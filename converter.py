"""
SpatiaTable AI - Core Conversion Engine (v3)

Converts PDF invoice pages to pixel-accurate HTML table layouts
with intelligent 3-zone separation: Header, Line Items, Footer.

Strategy:
1. PRIMARY: Detect drawn lines/rects in the PDF and use pdfplumber's
   find_tables() with line-based strategy to identify actual cell boundaries.
   Text is extracted per-cell using page.crop() for accuracy.
2. FALLBACK: If no drawn lines exist, use text-coordinate clustering
   to build a layout grid.
3. ZONE DETECTION: Heuristic keyword-based detection splits the table
   into Header (company/buyer info), Line Items (product rows), and
   Footer (totals/declarations) sections.
"""

import os
import bisect
import pdfplumber


class InvoiceLayoutConverter:
    def __init__(self, pdf_path):
        self.pdf_path = pdf_path
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF file not found at: {pdf_path}")
        self._page_words_cache = {}
        self._cell_text_cache = {}

    def get_pdf_metadata(self):
        with pdfplumber.open(self.pdf_path) as pdf:
            return {
                "filename": os.path.basename(self.pdf_path),
                "pages_count": len(pdf.pages),
                "metadata": pdf.metadata,
            }

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    def _cluster_values(self, values, tolerance=3):
        """Cluster nearby 1-D coordinates, returning sorted representative values."""
        if not values:
            return []
        sorted_vals = sorted(set(values))
        clusters = []
        current = [sorted_vals[0]]
        for v in sorted_vals[1:]:
            if v - current[-1] <= tolerance:
                current.append(v)
            else:
                clusters.append(round(sum(current) / len(current), 2))
                current = [v]
        if current:
            clusters.append(round(sum(current) / len(current), 2))
        return clusters

    def _snap_index(self, val, sorted_list, tolerance=6):
        """Return the index of the closest value in sorted_list within tolerance.
        Uses binary search for O(log n) performance and deterministic results."""
        if not sorted_list:
            return None
        pos = bisect.bisect_left(sorted_list, val)
        best, best_d = None, float("inf")
        # Check the insertion point and its neighbors
        for i in range(max(0, pos - 1), min(len(sorted_list), pos + 2)):
            d = abs(sorted_list[i] - val)
            if d < best_d:
                best_d = d
                best = i
        return best if best_d <= tolerance else None

    def _get_page_words(self, page):
        """Extract and cache all words on a page once to avoid repeated page.crop() calls."""
        pid = id(page)
        if pid not in self._page_words_cache:
            self._page_words_cache[pid] = page.extract_words(
                x_tolerance=2, y_tolerance=2
            )
        return self._page_words_cache[pid]

    def _get_cell_words(self, page, bbox):
        """Return pre-extracted words whose centers fall inside the padded cell bbox."""
        x0, top, x1, bottom = bbox
        pad = 1.0
        x0c = max(0, x0 + pad)
        topc = max(0, top + pad)
        x1c = min(float(page.width), x1 - pad)
        botc = min(float(page.height), bottom - pad)
        if x1c <= x0c or botc <= topc:
            return []
        return [
            w for w in self._get_page_words(page)
            if x0c <= (w["x0"] + w["x1"]) * 0.5 <= x1c
            and topc <= (w["top"] + w["bottom"]) * 0.5 <= botc
        ]

    def _extract_cell_text(self, page, bbox):
        """Extract and cache cell text from pre-extracted page words."""
        cache_key = (id(page), tuple(bbox))
        if cache_key in self._cell_text_cache:
            return self._cell_text_cache[cache_key]

        words = self._get_cell_words(page, bbox)
        if not words:
            self._cell_text_cache[cache_key] = ""
            return ""

        words_sorted = sorted(words, key=lambda w: (w["top"], w["x0"]))
        lines = []
        current_line = [words_sorted[0]]
        line_top = words_sorted[0]["top"]
        for w in words_sorted[1:]:
            if abs(w["top"] - line_top) <= 3.0:
                current_line.append(w)
            else:
                current_line.sort(key=lambda item: item["x0"])
                lines.append(" ".join(item["text"] for item in current_line))
                current_line = [w]
                line_top = w["top"]
        if current_line:
            current_line.sort(key=lambda item: item["x0"])
            lines.append(" ".join(item["text"] for item in current_line))

        result = "\n".join(lines).strip()
        self._cell_text_cache[cache_key] = result
        return result

    @staticmethod
    def _escape(text):
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )

    def _escape_cell_content(self, text):
        if not text:
            return ""
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        if not lines:
            return ""
        if len(lines) == 1:
            return f"<span>{self._escape(lines[0])}</span>"
        else:
            label = self._escape(lines[0])
            value = "<br>".join(self._escape(l) for l in lines[1:])
            return f"<p>{label}</p> <span>{value}</span>"

    @staticmethod
    def _detect_align(text):
        clean = (
            text.replace("$", "")
            .replace("€", "")
            .replace("£", "")
            .replace(",", "")
            .replace(".", "")
            .replace("-", "")
            .replace(" ", "")
            .replace("\n", "")
        )
        if clean.isdigit() and len(clean) > 0:
            return "right"
        return "left"

    def _detect_cell_alignment(self, page, bbox, text):
        """
        Geometrically and semantically detect cell text alignment:
        - 'center': centered titles ('INVOICE', 'PACKING LIST', etc.), or text geometrically centered in the cell
        - 'right': numeric values, currency amounts, or text right-aligned near the right cell edge
        - 'left': default
        """
        if not text:
            return "left"
        clean = text.strip()
        upper = clean.upper()

        if upper in {
            "INVOICE", "TAX INVOICE", "COMMERCIAL INVOICE", "PACKING LIST",
            "PROFORMA INVOICE", "PERFORMA INVOICE", "BILL OF SUPPLY",
            "DELIVERY CHALLAN", "CREDIT NOTE", "DEBIT NOTE"
        }:
            return "center"

        cx0, ctop, cx1, cbot = bbox
        cell_w = cx1 - cx0
        if cell_w <= 0:
            return "left"

        words = self._get_cell_words(page, bbox)

        if words:
            min_x = min(w["x0"] for w in words)
            max_x = max(w["x1"] for w in words)
            text_mid = (min_x + max_x) / 2
            cell_mid = (cx0 + cx1) / 2
            left_pad = min_x - cx0
            right_pad = cx1 - max_x
            diff = abs(text_mid - cell_mid)

            if diff <= max(cell_w * 0.06, 5.0) and left_pad >= 3.0 and right_pad >= 3.0:
                return "center"

            if right_pad <= 4.0 and left_pad > 6.0:
                return "right"

        num_clean = (
            clean.replace("$", "")
            .replace("€", "")
            .replace("£", "")
            .replace("USD", "")
            .replace("INR", "")
            .replace("EUR", "")
            .replace(",", "")
            .replace(".", "")
            .replace("-", "")
            .replace("%", "")
            .replace(" ", "")
            .replace("\n", "")
        )
        if num_clean.isdigit() and len(num_clean) > 0:
            return "right"

        return "left"

    # ------------------------------------------------------------------
    # Zone Detection: Header / Line Items / Footer
    # ------------------------------------------------------------------

    # Keywords that indicate a "column header row" (start of line items)
    _LINEITEM_HEADER_KEYWORDS = {
        "SR NO", "S.NO", "S NO", "SL NO", "SL.NO", "SR.NO",
        "DESCRIPTION", "PARTICULARS", "GOODS",
        "QTY", "QUANTITY", "NOS", "PCS",
        "RATE", "UNIT PRICE", "PRICE",
        "AMOUNT", "TOTAL", "VALUE",
        "SHIPPING MARK", "MARKS", "MARK",
        "NO. & KIND", "PKGS", "PACKAGES",
        "HS CODE", "HSN", "HSN CODE", "TARIFF",
        "UNIT", "UOM", "WEIGHT", "NET WT", "GROSS WT",
        "FOB", "CIF", "CFR",
    }

    # Keywords that indicate the footer/totals zone
    _FOOTER_KEYWORDS = {
        "GRAND TOTAL", "NET TOTAL", "TOTAL INVOICE", "TOTAL AMOUNT",
        "AMOUNT CHARGEABLE", "AMOUNT IN WORDS", "IN WORDS",
        "DECLARATION", "WE HEREBY", "WE DECLARE", "CERTIFY",
        "AUTHORIZED SIGNATORY", "AUTHORISED SIGNATORY",
        "FOOTER FOR", "E. & O.E", "E.&O.E", "TOTAL NET WEIGHT",
        "FOR,", "SIGNATURE", "TERMS & CONDITIONS", "BANK DETAILS",
    }

    def _detect_zones(self, grid, num_rows, num_cols):
        """
        Detect 3 zones in the table grid:
        - Header zone: rows 0..header_end (exclusive)
        - Line items zone: rows header_end..footer_start (exclusive)
        - Footer zone: rows footer_start..num_rows

        Returns (header_end_row, footer_start_row).
        If no zones detected, returns (0, num_rows) meaning everything is one block.
        """
        header_end = 0
        footer_start = num_rows

        # --- Find the column header row (marks end of header, start of line items) ---
        for r in range(num_rows):
            row_text = self._get_row_text(grid, r, num_cols).upper()
            if not row_text.strip():
                continue
            keyword_hits = sum(1 for kw in self._LINEITEM_HEADER_KEYWORDS if kw in row_text)
            if keyword_hits >= 3:
                header_end = r
                break

        # --- Find the footer start row using bottom-up scan ---
        # Scan from the bottom of the table upwards to find where the true footer begins
        search_start = header_end if header_end > 0 else -1
        for r in range(num_rows - 1, search_start, -1):
            row_text = self._get_row_text(grid, r, num_cols).upper()
            if not row_text.strip():
                continue
            is_footer_row = any(kw in row_text for kw in self._FOOTER_KEYWORDS) or (
                r == num_rows - 1 and "TOTAL" in row_text and any(ch.isdigit() for ch in row_text)
            )
            if is_footer_row:
                footer_start = r
            else:
                # Reached line items row from the bottom; stop scanning
                break

        # Validate: header_end must be before footer_start
        if header_end >= footer_start:
            header_end = 0
            footer_start = num_rows

        return (header_end, footer_start)

    def _get_row_text(self, grid, row_idx, num_cols):
        """Concatenate all text from cells in a given row."""
        texts = []
        for c in range(num_cols):
            cell = grid[row_idx][c]
            if cell and cell.get("is_parent") and cell.get("text"):
                texts.append(cell["text"])
        return " ".join(texts)

    def _render_zone_table(self, page, zone_cells, zone_class, font_scale=1.0, is_lineitems=False):
        """
        Renders an independent zone table with its own column tracks, <colgroup>,
        and precise colspan/rowspan management.
        """
        if not zone_cells:
            return ""

        zx = self._cluster_values([c[0] for c in zone_cells] + [c[2] for c in zone_cells], tolerance=4)
        zy = self._cluster_values([c[1] for c in zone_cells] + [c[3] for c in zone_cells], tolerance=4)
        ncols = len(zx) - 1
        nrows = len(zy) - 1
        if ncols <= 0 or nrows <= 0:
            return ""

        tw = zx[-1] - zx[0]
        col_w = [round((zx[i + 1] - zx[i]) / tw * 100, 2) if tw else round(100 / ncols, 2) for i in range(ncols)]

        sum_w = sum(col_w)
        if abs(sum_w - 100.0) > 0.001 and col_w:
            col_w[-1] = round(col_w[-1] + (100.0 - sum_w), 2)

        # colgroup_html = "  <colgroup>\n"
        # for w in col_w:
        #     colgroup_html += f'    <col style="width: {w}%;">\n'
        # colgroup_html += "  </colgroup>\n"

        grid = [[None] * ncols for _ in range(nrows)]

        for cx0, ctop, cx1, cbot in zone_cells:
            ci = self._snap_index(cx0, zx, tolerance=6)
            ci_end = self._snap_index(cx1, zx, tolerance=6)
            ri = self._snap_index(ctop, zy, tolerance=6)
            ri_end = self._snap_index(cbot, zy, tolerance=6)

            if any(v is None for v in (ci, ci_end, ri, ri_end)):
                continue

            cs = min(max(ci_end - ci, 1), ncols - ci)
            rs = min(max(ri_end - ri, 1), nrows - ri)
            if cs <= 0 or rs <= 0:
                continue

            text = self._extract_cell_text(page, (cx0, ctop, cx1, cbot))
            align = self._detect_cell_alignment(page, (cx0, ctop, cx1, cbot), text)

            existing = grid[ri][ci]
            if existing is not None and existing.get("is_parent"):
                if len(text) <= len(existing.get("text", "")):
                    continue
                old_cs = existing.get("colspan", 1)
                old_rs = existing.get("rowspan", 1)
                for r2 in range(ri, min(ri + old_rs, nrows)):
                    for c2 in range(ci, min(ci + old_cs, ncols)):
                        if r2 == ri and c2 == ci:
                            continue
                        if grid[r2][c2] and not grid[r2][c2].get("is_parent"):
                            grid[r2][c2] = None

            cell_width = round(sum(col_w[ci: ci + cs]), 2)
            grid[ri][ci] = {
                "text": text,
                "colspan": cs,
                "rowspan": rs,
                "align": align,
                "width": cell_width,
                "is_parent": True,
            }
            for r2 in range(ri, min(ri + rs, nrows)):
                for c2 in range(ci, min(ci + cs, ncols)):
                    if r2 == ri and c2 == ci:
                        continue
                    grid[r2][c2] = {"is_parent": False}

        rows_html = []
        for r in range(nrows):
            tds = []
            for c in range(ncols):
                cell = grid[r][c]
                if cell is None:
                    cw = col_w[c]
                    tds.append(f'<td style="width: {cw}%;"></td>')
                elif cell.get("is_parent"):
                    escaped = self._escape_cell_content(cell["text"])
                    attrs = []
                    cs = cell["colspan"]
                    rs = cell["rowspan"]
                    if cs > 1:
                        attrs.append(f'colspan="{cs}"')
                    if rs > 1:
                        attrs.append(f'rowspan="{rs}"')
                    attrs.append(f'style="width: {cell["width"]}%;"')

                    classes = []
                    if cell.get("align") == "right":
                        classes.append("num-cell")
                    elif cell.get("align") == "center":
                        classes.append("center-cell")

                    upper = cell.get("text", "").upper()
                    if any(
                        kw in upper
                        for kw in [
                            "TOTAL", "INVOICE", "AMOUNT", "DESCRIPTION",
                            "QTY", "S.NO", "GRAND", "NET", "TAX", "SUBTOTAL",
                        ]
                    ):
                        classes.append("bold-cell")

                    if classes:
                        attrs.append(f'class="{" ".join(classes)}"')
                    attr_str = (" " + " ".join(attrs)) if attrs else ""
                    tds.append(f"<td{attr_str}>{escaped}</td>")
                else:
                    continue  # merged child

            rows_html.append(f"    <tr>{''.join(tds)}</tr>")

        table_html = f'  <table class="invoice-table {zone_class}">\n'
        # table_html += colgroup_html
        if is_lineitems and len(rows_html) > 1:
            first_row_text = " ".join(
                grid[0][c]["text"].upper()
                for c in range(ncols)
                if grid[0][c] and grid[0][c].get("is_parent")
            )
            kw_hits = sum(1 for kw in self._LINEITEM_HEADER_KEYWORDS if kw in first_row_text)
            if kw_hits >= 2:
                table_html += "    <thead>\n"
                table_html += rows_html[0] + "\n"
                table_html += "    </thead>\n"
                table_html += "    <tbody>\n"
                table_html += "\n".join(rows_html[1:]) + "\n"
                table_html += "    </tbody>\n"
            else:
                table_html += "    <tbody>\n" + "\n".join(rows_html) + "\n    </tbody>\n"
        else:
            table_html += "    <tbody>\n" + "\n".join(rows_html) + "\n    </tbody>\n"
        table_html += "  </table>\n"

        return table_html

    # ------------------------------------------------------------------
    # Primary path: line-based table detection
    # ------------------------------------------------------------------

    def _page_has_drawn_lines(self, page):
        """Return True if the page contains enough drawn vector lines for table detection.
        Detects actual PDF line objects AND thin filled rectangles used as border lines."""
        h_count = 0
        v_count = 0
        for line in page.lines or []:
            if abs(line["bottom"] - line["top"]) <= 2:
                h_count += 1
            elif abs(line["x1"] - line["x0"]) <= 2:
                v_count += 1
        for rect in page.rects or []:
            w = abs(rect["x1"] - rect["x0"])
            h = abs(rect["bottom"] - rect["top"])
            if w > 3 and h > 3:
                # Large rect (actual box) — counts as both
                h_count += 2
                v_count += 2
            elif w > 10 and h <= 3:
                # Thin horizontal rect used as a border line
                h_count += 1
            elif h > 10 and w <= 3:
                # Thin vertical rect used as a border line
                v_count += 1
        return h_count >= 2 and v_count >= 2

    def _find_tables_on_page(self, page):
        """Find tables using pdfplumber's line-based strategy with relaxed tolerances."""
        settings = {
            "vertical_strategy": "lines",
            "horizontal_strategy": "lines",
            "snap_tolerance": 5,
            "snap_x_tolerance": 5,
            "snap_y_tolerance": 5,
            "join_tolerance": 5,
            "join_x_tolerance": 5,
            "join_y_tolerance": 5,
            "edge_min_length": 8,
            "min_words_vertical": 0,
            "min_words_horizontal": 0,
            "intersection_tolerance": 8,
            "intersection_x_tolerance": 8,
            "intersection_y_tolerance": 8,
        }
        tables = page.find_tables(settings)
        if not tables:
            # Try with even more relaxed tolerances
            settings["snap_tolerance"] = 8
            settings["snap_x_tolerance"] = 8
            settings["snap_y_tolerance"] = 8
            settings["join_tolerance"] = 8
            settings["intersection_tolerance"] = 12
            settings["intersection_x_tolerance"] = 12
            settings["intersection_y_tolerance"] = 12
            tables = page.find_tables(settings)
        return tables

    def _table_to_html(self, page, table, font_scale=1.0):
        """
        Convert a pdfplumber Table into zone-separated HTML.
        Produces up to 3 sections: header, line-items, footer.
        Each zone operates on its natural column tracks, eliminating colspan distortion
        and maintaining balanced 50%/50% splits without gaps.
        """
        cells = table.cells
        if not cells:
            return ""

        y_lines = self._cluster_values([c[1] for c in cells] + [c[3] for c in cells], tolerance=4)
        num_rows = len(y_lines) - 1
        if num_rows <= 0:
            return ""

        # Find header_end (marks start of line items)
        header_end = 0
        for r in range(num_rows):
            top, bot = y_lines[r], y_lines[r + 1]
            row_cells = [c for c in cells if abs(c[1] - top) <= 4 and abs(c[3] - bot) <= 4]
            row_txt = " ".join(self._extract_cell_text(page, c) for c in row_cells).upper()
            kw_hits = sum(1 for kw in self._LINEITEM_HEADER_KEYWORDS if kw in row_txt)
            if kw_hits >= 3:
                header_end = r
                break

        # Find footer_start using bottom-up scan
        footer_start = num_rows
        search_start = header_end if header_end > 0 else -1
        for r in range(num_rows - 1, search_start, -1):
            top, bot = y_lines[r], y_lines[r + 1]
            row_cells = [c for c in cells if abs(c[1] - top) <= 4 and abs(c[3] - bot) <= 4]
            row_txt = " ".join(self._extract_cell_text(page, c) for c in row_cells).upper()
            is_footer_row = any(kw in row_txt for kw in self._FOOTER_KEYWORDS) or (
                r == num_rows - 1 and "TOTAL" in row_txt and any(ch.isdigit() for ch in row_txt)
            )
            if is_footer_row:
                footer_start = r
            else:
                break

        if header_end >= footer_start:
            header_end = 0
            footer_start = num_rows

        tables_html = []

        # 1. Header zone
        if header_end > 0:
            h_cells = [c for c in cells if c[3] <= y_lines[header_end] + 4]
            h_table = self._render_zone_table(page, h_cells, "header-zone", font_scale, is_lineitems=False)
            if h_table:
                tables_html.append(h_table)

        # 2. Line items zone
        li_start_y = y_lines[header_end] - 4 if header_end > 0 else y_lines[0] - 4
        li_end_y = y_lines[footer_start] + 4 if footer_start < num_rows else y_lines[-1] + 4
        li_cells = [c for c in cells if c[1] >= li_start_y and c[3] <= li_end_y]
        if li_cells:
            li_table = self._render_zone_table(page, li_cells, "lineitems-zone", font_scale, is_lineitems=True)
            if li_table:
                tables_html.append(li_table)

        # 3. Footer zone
        if footer_start < num_rows:
            f_cells = [c for c in cells if c[1] >= y_lines[footer_start] - 4]
            f_table = self._render_zone_table(page, f_cells, "footer-zone", font_scale, is_lineitems=False)
            if f_table:
                tables_html.append(f_table)

        # Fallback if no zone split
        if not tables_html:
            single_table = self._render_zone_table(page, cells, "main-zone", font_scale, is_lineitems=False)
            if single_table:
                tables_html.append(single_table)

        return "".join(tables_html)

    # ------------------------------------------------------------------
    # Non-table text rendering
    # ------------------------------------------------------------------

    def _words_to_text_blocks(self, words, page_width, font_scale=1.0):
        """
        Group non-table words into positioned text blocks.
        Returns list of (y_position, html_string).
        """
        if not words:
            return []

        words = sorted(words, key=lambda w: (w["top"], w["x0"]))

        # Split into blocks separated by vertical gaps
        blocks = []
        cur = [words[0]]
        for w in words[1:]:
            if w["top"] - cur[-1]["bottom"] > 10:
                blocks.append(cur)
                cur = [w]
            else:
                cur.append(w)
        if cur:
            blocks.append(cur)

        result = []
        for block in blocks:
            y_pos = block[0]["top"]
            # Group into lines
            lines = []
            cur_line = [block[0]]
            for w in block[1:]:
                if abs(w["top"] - cur_line[0]["top"]) <= 4:
                    cur_line.append(w)
                else:
                    lines.append(cur_line)
                    cur_line = [w]
            if cur_line:
                lines.append(cur_line)

            html = '<div class="text-block">\n'
            for line_words in lines:
                line_words.sort(key=lambda w: w["x0"])
                text = " ".join(w["text"] for w in line_words)
                escaped = self._escape(text)
                avg_h = sum(w["bottom"] - w["top"] for w in line_words) / len(line_words)
                fs = round(avg_h * font_scale, 1)
                style = f"font-size: {fs}px;"
                if fs > 13:
                    style += " font-weight: 700;"
                left_pct = round(line_words[0]["x0"] / page_width * 100, 1)
                if left_pct > 5:
                    style += f" padding-left: {left_pct}%;"
                html += f'  <p style="{style}">{escaped}</p>\n'
            html += "</div>\n"
            result.append((y_pos, html))
        return result

    # ------------------------------------------------------------------
    # Main public API: convert_to_grid_html
    # ------------------------------------------------------------------

    def convert_to_grid_html(
        self,
        page_num=1,
        row_tolerance=4.0,
        col_tolerance=6.0,
        word_gap=10.0,
        font_scale=1.0,
        border_style="modern",
    ):
        """
        Convert a PDF page to an accurate HTML table layout.
        Uses drawn PDF lines for bordered invoices (primary strategy).
        Falls back to text-coordinate grid when no drawn lines exist.
        """
        with pdfplumber.open(self.pdf_path) as pdf:
            if page_num < 1 or page_num > len(pdf.pages):
                return "<p>Page index out of range.</p>"

            page = pdf.pages[page_num - 1]
            page_width = float(page.width)

            # Check if the page has drawn lines/rects
            if self._page_has_drawn_lines(page):
                return self._convert_with_lines(page, page_width, font_scale, border_style)
            else:
                return self._convert_with_text_grid(
                    page, page_width, row_tolerance, col_tolerance,
                    word_gap, font_scale, border_style,
                )

    def _convert_with_lines(self, page, page_width, font_scale, border_style):
        """Primary strategy: use drawn lines to detect table cells."""
        tables = self._find_tables_on_page(page)

        if not tables:
            return self._convert_with_text_grid(
                page, page_width, 4.0, 6.0, 10.0, font_scale, border_style,
            )

        # Build regions: (y_pos, html_content)
        regions = []
        table_bboxes = [t.bbox for t in tables]

        # Table HTML
        for table in tables:
            html = self._table_to_html(page, table, font_scale)
            if html:
                regions.append((table.bbox[1], html))

        # Non-table text
        all_words = page.extract_words(
            keep_blank_chars=True,
            x_tolerance=2,
            y_tolerance=2,
        )

        def inside_table(w):
            for tx0, ttop, tx1, tbot in table_bboxes:
                if (
                    w["x0"] >= tx0 - 3
                    and w["x1"] <= tx1 + 3
                    and w["top"] >= ttop - 3
                    and w["bottom"] <= tbot + 3
                ):
                    return True
            return False

        non_table = [w for w in all_words if not inside_table(w)]
        for y_pos, html in self._words_to_text_blocks(non_table, page_width, font_scale):
            regions.append((y_pos, html))

        regions.sort(key=lambda r: r[0])
        body = "\n".join(r[1] for r in regions)
        css = self._get_css_preset(border_style)
        return self._wrap_html(body, css, "Converted Invoice Layout")

    # ------------------------------------------------------------------
    # Fallback: text-coordinate grid (for PDFs without drawn lines)
    # ------------------------------------------------------------------

    def _convert_with_text_grid(
        self, page, page_width, row_tol, col_tol, word_gap, font_scale, border_style,
    ):
        """Fallback when no drawn lines exist. Builds grid from text positions.
        Also applies zone detection to separate header/line-items/footer."""
        page_height = float(page.height)
        raw_words = page.extract_words(keep_blank_chars=True, x_tolerance=2, y_tolerance=2)
        if not raw_words:
            return "<p>No text found on this page.</p>"

        boxes = self._group_words(raw_words, word_gap, row_tol)
        if not boxes:
            return "<p>No text blocks detected.</p>"

        x_coords = []
        y_coords = []
        for box in boxes:
            x_coords.extend([box["x0"], box["x1"]])
            y_coords.extend([box["top"], box["bottom"]])

        x_lines = self._cluster_values(x_coords, col_tol)
        y_lines = self._cluster_values(y_coords, row_tol)

        if x_lines[0] > 10:
            x_lines.insert(0, 0)
        if x_lines[-1] < page_width - 10:
            x_lines.append(page_width)
        if y_lines[0] > 10:
            y_lines.insert(0, 0)
        if y_lines[-1] < page_height - 10:
            y_lines.append(page_height)

        num_cols = len(x_lines) - 1
        num_rows = len(y_lines) - 1
        if num_cols <= 0 or num_rows <= 0:
            return "<p>Unable to form grid.</p>"

        grid = [[None] * num_cols for _ in range(num_rows)]

        for box in boxes:
            ci = self._snap_index(box["x0"], x_lines, tolerance=col_tol + 3)
            ci_end = self._snap_index(box["x1"], x_lines, tolerance=col_tol + 3)
            ri = self._snap_index(box["top"], y_lines, tolerance=row_tol + 3)
            ri_end = self._snap_index(box["bottom"], y_lines, tolerance=row_tol + 3)
            if any(v is None for v in (ci, ci_end, ri, ri_end)):
                continue
            colspan = max(ci_end - ci, 1)
            rowspan = max(ri_end - ri, 1)
            ci = min(ci, num_cols - 1)
            ri = min(ri, num_rows - 1)
            colspan = min(colspan, num_cols - ci)
            rowspan = min(rowspan, num_rows - ri)

            # Conflict resolution: keep cell with more text
            existing = grid[ri][ci]
            if existing is not None and existing.get("is_parent"):
                if len(box["text"]) <= len(existing.get("text", "")):
                    continue
                # Clear old child markers
                old_cs = existing.get("colspan", 1)
                old_rs = existing.get("rowspan", 1)
                for r2 in range(ri, min(ri + old_rs, num_rows)):
                    for c2 in range(ci, min(ci + old_cs, num_cols)):
                        if r2 == ri and c2 == ci:
                            continue
                        if grid[r2][c2] and not grid[r2][c2].get("is_parent"):
                            grid[r2][c2] = None

            if grid[ri][ci] is None or (existing and existing.get("is_parent") and len(box["text"]) > len(existing.get("text", ""))):
                grid[ri][ci] = {
                    "text": box["text"],
                    "colspan": colspan,
                    "rowspan": rowspan,
                    "align": box.get("align", "left"),
                    "size": box.get("size", 10) * font_scale,
                    "is_parent": True,
                }
                for r2 in range(ri, min(ri + rowspan, num_rows)):
                    for c2 in range(ci, min(ci + colspan, num_cols)):
                        if r2 == ri and c2 == ci:
                            continue
                        grid[r2][c2] = {"is_parent": False}

        total_x = x_lines[-1] - x_lines[0]
        col_widths = [
            round((x_lines[i + 1] - x_lines[i]) / total_x * 100, 2) for i in range(num_cols)
        ]

        # --- Zone detection for text-grid fallback ---
        header_end, footer_start = self._detect_zones(grid, num_rows, num_cols)

        table_html = ""

        if header_end > 0 or footer_start < num_rows:
            # Zones detected — produce separated sections

            # Header zone
            if header_end > 0:
                header_rows = self._render_fallback_zone_rows(
                    grid, col_widths, 0, header_end, num_cols, num_rows, font_scale
                )
                if header_rows:
                    table_html += '<div class="invoice-header-section">\n'
                    table_html += '  <table class="invoice-table fallback-grid header-zone">\n    <tbody>\n'
                    table_html += "\n".join(header_rows)
                    table_html += "\n    </tbody>\n  </table>\n</div>\n"

            # Line items zone
            li_start = header_end
            li_end = footer_start
            if li_start < li_end:
                thead_rows = []
                tbody_rows = []
                if header_end > 0:
                    thead_rows = self._render_fallback_zone_rows(
                        grid, col_widths, li_start, li_start + 1, num_cols, num_rows, font_scale
                    )
                    tbody_rows = self._render_fallback_zone_rows(
                        grid, col_widths, li_start + 1, li_end, num_cols, num_rows, font_scale
                    )
                else:
                    tbody_rows = self._render_fallback_zone_rows(
                        grid, col_widths, li_start, li_end, num_cols, num_rows, font_scale
                    )
                if thead_rows or tbody_rows:
                    table_html += '<div class="invoice-lineitems-section">\n'
                    table_html += '  <table class="invoice-table fallback-grid lineitems-zone">\n'
                    if thead_rows:
                        table_html += "    <thead>\n" + "\n".join(thead_rows) + "\n    </thead>\n"
                    if tbody_rows:
                        table_html += "    <tbody>\n" + "\n".join(tbody_rows) + "\n    </tbody>\n"
                    table_html += "  </table>\n</div>\n"

            # Footer zone
            if footer_start < num_rows:
                footer_rows = self._render_fallback_zone_rows(
                    grid, col_widths, footer_start, num_rows, num_cols, num_rows, font_scale
                )
                if footer_rows:
                    table_html += '<div class="invoice-footer-section">\n'
                    table_html += '  <table class="invoice-table fallback-grid footer-zone">\n    <tbody>\n'
                    table_html += "\n".join(footer_rows)
                    table_html += "\n    </tbody>\n  </table>\n</div>\n"
        else:
            # No zones — single table (original behavior)
            rows_html = self._render_fallback_zone_rows(
                grid, col_widths, 0, num_rows, num_cols, num_rows, font_scale
            )
            table_html = '<table class="invoice-table fallback-grid">\n  <tbody>\n'
            table_html += "\n".join(rows_html)
            table_html += "\n  </tbody>\n</table>"

        css = self._get_css_preset(border_style)
        return self._wrap_html(table_html, css, "Converted Invoice Layout")

    def _render_fallback_zone_rows(self, grid, col_widths, start_row, end_row, num_cols, num_rows, font_scale):
        """
        Render text-grid rows for a zone range, with font-size and alignment styles.
        Clamps rowspan to zone boundaries.
        """
        rows_html = []
        for r in range(start_row, end_row):
            tds = []
            has_content = False
            for c in range(num_cols):
                cell = grid[r][c]
                if cell is None:
                    cell_width = round(col_widths[c], 2)
                    tds.append(f'<td style="width: {cell_width}%;"></td>')
                elif cell.get("is_parent"):
                    has_content = True
                    escaped = self._escape_cell_content(cell["text"])
                    attrs = []

                    # Clamp to zone boundary
                    colspan = min(cell.get("colspan", 1), num_cols - c)
                    rowspan = min(cell.get("rowspan", 1), end_row - r)

                    if colspan > 1:
                        attrs.append(f'colspan="{colspan}"')
                    if rowspan > 1:
                        attrs.append(f'rowspan="{rowspan}"')

                    cell_width = round(sum(col_widths[c: c + colspan]), 2)

                    styles = [f"width: {cell_width}%"]
                    if cell.get("size"):
                        styles.append(f'font-size: {round(cell["size"], 1)}px')
                    if cell.get("align", "left") != "left":
                        styles.append(f'text-align: {cell["align"]}')
                    cls = []
                    if cell.get("align") == "right":
                        cls.append("num-cell")
                    if cls:
                        attrs.append(f'class="{" ".join(cls)}"')
                    if styles:
                        attrs.append(f'style="{"; ".join(styles)}"')
                    attr_str = (" " + " ".join(attrs)) if attrs else ""
                    tds.append(f"<td{attr_str}>{escaped}</td>")
                else:
                    continue
            if has_content:
                rows_html.append(f"    <tr>{''.join(tds)}</tr>")
        return rows_html

    def _group_words(self, words, gap_tol=10, line_tol=3.5):
        if not words:
            return []
        words_sorted = sorted(words, key=lambda w: (w["top"], w["x0"]))
        lines = []
        cur_line = [words_sorted[0]]
        for w in words_sorted[1:]:
            if abs(w["top"] - cur_line[0]["top"]) <= line_tol:
                cur_line.append(w)
            else:
                lines.append(cur_line)
                cur_line = [w]
        if cur_line:
            lines.append(cur_line)

        boxes = []
        for line in lines:
            line.sort(key=lambda w: w["x0"])
            cur = [line[0]]
            for w in line[1:]:
                if w["x0"] - cur[-1]["x1"] <= gap_tol:
                    cur.append(w)
                else:
                    boxes.append(self._merge_words(cur))
                    cur = [w]
            if cur:
                boxes.append(self._merge_words(cur))
        return boxes

    def _merge_words(self, words):
        x0 = min(w["x0"] for w in words)
        x1 = max(w["x1"] for w in words)
        top = min(w["top"] for w in words)
        bottom = max(w["bottom"] for w in words)
        text = " ".join(w["text"] for w in words)
        avg_size = sum(w.get("size", 10) for w in words) / len(words)
        align = self._detect_align(text)
        return {
            "text": text,
            "x0": x0,
            "x1": x1,
            "top": top,
            "bottom": bottom,
            "size": avg_size,
            "align": align,
        }

    # ------------------------------------------------------------------
    # Semantic table extraction (alternate mode)
    # ------------------------------------------------------------------

    def convert_to_semantic_html(self, page_num=1, border_style="modern"):
        """
        Extract explicit data tables using pdfplumber's table finder.
        Non-table text is rendered as header/footer sections.
        """
        with pdfplumber.open(self.pdf_path) as pdf:
            if page_num < 1 or page_num > len(pdf.pages):
                return "<p>Page index out of range.</p>"

            page = pdf.pages[page_num - 1]
            page_width = float(page.width)

            # Try line strategy first, then text strategy
            tables = self._find_tables_on_page(page)
            if not tables:
                settings_text = {
                    "vertical_strategy": "text",
                    "horizontal_strategy": "text",
                    "snap_tolerance": 4,
                }
                tables = page.find_tables(settings_text)

            table_bboxes = [t.bbox for t in tables]
            all_words = page.extract_words(keep_blank_chars=True, x_tolerance=2, y_tolerance=2)

            def inside(w):
                for tx0, ttop, tx1, tbot in table_bboxes:
                    if (
                        w["x0"] >= tx0 - 3
                        and w["x1"] <= tx1 + 3
                        and w["top"] >= ttop - 3
                        and w["bottom"] <= tbot + 3
                    ):
                        return True
                return False

            header_words, footer_words, between_words = [], [], []
            if table_bboxes:
                first_top = min(b[1] for b in table_bboxes)
                last_bot = max(b[3] for b in table_bboxes)
                for w in all_words:
                    if inside(w):
                        continue
                    if w["top"] < first_top:
                        header_words.append(w)
                    elif w["top"] > last_bot:
                        footer_words.append(w)
                    else:
                        between_words.append(w)
            else:
                header_words = all_words

            # Build table HTML blocks
            tables_html = []
            for table in tables:
                data = table.extract()
                if not data or not data[0]:
                    continue
                cols_count = max(len(row) for row in data)

                # Compute column widths from cell boundaries if possible
                cells = table.cells
                all_x_vals = set()
                for cx0, _, cx1, _ in cells:
                    all_x_vals.add(cx0)
                    all_x_vals.add(cx1)
                x_sorted = self._cluster_values(list(all_x_vals), 4)
                if len(x_sorted) >= 2:
                    total_w = x_sorted[-1] - x_sorted[0]
                    cw = []
                    for i in range(len(x_sorted) - 1):
                        cw.append(round((x_sorted[i+1] - x_sorted[i]) / total_w * 100, 2))
                    # If mismatch with cols_count, fall back to even widths
                    if len(cw) != cols_count:
                        cw = [round(100 / cols_count, 2)] * cols_count
                else:
                    cw = [round(100 / cols_count, 2)] * cols_count

                tbl = '<table class="data-table">\n'

                # First row as header
                tbl += "  <thead>\n    <tr>\n"
                for c, cell in enumerate(data[0]):
                    val = self._escape_cell_content(str(cell or ""))
                    cell_width = cw[c] if c < len(cw) else round(100 / len(data[0]), 2)
                    tbl += f'      <th style="width: {cell_width}%;">{val}</th>\n'
                tbl += "    </tr>\n  </thead>\n  <tbody>\n"

                for row in data[1:]:
                    if all(cell is None or str(cell).strip() == "" for cell in row):
                        continue
                    tbl += "    <tr>\n"
                    for c, cell in enumerate(row):
                        cell_str = str(cell or "").strip()
                        align_cls = ""
                        if self._detect_align(cell_str) == "right":
                            align_cls = ' class="num-cell"'
                        val = self._escape_cell_content(cell_str)
                        cell_width = cw[c] if c < len(cw) else round(100 / len(row), 2)
                        tbl += f'      <td{align_cls} style="width: {cell_width}%;">{val}</td>\n'
                    tbl += "    </tr>\n"
                tbl += "  </tbody>\n</table>\n"
                tables_html.append((table.bbox[1], tbl))

            # Build text blocks
            header_blocks = self._words_to_text_blocks(header_words, page_width)
            footer_blocks = self._words_to_text_blocks(footer_words, page_width)
            between_blocks = self._words_to_text_blocks(between_words, page_width)

            # Combine all regions
            regions = []
            for y, html in header_blocks:
                regions.append((y, html))
            for y, html in tables_html:
                regions.append((y, html))
            for y, html in between_blocks:
                regions.append((y, html))
            for y, html in footer_blocks:
                regions.append((y, html))

            regions.sort(key=lambda r: r[0])
            body = "\n".join(r[1] for r in regions)

            css = self._get_css_preset(border_style)
            extra_css = """
.data-table {
    width: 100%;
    border-collapse: collapse;
    margin: 16px 0;
    font-size: 12px;
    border: 1px solid #000000;
}
.data-table th {
    background-color: var(--invoice-header-bg, #f5f6fa);
    color: var(--invoice-header-text, #2f3640);
    font-weight: 600;
    text-align: left;
    padding: 8px 10px;
    border: 1px solid #000000;
}
.data-table td {
    padding: 6px 10px;
    border: 1px solid #000000;
    color: var(--invoice-text-color, #333);
}
"""
            return self._wrap_html(body, css + extra_css, "Semantic Invoice Layout")

    # ------------------------------------------------------------------
    # HTML document wrapper
    # ------------------------------------------------------------------

    def _wrap_html(self, body, css, title):
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="author" content="Aryan">
<title>{title}</title>
<style>
{css}
.aryan-watermark {{
    margin-top: 10px;
    font-size: 9px;
    color: #94a3b8;
    text-align: right;
    letter-spacing: 0.02em;
}}
</style>
</head>
<body>
<!-- Generated by SpatiaTable AI | Personal Project by Aryan (MIT License) -->
{body}
<div class="aryan-watermark">Generated by SpatiaTable AI &middot; Built by Aryan</div>
</body>
</html>"""

    # ------------------------------------------------------------------
    # CSS presets — all cells in .invoice-table get visible borders
    # ------------------------------------------------------------------

    def _get_css_preset(self, style_preset):
        common = """
.text-block {{
    margin: 8px 0;
}}
.text-block p {{
    margin: 2px 0;
    line-height: 1.4;
}}
.num-cell {{
    text-align: right;
}}
.center-cell {{
    text-align: center;
}}
.bold-cell {{
    font-weight: 700;
}}
.fallback-grid td {{
    border: none;
}}
.invoice-table td p, .data-table th p, .data-table td p {{
    margin: 0 0 3px 0;
    font-size: 9px;
    font-weight: 600;
    color: #64748b;
}}
.invoice-table td span, .data-table th span, .data-table td span {{
    font-size: 11px;
    color: #000000;
}}

/* ---- Zone Separation Styles ---- */
.invoice-header-section,
.invoice-lineitems-section,
.invoice-footer-section {{
    margin: 0;
    padding: 0;
}}

/* Line-items thead styling */
.lineitems-zone thead td {{
    background-color: var(--invoice-header-bg, #f1f5f9);
    font-weight: 700;
    font-size: 11px;
}}
"""
        presets = {
            "modern": """
:root {{
    --invoice-border-color: #cbd5e1;
    --invoice-text-color: #1e293b;
    --invoice-header-bg: #f1f5f9;
    --invoice-header-text: #334155;
}}
body {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background-color: #ffffff;
    color: var(--invoice-text-color);
    margin: 0;
}}
.invoice-table {{
    width: 100%;
    border-collapse: collapse;
    border: 1px solid #000000;
}}
.invoice-table td {{
    padding: 5px 7px;
    font-size: 11px;
    line-height: 1.4;
    color: var(--invoice-text-color);
    border: 1px solid #000000;
    word-wrap: break-word;
    overflow-wrap: break-word;
    vertical-align: top;
}}
""",
            "classic": """
:root {{
    --invoice-border-color: #222222;
    --invoice-text-color: #000000;
    --invoice-header-bg: #eeeeee;
    --invoice-header-text: #000000;
}}
body {{
    font-family: "Courier New", Courier, monospace;
    background-color: #ffffff;
    color: var(--invoice-text-color);
    margin: 0;
}}
.invoice-table {{
    width: 100%;
    border-collapse: collapse;
    # table-layout: fixed;
    border: 2px solid #000000;
}}
.invoice-table td {{
    padding: 4px 6px;
    font-size: 11px;
    line-height: 1.3;
    border: 1px solid #000000;
    vertical-align: top;
}}
""",
            "minimal": """
:root {{
    --invoice-border-color: #e5e7eb;
    --invoice-text-color: #374151;
    --invoice-header-bg: transparent;
    --invoice-header-text: #111827;
}}
body {{
    font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
    background-color: #ffffff;
    color: var(--invoice-text-color);
    margin: 0;
   
}}
.invoice-table {{
    width: 100%;
    border-collapse: collapse;
    # table-layout: fixed;
    border: 1px solid #000000;
}}
.invoice-table td {{
    padding: 5px 6px;
    font-size: 11px;
    line-height: 1.5;
    border: 1px solid #000000;
    vertical-align: top;
}}
""",
            "warm": """
:root {{
    --invoice-border-color: #d4a76a;
    --invoice-text-color: #2c3e50;
    --invoice-header-bg: #fcf8f2;
    --invoice-header-text: #d35400;
}}
body {{
    font-family: 'Georgia', serif;
    background-color: #ffffff;
    color: var(--invoice-text-color);
    margin: 0;
}}
.invoice-table {{
    width: 100%;
    border-collapse: collapse;
    # table-layout: fixed;
    border: 1px solid #000000;
}}
.invoice-table td {{
    padding: 5px 7px;
    font-size: 11px;
    line-height: 1.4;
    border: 1px solid #000000;
    vertical-align: top;
}}
""",
        }
        chosen = presets.get(style_preset, presets["modern"])
        return (chosen + common).format()
