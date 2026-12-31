import os, pdfplumber
from converter import InvoiceLayoutConverter

uploads = 'uploads'
conv = InvoiceLayoutConverter('uploads/ALS-141-26-27-PS_INV_Tanzania-1790081632.pdf')

for fname in sorted(os.listdir(uploads)):
    if fname.endswith('.pdf'):
        fpath = os.path.join(uploads, fname)
        try:
            with pdfplumber.open(fpath) as pdf:
                for p_idx, p in enumerate(pdf.pages):
                    tables = conv._find_tables_on_page(p)
                    if not tables: continue
                    t = tables[0]
                    cells = t.cells
                    y_lines = conv._cluster_values([c[1] for c in cells] + [c[3] for c in cells], 4)
                    num_rows = len(y_lines) - 1

                    # Find header_end
                    header_end = 0
                    for r in range(num_rows):
                        top, bot = y_lines[r], y_lines[r+1]
                        row_cells = [c for c in cells if abs(c[1]-top)<=4 and abs(c[3]-bot)<=4]
                        row_txt = ' '.join(conv._extract_cell_text(p, c) for c in row_cells).upper()
                        kw_hits = sum(1 for kw in conv._LINEITEM_HEADER_KEYWORDS if kw in row_txt)
                        if kw_hits >= 3:
                            header_end = r
                            break

                    # Bottom-up footer detection
                    footer_start = num_rows
                    footer_kw = [
                        "GRAND TOTAL", "NET TOTAL", "TOTAL INVOICE", "TOTAL AMOUNT",
                        "AMOUNT CHARGEABLE", "AMOUNT IN WORDS", "DECLARATION", "FOR ,",
                        "AUTHORIZED SIGNATORY", "AUTHORISED SIGNATORY", "TOTAL NET WEIGHT",
                        "E. & O.E", "E.&O.E", "TERMS & CONDITIONS", "BANK DETAILS",
                        "SIGNATURE"
                    ]
                    for r in range(num_rows - 1, header_end if header_end > 0 else -1, -1):
                        top, bot = y_lines[r], y_lines[r+1]
                        row_cells = [c for c in cells if abs(c[1]-top)<=4 and abs(c[3]-bot)<=4]
                        row_txt = ' '.join(conv._extract_cell_text(p, c) for c in row_cells).upper()
                        if any(kw in row_txt for kw in footer_kw) or (r == num_rows - 1 and "TOTAL" in row_txt and any(c.isdigit() for c in row_txt)):
                            footer_start = r
                        else:
                            # Not a footer row, stop scanning backwards
                            break

                    print(f"{fname[:25]:25s} p{p_idx+1}: h_end={header_end}, f_start={footer_start}, total_rows={num_rows}")
        except Exception as e:
            print(f"{fname[:25]:25s}: ERROR {e}")
