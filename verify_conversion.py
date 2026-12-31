#!/usr/bin/env python
"""
SpatiaTable AI - CLI Interface & Verification Utility
Provides a professional command line interface to batch convert PDF invoices
directly to layout-accurate HTML tables.
"""

import os
import sys
import argparse
from converter import InvoiceLayoutConverter

def main():
    parser = argparse.ArgumentParser(
        description="SpatiaTable AI - Convert PDF invoices to layout-accurate HTML tables using spatial clustering."
    )
    parser.add_argument("input_pdf", nargs="?", help="Path to the input PDF file to convert")
    parser.add_argument("output_html", nargs="?", help="Path to save the output HTML (default: [input_basename].html)")
    parser.add_argument("-p", "--page", type=int, default=1, help="Page number to convert (default: 1)")
    parser.add_argument("-m", "--mode", choices=["grid", "semantic"], default="grid", 
                        help="Extraction algorithm: 'grid' (pixel-accurate visual layout) or 'semantic' (pure tabular data)")
    parser.add_argument("-r", "--row-tol", type=float, default=4.0, help="Row alignment tolerance in points (default: 4.0)")
    parser.add_argument("-c", "--col-tol", type=float, default=6.0, help="Column alignment tolerance in points (default: 6.0)")
    parser.add_argument("-g", "--gap", type=float, default=10.0, help="Word horizontal gap tolerance in points (default: 10.0)")
    parser.add_argument("-s", "--scale", type=float, default=1.0, help="Font sizing multiplier scale (default: 1.0)")
    parser.add_argument("-t", "--theme", choices=["modern", "classic", "minimal", "warm"], default="modern",
                        help="CSS Styling Preset Theme (default: modern)")
    parser.add_argument("-b", "--batch", action="store_true", help="Batch convert all pages in the PDF")

    args = parser.parse_args()

    # If no arguments are passed, show interactive instructions
    if not args.input_pdf:
        print("=" * 70)
        print(" SpatiaTable AI - High-Fidelity PDF to HTML Table Engine ")
        print("=" * 70)
        print("\n[CLI Usage]:")
        print("  python verify_conversion.py <input.pdf> [output.html] [options]")
        print("\n[Options]:")
        print("  -m, --mode {grid,semantic}   Extraction mode (default: grid)")
        print("  -p, --page NUM               Target page (default: 1)")
        print("  -r, --row-tol FLOAT          Row grouping tolerance (default: 4.0)")
        print("  -c, --col-tol FLOAT          Column grouping tolerance (default: 6.0)")
        print("  -t, --theme THEME            CSS Theme preset: modern, classic, minimal, warm")
        print("  -b, --batch                  Convert all pages of the PDF to HTML")
        print("\n[Web Interface]:")
        print("  To run the full side-by-side interactive dashboard, execute:")
        print("  python app.py")
        print("\nLooking for PDF files in the current folder...")
        
        # Scan for PDFs
        current_dir = os.path.dirname(os.path.abspath(__file__))
        pdfs = [f for f in os.listdir(current_dir) if f.lower().endswith('.pdf')]
        if pdfs:
            print(f"Found PDF(s) in current directory: {pdfs}")
            print(f"To convert the first PDF, run:")
            print(f"  python verify_conversion.py \"{pdfs[0]}\"")
        else:
            print("No PDF files found in the current directory.")
            print("Place your invoice PDFs here or launch the web dashboard using 'python app.py'.")
        print("=" * 70)
        return

    # Check input path
    input_path = os.path.abspath(args.input_pdf)
    if not os.path.exists(input_path):
        print(f"[-] Error: Input file '{args.input_pdf}' not found.")
        sys.exit(1)

    print(f"[+] Initializing SpatiaTable AI Engine for: '{os.path.basename(input_path)}'")
    
    try:
        converter = InvoiceLayoutConverter(input_path)
        meta = converter.get_pdf_metadata()
        print(f"[+] PDF has {meta['pages_count']} page(s).")

        # Determine output file path
        if not args.output_html:
            base, _ = os.path.splitext(input_path)
            args.output_html = f"{base}_converted.html"

        # Conversion procedure
        pages_to_convert = []
        if args.batch:
            pages_to_convert = list(range(1, meta["pages_count"] + 1))
            print(f"[+] Batch mode enabled. Processing all {meta['pages_count']} pages...")
        else:
            pages_to_convert = [args.page]

        # In unified output, we can merge pages or generate page-by-page.
        # For layout accuracy, let's generate the target html page.
        for page_num in pages_to_convert:
            print(f"[+] Processing Page {page_num} (Algorithm: {args.mode.upper()}, Theme: {args.theme})...")
            
            if args.mode == "grid":
                html_out = converter.convert_to_grid_html(
                    page_num=page_num,
                    row_tolerance=args.row_tol,
                    col_tolerance=args.col_tol,
                    word_gap=args.gap,
                    font_scale=args.scale,
                    border_style=args.theme
                )
            else:
                html_out = converter.convert_to_semantic_html(
                    page_num=page_num,
                    border_style=args.theme
                )

            # Determine distinct filename for each page in batch mode
            output_path = args.output_html
            if args.batch and len(pages_to_convert) > 1:
                base, ext = os.path.splitext(args.output_html)
                output_path = f"{base}_p{page_num}{ext}"

            # Write content
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(html_out)
                
            print(f"[OK] Completed. Output saved to: '{os.path.basename(output_path)}'")

        print("[+] Done! All requested conversions completed successfully.")

    except Exception as e:
        import traceback
        print(f"[-] Error during conversion: {str(e)}")
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
