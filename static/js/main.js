/* -------------------------------------------------------------
 * SpatiaTable AI - JavaScript Orchestrator
 * Controls file upload, parameters sliders, AJAX requests,
 * and live iframe previews.
 * ------------------------------------------------------------- */

document.addEventListener('DOMContentLoaded', () => {
    // State management
    let selectedFile = null;
    let pdfUrl = null;
    let generatedHtml = "";
    let currentPagesCount = 1;

    // DOM Elements
    const themeToggle = document.getElementById('theme-toggle');
    const uploadZone = document.getElementById('upload-zone');
    const pdfFileInput = document.getElementById('pdf-file-input');
    const fileStatus = document.getElementById('file-status');
    const selectedFileName = document.getElementById('selected-file-name');
    const selectedFileMeta = document.getElementById('selected-file-meta');
    const removeFileBtn = document.getElementById('remove-file-btn');
    const settingsGroup = document.getElementById('settings-group');
    const actionFooter = document.getElementById('action-footer');
    
    // Controls
    const pageSelect = document.getElementById('page-select');
    const prevPageBtn = document.getElementById('prev-page-btn');
    const nextPageBtn = document.getElementById('next-page-btn');
    const pageIndicator = document.getElementById('page-indicator');
    const stylePreset = document.getElementById('style-preset');
    const tuningSection = document.getElementById('tuning-section');
    const modeGrid = document.getElementById('mode-grid');
    const modeSemantic = document.getElementById('mode-semantic');
    
    // Sliders
    const rowTolerance = document.getElementById('row-tolerance');
    const colTolerance = document.getElementById('col-tolerance');
    const wordGap = document.getElementById('word-gap');
    const fontScale = document.getElementById('font-scale');
    
    // Slider badges
    const rowTolVal = document.getElementById('row-tol-val');
    const colTolVal = document.getElementById('col-tol-val');
    const wordGapVal = document.getElementById('word-gap-val');
    const fontScaleVal = document.getElementById('font-scale-val');
    
    // Action Buttons
    const convertBtn = document.getElementById('convert-btn');
    const convertSpinner = document.getElementById('convert-spinner');
    const convertBtnText = document.getElementById('convert-btn-text');
    
    // Workbench / Output
    const workbench = document.getElementById('workbench');
    const pdfPanel = document.getElementById('pdf-panel');
    const togglePdfBtn = document.getElementById('toggle-pdf-btn');
    const closePdfPanelBtn = document.getElementById('close-pdf-panel-btn');
    const openPdfExternal = document.getElementById('open-pdf-external');
    const pdfPreviewIframe = document.getElementById('pdf-preview-iframe');
    const pdfViewerContainer = document.getElementById('pdf-viewer-container');
    const htmlPreviewIframe = document.getElementById('html-preview-iframe');
    const htmlEmptyState = document.getElementById('html-empty-state');
    const loadingOverlay = document.getElementById('loading-overlay');
    const tabButtons = document.querySelectorAll('.tab-btn');
    const tabLive = document.getElementById('tab-live');
    const tabCode = document.getElementById('tab-code');
    const codeBlock = document.getElementById('code-block');
    const copyCodeBtn = document.getElementById('copy-code-btn');
    const openWindowBtn = document.getElementById('open-window-btn');
    const downloadBtn = document.getElementById('download-btn');
    const exportFilenameLbl = document.getElementById('export-filename-lbl');

    // Layout Toggle (Split View vs Full Width HTML)
    function setPdfPanelVisibility(show) {
        if (!workbench || !pdfPanel || !togglePdfBtn) return;
        if (show) {
            pdfPanel.classList.remove('hidden');
            workbench.classList.remove('single-panel');
            togglePdfBtn.classList.add('active');
            togglePdfBtn.innerHTML = '<i class="fa-solid fa-expand"></i> <span>Full Width</span>';
            togglePdfBtn.title = 'Switch to Full Width HTML View';
        } else {
            pdfPanel.classList.add('hidden');
            workbench.classList.add('single-panel');
            togglePdfBtn.classList.remove('active');
            togglePdfBtn.innerHTML = '<i class="fa-solid fa-table-columns"></i> <span>Split View</span>';
            togglePdfBtn.title = 'Switch to Split View (PDF + HTML)';
        }
    }

    if (togglePdfBtn) {
        togglePdfBtn.addEventListener('click', () => {
            const isCurrentlyHidden = pdfPanel.classList.contains('hidden');
            setPdfPanelVisibility(isCurrentlyHidden);
        });
    }

    if (closePdfPanelBtn) {
        closePdfPanelBtn.addEventListener('click', () => {
            setPdfPanelVisibility(false);
        });
    }

    // 1. Dark Mode / Theme Handling
    const savedTheme = localStorage.getItem('theme') || 'light';
    document.documentElement.setAttribute('data-theme', savedTheme);
    updateThemeIcon(savedTheme);

    themeToggle.addEventListener('click', () => {
        const currentTheme = document.documentElement.getAttribute('data-theme');
        const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', newTheme);
        localStorage.setItem('theme', newTheme);
        updateThemeIcon(newTheme);
    });

    function updateThemeIcon(theme) {
        const icon = themeToggle.querySelector('i');
        if (theme === 'dark') {
            icon.className = 'fa-solid fa-sun';
        } else {
            icon.className = 'fa-solid fa-moon';
        }
    }

    // 2. Drag & Drop File Upload Handlers
    uploadZone.addEventListener('click', () => pdfFileInput.click());

    uploadZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        uploadZone.classList.add('dragover');
    });

    uploadZone.addEventListener('dragleave', () => {
        uploadZone.classList.remove('dragover');
    });

    uploadZone.addEventListener('drop', (e) => {
        e.preventDefault();
        uploadZone.classList.remove('dragover');
        if (e.dataTransfer.files.length > 0) {
            handleFileSelection(e.dataTransfer.files[0]);
        }
    });

    pdfFileInput.addEventListener('change', (e) => {
        if (e.target.files.length > 0) {
            handleFileSelection(e.target.files[0]);
        }
    });

    function handleFileSelection(file) {
        if (file.type !== 'application/pdf' && !file.name.endsWith('.pdf')) {
            showToast('Invalid file format. Please upload a PDF file.', 'error');
            return;
        }

        selectedFile = file;
        selectedFileName.textContent = file.name;
        selectedFileMeta.textContent = `${(file.size / 1024 / 1024).toFixed(2)} MB`;
        
        // Show status card and remove upload drag box
        uploadZone.classList.add('hidden');
        fileStatus.classList.remove('hidden');
        
        // Render PDF in preview iframe
        if (pdfUrl) {
            URL.revokeObjectURL(pdfUrl);
        }
        pdfUrl = URL.createObjectURL(file);
        pdfPreviewIframe.src = pdfUrl;
        pdfPreviewIframe.classList.remove('hidden');
        if (openPdfExternal) {
            openPdfExternal.href = pdfUrl;
            openPdfExternal.classList.remove('hidden');
        }
        
        // Remove empty state from PDF pane
        const emptyState = pdfViewerContainer.querySelector('.empty-viewer-state');
        if (emptyState) emptyState.classList.add('hidden');

        // Reset page selectors
        pageSelect.value = 1;
        pageSelect.max = 1;
        currentPagesCount = 1;
        
        // Enable Controls Panel
        settingsGroup.classList.remove('disabled-control');
        
        // Auto convert
        runConversion();
    }

    removeFileBtn.addEventListener('click', () => {
        selectedFile = null;
        pdfFileInput.value = '';
        
        // Hide file status, restore upload zone
        fileStatus.classList.add('hidden');
        uploadZone.classList.remove('hidden');
        
        // Hide PDF preview and restore empty state
        pdfPreviewIframe.src = '';
        pdfPreviewIframe.classList.add('hidden');
        if (openPdfExternal) {
            openPdfExternal.href = '#';
            openPdfExternal.classList.add('hidden');
        }
        const emptyState = pdfViewerContainer.querySelector('.empty-viewer-state');
        if (emptyState) emptyState.classList.remove('hidden');
        
        // Hide HTML output
        htmlEmptyState.classList.remove('hidden');
        tabLive.classList.add('hidden');
        tabCode.classList.add('hidden');
        generatedHtml = "";
        
        // Disable settings & action panels
        settingsGroup.classList.add('disabled-control');
        actionFooter.classList.add('disabled-control');
        
        if (pdfUrl) {
            URL.revokeObjectURL(pdfUrl);
            pdfUrl = null;
        }
        
        showToast('File removed', 'info');
    });

    // 3. Slider Value Syncing
    function initSliderSync(slider, badge, unit = 'pt') {
        slider.addEventListener('input', (e) => {
            badge.textContent = `${parseFloat(e.target.value).toFixed(1)}${unit}`;
        });
    }

    initSliderSync(rowTolerance, rowTolVal, ' pt');
    initSliderSync(colTolerance, colTolVal, ' pt');
    initSliderSync(wordGap, wordGapVal, ' pt');
    initSliderSync(fontScale, fontScaleVal, 'x');

    // Toggle grid tuning parameters depending on mode
    function toggleTuningVisibility() {
        if (modeSemantic.checked) {
            tuningSection.classList.add('disabled-control');
        } else {
            tuningSection.classList.remove('disabled-control');
        }
    }

    modeGrid.addEventListener('change', toggleTuningVisibility);
    modeSemantic.addEventListener('change', toggleTuningVisibility);

    // 4. AJAX PDF Conversion Handling
    async function runConversion() {
        if (!selectedFile) return;

        // Show loadings
        loadingOverlay.classList.remove('hidden');
        convertSpinner.classList.remove('hidden');
        convertBtnText.innerHTML = '<i class="fa-solid fa-spinner spinner"></i> Converting...';
        convertBtn.disabled = true;

        const formData = new FormData();
        formData.append('file', selectedFile);
        formData.append('page_num', pageSelect.value);
        formData.append('mode', modeGrid.checked ? 'grid' : 'semantic');
        formData.append('row_tolerance', rowTolerance.value);
        formData.append('col_tolerance', colTolerance.value);
        formData.append('word_gap', wordGap.value);
        formData.append('font_scale', fontScale.value);
        formData.append('style_preset', stylePreset.value);

        try {
            const response = await fetch('/convert', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (!response.ok || data.error) {
                throw new Error(data.error || 'Server error occurred');
            }

            // Successfully received response
            generatedHtml = data.html;
            currentPagesCount = data.pages_count;
            
            // Sync page control bounds
            pageSelect.max = currentPagesCount;
            pageIndicator.textContent = `Page ${data.current_page}/${currentPagesCount}`;
            
            // Enable pagination controls
            prevPageBtn.disabled = data.current_page <= 1;
            nextPageBtn.disabled = data.current_page >= currentPagesCount;

            // Load iframe sandboxed HTML content
            const doc = htmlPreviewIframe.contentDocument || htmlPreviewIframe.contentWindow.document;
            doc.open();
            doc.write(generatedHtml);
            doc.close();

            // Set raw code in visual block
            codeBlock.textContent = generatedHtml;

            // Show preview panels
            htmlEmptyState.classList.add('hidden');
            
            // Switch tabs depending on active tab
            const activeTab = document.querySelector('.tab-btn.active').dataset.tab;
            if (activeTab === 'live') {
                tabLive.classList.remove('hidden');
                tabCode.classList.add('hidden');
            } else {
                tabLive.classList.add('hidden');
                tabCode.classList.remove('hidden');
            }

            // Update footer filename
            const cleanName = selectedFile.name.replace('.pdf', '') + '_layout.html';
            exportFilenameLbl.textContent = cleanName;
            actionFooter.classList.remove('disabled-control');

            showToast(`Converted Page ${data.current_page} successfully!`, 'success');

        } catch (err) {
            console.error(err);
            showToast(err.message, 'error');
            
            htmlEmptyState.classList.remove('hidden');
            tabLive.classList.add('hidden');
            tabCode.classList.add('hidden');
            actionFooter.classList.add('disabled-control');
        } finally {
            loadingOverlay.classList.add('hidden');
            convertSpinner.classList.add('hidden');
            convertBtnText.innerHTML = '<i class="fa-solid fa-bolt"></i> Extract Table Layout';
            convertBtn.disabled = false;
        }
    }

    convertBtn.addEventListener('click', runConversion);

    // 5. Pagination Handler Controls
    prevPageBtn.addEventListener('click', () => {
        let currentVal = parseInt(pageSelect.value);
        if (currentVal > 1) {
            pageSelect.value = currentVal - 1;
            runConversion();
        }
    });

    nextPageBtn.addEventListener('click', () => {
        let currentVal = parseInt(pageSelect.value);
        if (currentVal < currentPagesCount) {
            pageSelect.value = currentVal + 1;
            runConversion();
        }
    });

    pageSelect.addEventListener('change', () => {
        let val = parseInt(pageSelect.value);
        if (isNaN(val) || val < 1) {
            pageSelect.value = 1;
        } else if (val > currentPagesCount) {
            pageSelect.value = currentPagesCount;
        }
        runConversion();
    });

    // Run automatically when style or algorithm toggled
    stylePreset.addEventListener('change', runConversion);
    modeGrid.addEventListener('change', runConversion);
    modeSemantic.addEventListener('change', runConversion);

    // 6. Workbench Output Tab Switching
    tabButtons.forEach(btn => {
        btn.addEventListener('click', () => {
            tabButtons.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            
            const targetTab = btn.dataset.tab;
            if (targetTab === 'live') {
                tabLive.classList.remove('hidden');
                tabCode.classList.add('hidden');
            } else {
                tabLive.classList.add('hidden');
                tabCode.classList.remove('hidden');
            }
        });
    });

    // 7. Clipboard Copy Handler
    copyCodeBtn.addEventListener('click', () => {
        navigator.clipboard.writeText(generatedHtml)
            .then(() => {
                showToast('HTML code copied to clipboard!', 'success');
                const origText = copyCodeBtn.innerHTML;
                copyCodeBtn.innerHTML = '<i class="fa-solid fa-check"></i> Copied!';
                copyCodeBtn.disabled = true;
                setTimeout(() => {
                    copyCodeBtn.innerHTML = origText;
                    copyCodeBtn.disabled = false;
                }, 2000);
            })
            .catch(err => {
                showToast('Failed to copy text: ' + err, 'error');
            });
    });

    // 8. Open Fullscreen in New Tab
    openWindowBtn.addEventListener('click', () => {
        if (!generatedHtml) return;
        const newWin = window.open();
        newWin.document.open();
        newWin.document.write(generatedHtml);
        newWin.document.close();
    });

    // 9. Client-side Blob Download (High Performance)
    downloadBtn.addEventListener('click', () => {
        if (!generatedHtml) return;
        
        const blob = new Blob([generatedHtml], { type: 'text/html;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        
        const filename = exportFilenameLbl.textContent;
        link.href = url;
        link.setAttribute('download', filename);
        document.body.appendChild(link);
        
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
        
        showToast('HTML Table exported successfully!', 'success');
    });

    // Helper: Toast Notifications
    function showToast(message, type = 'info') {
        const container = document.getElementById('toast-container');
        const toast = document.createElement('div');
        toast.className = `toast ${type}`;
        
        let iconClass = 'fa-solid fa-info-circle';
        if (type === 'success') iconClass = 'fa-solid fa-circle-check';
        if (type === 'error') iconClass = 'fa-solid fa-triangle-exclamation';
        if (type === 'warning') iconClass = 'fa-solid fa-circle-exclamation';
        
        toast.innerHTML = `
            <i class="${iconClass}"></i>
            <span>${message}</span>
        `;
        
        container.appendChild(toast);
        
        // Remove toast after 4s
        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(20px)';
            toast.style.transition = 'all 0.5s ease';
            setTimeout(() => {
                container.removeChild(toast);
            }, 500);
        }, 4000);
    }
});
