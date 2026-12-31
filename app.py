import os
from flask import Flask, render_template, request, jsonify, send_file, make_response
from werkzeug.utils import secure_filename
from converter import InvoiceLayoutConverter

app = Flask(__name__)

# Configure upload folder inside workspace
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024 # 16MB max upload size

ALLOWED_EXTENSIONS = {'pdf'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/convert', methods=['POST'])
def convert_pdf():
    if 'file' not in request.files:
        return jsonify({"error": "No file part in the request"}), 400
        
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No file selected for uploading"}), 400
        
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        try:
            # Parse query/form parameters
            page_num = int(request.form.get('page_num', 1))
            mode = request.form.get('mode', 'grid')
            row_tolerance = float(request.form.get('row_tolerance', 4.0))
            col_tolerance = float(request.form.get('col_tolerance', 6.0))
            word_gap = float(request.form.get('word_gap', 10.0))
            font_scale = float(request.form.get('font_scale', 1.0))
            style_preset = request.form.get('style_preset', 'modern')
            
            # Initialize converter
            converter = InvoiceLayoutConverter(filepath)
            metadata = converter.get_pdf_metadata()
            pages_count = metadata["pages_count"]
            
            # Constrain page number
            if page_num > pages_count:
                page_num = pages_count
            elif page_num < 1:
                page_num = 1
                
            # Perform conversion
            if mode == 'grid':
                html_output = converter.convert_to_grid_html(
                    page_num=page_num,
                    row_tolerance=row_tolerance,
                    col_tolerance=col_tolerance,
                    word_gap=word_gap,
                    font_scale=font_scale,
                    border_style=style_preset
                )
            else: # semantic mode
                html_output = converter.convert_to_semantic_html(
                    page_num=page_num,
                    border_style=style_preset
                )
                
            return jsonify({
                "success": True,
                "filename": filename,
                "pages_count": pages_count,
                "current_page": page_num,
                "html": html_output
            })
            
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            print(error_details)
            return jsonify({"error": f"Conversion failed: {str(e)}"}), 500
            
    else:
        return jsonify({"error": "Allowed file types are PDF only"}), 400

@app.route('/export', methods=['POST'])
def export_html():
    try:
        html_content = request.form.get('html_content', '')
        filename = request.form.get('filename', 'invoice_table.html')
        
        if not filename.endswith('.html'):
            filename += '.html'
            
        # Ensure it has a safe filename
        filename = secure_filename(filename)
        
        response = make_response(html_content)
        response.headers["Content-Disposition"] = f"attachment; filename={filename}"
        response.headers["Content-type"] = "text/html"
        return response
    except Exception as e:
        return jsonify({"error": f"Export failed: {str(e)}"}), 500

if __name__ == '__main__':
    # Running locally on 5000
    app.run(host='127.0.0.1', port=5000, debug=True)
