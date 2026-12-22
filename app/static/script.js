/* =====================================================================
   CintaMamaAI - script.js (satu berkas untuk semua halaman)
   1. Bersama: tema terang/gelap, sidebar, toast
   2. initChatPage()   -> halaman chat  (<body data-page="chat">)
   3. initUploadPage() -> halaman Knowledge Base (<body data-page="upload">)
   ===================================================================== */


// State tema (disimpan di localStorage agar sama di semua halaman)
let currentTheme = localStorage.getItem('cm_theme') || 'dark';

// Elemen bersama
const htmlEl = document.documentElement;
const sidebar = document.getElementById('sidebar');
const sidebarOverlay = document.getElementById('sidebarOverlay');
const btnToggleSidebar = document.getElementById('btnToggleSidebar');
const btnThemeToggle = document.getElementById('btnThemeToggle');
const themeIconContainer = document.getElementById('themeIconContainer');
const cmToast = document.getElementById('cmToast');

// Toast Helper
function showToast(msg) {
    if (!cmToast) return;
    cmToast.textContent = msg;
    cmToast.classList.add('show');
    setTimeout(() => {
        cmToast.classList.remove('show');
    }, 2200);
}

// Inline SVGs for Theme
const sunSvg = `
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="5"></circle>
        <line x1="12" y1="1" x2="12" y2="3"></line>
        <line x1="12" y1="21" x2="12" y2="23"></line>
        <line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line>
        <line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line>
        <line x1="1" y1="12" x2="3" y2="12"></line>
        <line x1="21" y1="12" x2="23" y2="12"></line>
        <line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line>
        <line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line>
    </svg>
`;
const moonSvg = `
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
    </svg>
`;

// Theme Toggle Functions
function applyTheme(theme) {
    currentTheme = theme;
    htmlEl.setAttribute('data-theme', theme);
    localStorage.setItem('cm_theme', theme);
    if (themeIconContainer) {
        themeIconContainer.innerHTML = theme === 'dark' ? sunSvg : moonSvg;
    }
}

// Apply Initial Theme
applyTheme(currentTheme);

if (btnThemeToggle) {
    btnThemeToggle.addEventListener('click', () => {
        applyTheme(currentTheme === 'dark' ? 'light' : 'dark');
    });
}

// Sidebar Toggle
if (btnToggleSidebar && sidebar) {
    btnToggleSidebar.addEventListener('click', () => {
        if (window.innerWidth <= 768) {
            sidebar.classList.toggle('mobile-open');
            sidebarOverlay.classList.toggle('active');
        } else {
            sidebar.classList.toggle('collapsed');
        }
    });
}

if (sidebarOverlay && sidebar) {
    sidebarOverlay.addEventListener('click', () => {
        sidebar.classList.remove('mobile-open');
        sidebarOverlay.classList.remove('active');
    });
}

/* =====================================================================
   HALAMAN CHAT (app/templates/index.html)
   ===================================================================== */
function initChatPage() {
    // State
    let chatSessions = JSON.parse(localStorage.getItem('cm_chat_sessions') || '[]');
    let currentSessionId = null;
    let isGenerating = false;

    // Elements
    const btnNewChat = document.getElementById('btnNewChat');
    const historyList = document.getElementById('historyList');
    const historyEmptyState = document.getElementById('historyEmptyState');

    const chatScrollArea = document.getElementById('chatScrollArea');
    const heroWelcome = document.getElementById('heroWelcome');
    const messagesList = document.getElementById('messagesList');
    const promptInput = document.getElementById('promptInput');
    const btnSend = document.getElementById('btnSend');

    const activeModelLabel = document.getElementById('activeModelLabel');

    // Mode jawaban: 'rag' (knowledge base) atau 'llm' (chatbot langsung). Disimpan di localStorage.
    let answerMode = localStorage.getItem('cintamama_mode') === 'llm' ? 'llm' : 'rag';
    const modeButtons = document.querySelectorAll('#modeToggle .mode-btn');
    function applyModeUi() {
        modeButtons.forEach(btn => btn.classList.toggle('active', btn.dataset.mode === answerMode));
    }
    modeButtons.forEach(btn => btn.addEventListener('click', () => {
        answerMode = btn.dataset.mode;
        localStorage.setItem('cintamama_mode', answerMode);
        applyModeUi();
    }));
    applyModeUi();
    const dropdownModelName = document.getElementById('dropdownModelName');
    const btnModelDropdown = document.getElementById('btnModelDropdown');
    const modelDropdownMenu = document.getElementById('modelDropdownMenu');

    // Inspector DOM Elements
    const workspaceBody = document.getElementById('workspaceBody');
    const btnToggleInspector = document.getElementById('btnToggleInspector');
    const inspectorPane = document.getElementById('inspectorPane');
    const btnCloseInspector = document.getElementById('btnCloseInspector');
    const btnClearInspector = document.getElementById('btnClearInspector');
    const btnCopyCurl = document.getElementById('btnCopyCurl');

    const reqBodyJson = document.getElementById('reqBodyJson');
    const resStatusBadge = document.getElementById('resStatusBadge');
    const resProtocolStatus = document.getElementById('resProtocolStatus');
    const resLatency = document.getElementById('resLatency');
    const resHeaderModel = document.getElementById('resHeaderModel');
    const resSpeed = document.getElementById('resSpeed');
    const resTokens = document.getElementById('resTokens');
    const apiStreamBlock = document.getElementById('apiStreamBlock');
    const streamCounter = document.getElementById('streamCounter');
    const curlCommand = document.getElementById('curlCommand');


    // Toggle Inspector Split View
    btnToggleInspector.addEventListener('click', () => {
        const isOpen = workspaceBody.classList.toggle('inspector-open');
        btnToggleInspector.classList.toggle('active', isOpen);
        localStorage.setItem('cm_inspector_open', isOpen);
    });

    btnCloseInspector.addEventListener('click', () => {
        workspaceBody.classList.remove('inspector-open');
        btnToggleInspector.classList.remove('active');
        localStorage.setItem('cm_inspector_open', 'false');
    });

    btnClearInspector.addEventListener('click', () => {
        apiStreamBlock.innerHTML = `
            <div class="stream-line">
                <span class="stream-line-num">0</span>
                <span class="stream-line-content line-placeholder">// Log streaming dibersihkan.</span>
            </div>
        `;
        streamCounter.textContent = '0 token';
        resStatusBadge.className = 'badge-status status-idle';
        resStatusBadge.textContent = 'IDLE';
        resProtocolStatus.textContent = 'HTTP/1.1 --- (Waiting)';
        resLatency.textContent = '0.0ms';
        resSpeed.textContent = '0 t/s';
        resTokens.textContent = '0 tok';
    });

    btnCopyCurl.addEventListener('click', () => {
        navigator.clipboard.writeText(curlCommand.textContent).then(() => {
            showToast("Perintah cURL disalin ke clipboard!");
        });
    });

    // Restore Inspector state from localStorage if open
    if (localStorage.getItem('cm_inspector_open') === 'true') {
        workspaceBody.classList.add('inspector-open');
        btnToggleInspector.classList.add('active');
    }

    function appendStreamLine(lineNum, rawJsonString, isDone = false, isError = false) {
        const lineEl = document.createElement('div');
        lineEl.className = 'stream-line';

        let contentHtml = '';
        if (isDone) {
            contentHtml = `<span class="stream-done-line">${escapeHtml(rawJsonString)}</span>`;
        } else if (isError) {
            contentHtml = `<span class="stream-error-line">${escapeHtml(rawJsonString)}</span>`;
        } else {
            contentHtml = `<span class="stream-token-line">${escapeHtml(rawJsonString)}</span>`;
        }

        lineEl.innerHTML = `
            <span class="stream-line-num">${lineNum}</span>
            <span class="stream-line-content">${contentHtml}</span>
        `;
        apiStreamBlock.appendChild(lineEl);
        apiStreamBlock.scrollTop = apiStreamBlock.scrollHeight;
    }


    // Fetch Health / Active Model on load
    fetch('/health')
        .then(res => res.json())
        .then(data => {
            if (data.model) {
                activeModelLabel.textContent = data.model;
                dropdownModelName.textContent = data.model;
            }
        })
        .catch(() => {});

    // Render Initial History
    renderHistoryList();


    // Model Dropdown inside Input Box
    btnModelDropdown.addEventListener('click', (e) => {
        e.stopPropagation();
        modelDropdownMenu.classList.toggle('show');
    });

    document.addEventListener('click', () => {
        modelDropdownMenu.classList.remove('show');
    });


    let currentAbortController = null;
    let activeBodyEl = null;

    const sendIconSvg = `
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
            <line x1="12" y1="19" x2="12" y2="5"></line>
            <polyline points="5 12 12 5 19 12"></polyline>
        </svg>
    `;

    const stopIconSvg = `
        <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
            <rect x="5" y="5" width="14" height="14" rx="2.5"></rect>
        </svg>
    `;

    function stopGeneration() {
        if (currentAbortController) {
            currentAbortController.abort();
            currentAbortController = null;
        }
        if (activeBodyEl) {
            const parent = activeBodyEl.parentElement;
            if (parent) {
                const cursor = parent.querySelector('.cursor-blink');
                if (cursor) cursor.remove();
            }
            activeBodyEl = null;
        }
        isGenerating = false;
        btnSend.innerHTML = sendIconSvg;
        btnSend.title = "Kirim Pesan";
        btnSend.disabled = !promptInput.value.trim();
        promptInput.disabled = false;
        promptInput.focus();

        resStatusBadge.className = 'badge-status status-idle';
        resStatusBadge.textContent = 'STOPPED';
    }

    // Input textarea auto-resize & submit on enter
    promptInput.addEventListener('input', () => {
        promptInput.style.height = 'auto';
        const maxHeight = window.innerWidth <= 768 ? 100 : 160;
        promptInput.style.height = Math.min(promptInput.scrollHeight, maxHeight) + 'px';
        if (!isGenerating) {
            btnSend.disabled = !promptInput.value.trim();
        }
    });

    // Ensure input and newest messages are visible when virtual keyboard opens on mobile
    promptInput.addEventListener('focus', () => {
        if (window.innerWidth <= 768) {
            setTimeout(() => {
                chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
                promptInput.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            }, 300);
        }
    });

    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', () => {
            if (window.innerWidth <= 768) {
                chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
            }
        });
    }

    promptInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            if (!isGenerating && promptInput.value.trim()) {
                handleSendMessage();
            }
        }
    });

    btnSend.addEventListener('click', () => {
        if (isGenerating) {
            stopGeneration();
        } else {
            handleSendMessage();
        }
    });

    // Suggestion Cards click
    document.querySelectorAll('.suggestion-card').forEach(card => {
        card.addEventListener('click', () => {
            if (isGenerating) {
                stopGeneration();
            }
            const prompt = card.getAttribute('data-prompt');
            if (prompt) {
                promptInput.value = prompt;
                promptInput.dispatchEvent(new Event('input'));
                handleSendMessage();
            }
        });
    });

    // New Chat
    btnNewChat.addEventListener('click', () => {
        stopGeneration();
        currentSessionId = null;
        messagesList.innerHTML = '';
        heroWelcome.style.display = 'flex';
        promptInput.value = '';
        promptInput.style.height = 'auto';
        promptInput.disabled = false;
        btnSend.innerHTML = sendIconSvg;
        btnSend.disabled = true;
        renderHistoryList();
        promptInput.focus();
        if (window.innerWidth <= 768) {
            sidebar.classList.remove('mobile-open');
            sidebarOverlay.classList.remove('active');
        }
    });

    // Send Message Handler
    async function handleSendMessage() {
        const text = promptInput.value.trim();
        if (!text || isGenerating) return;

        isGenerating = true;
        btnSend.innerHTML = stopIconSvg;
        btnSend.title = "Hentikan Jawaban (Stop)";
        btnSend.disabled = false;
        promptInput.value = '';
        promptInput.style.height = 'auto';

        // Hide hero welcome
        heroWelcome.style.display = 'none';

        // Update Outgoing Request Box in Inspector
        const currentSelectedModel = activeModelLabel.textContent.trim() || 'llama3.2:3b';
        resHeaderModel.textContent = currentSelectedModel;
        const payloadObject = {
            model: currentSelectedModel,
            prompt: text,
            mode: answerMode,
            stream: true
        };
        reqBodyJson.textContent = JSON.stringify(payloadObject, null, 2);

        // Update cURL Box in Inspector
        curlCommand.textContent = `curl -N -X POST http://localhost:8000/generate/stream \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify({ prompt: text, mode: answerMode })}'`;

        // Reset Stream Telemetry in Inspector
        apiStreamBlock.innerHTML = '';
        streamCounter.textContent = '0 token';
        resStatusBadge.className = 'badge-status status-pending';
        resStatusBadge.textContent = 'CONNECTING';
        resProtocolStatus.textContent = 'HTTP/1.1 200 OK (Content-Type: application/x-ndjson)';
        resLatency.textContent = '...';
        resSpeed.textContent = '...';
        resTokens.textContent = '...';

        const startTime = performance.now();
        let lineIndex = 0;

        // Initialize or retrieve session
        if (!currentSessionId) {
            currentSessionId = 'session_' + Date.now();
            const newSession = {
                id: currentSessionId,
                title: text.length > 30 ? text.substring(0, 30) + '...' : text,
                timestamp: new Date().toISOString(),
                messages: []
            };
            chatSessions.unshift(newSession);
        }

        // Append User Bubble
        appendUserMessage(text);
        saveMessageToCurrentSession('user', text);

        // Append Streaming AI Bubble
        const { bubbleEl, bodyEl } = appendAiMessage();
        activeBodyEl = bodyEl;

        currentAbortController = new AbortController();
        let fullResponseText = '';

        try {
            const response = await fetch('/generate/stream', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ prompt: text, mode: answerMode }),
                signal: currentAbortController.signal
            });

            const ttfb = (performance.now() - startTime).toFixed(1);
            resLatency.textContent = `${ttfb}ms TTFB`;

            if (!response.ok) {
                resStatusBadge.className = 'badge-status status-error';
                resStatusBadge.textContent = `${response.status} ERROR`;
                resProtocolStatus.textContent = `HTTP/1.1 ${response.status} ${response.statusText}`;
                throw new Error(`HTTP error ${response.status}`);
            }

            resStatusBadge.className = 'badge-status status-200';
            resStatusBadge.textContent = 'STREAMING';

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop();

                for (const line of lines) {
                    if (!line.trim()) continue;
                    lineIndex++;
                    streamCounter.textContent = `${lineIndex} token`;

                    try {
                        const data = JSON.parse(line);
                        if (data.error) {
                            throw new Error(data.error);
                        }
                        if (data.model) {
                            resHeaderModel.textContent = data.model;
                        }
                        if (data.response) {
                            fullResponseText += data.response;
                            bodyEl.textContent = fullResponseText;
                            chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
                            appendStreamLine(lineIndex, line, false, false);
                        }
                        if (data.done) {
                            const totalMs = (performance.now() - startTime).toFixed(1);
                            resLatency.textContent = `${totalMs}ms Total`;
                            resStatusBadge.className = 'badge-status status-200';
                            resStatusBadge.textContent = '200 DONE';

                            if (data.eval_count && data.eval_duration) {
                                const speed = (data.eval_count / (data.eval_duration / 1e9)).toFixed(1);
                                resSpeed.textContent = `${speed} t/s`;
                                resTokens.textContent = `${data.eval_count} tok`;
                            }
                            appendStreamLine(lineIndex, line, true, false);
                        }
                    } catch (parseErr) {
                        if (parseErr.message && parseErr.message.includes('Ollama error')) {
                            throw parseErr;
                        }
                    }
                }
            }

            // Finalize Markdown Rendering
            finalizeAiMessage(bodyEl, fullResponseText);
            saveMessageToCurrentSession('assistant', fullResponseText);

        } catch (err) {
            if (err.name === 'AbortError') {
                // Aborted cleanly by user
                if (fullResponseText) {
                    finalizeAiMessage(bodyEl, fullResponseText);
                    saveMessageToCurrentSession('assistant', fullResponseText);
                } else {
                    const parent = bodyEl.parentElement;
                    if (parent) {
                        const cursor = parent.querySelector('.cursor-blink');
                        if (cursor) cursor.remove();
                    }
                    bodyEl.innerHTML = `<span style="color:var(--text-muted); font-style:italic;">[Generasi dihentikan]</span>`;
                }
                resStatusBadge.className = 'badge-status status-idle';
                resStatusBadge.textContent = 'ABORTED';
                appendStreamLine(lineIndex + 1, '{"status": "Generasi dihentikan oleh pengguna"}', true, false);
            } else {
                resStatusBadge.className = 'badge-status status-error';
                resStatusBadge.textContent = 'ERROR';
                resProtocolStatus.textContent = 'HTTP/1.1 Connection Failed';
                appendStreamLine(lineIndex + 1, JSON.stringify({ error: err.message }), false, true);
                bodyEl.innerHTML = `<span style="color:#ea4335;">[ERROR] Gagal memproses: ${escapeHtml(err.message)}</span>`;
            }
        } finally {
            currentAbortController = null;
            activeBodyEl = null;
            isGenerating = false;
            btnSend.innerHTML = sendIconSvg;
            btnSend.title = "Kirim Pesan";
            btnSend.disabled = !promptInput.value.trim();
            promptInput.disabled = false;
            promptInput.focus();
            renderHistoryList();
        }
    }

    function appendUserMessage(text) {
        const row = document.createElement('div');
        row.className = 'message-row user-row';
        row.innerHTML = `
            <div class="bubble bubble-user">
                <div class="message-meta-header">
                    <span>Anda</span>
                    <span>${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                </div>
                <div class="message-body">${escapeHtml(text)}</div>
            </div>
            <div class="avatar-wrap user-avatar">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                    <circle cx="12" cy="7" r="4"></circle>
                </svg>
            </div>
        `;
        messagesList.appendChild(row);
        chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
    }

    function appendAiMessage() {
        const row = document.createElement('div');
        row.className = 'message-row ai-row';
        row.innerHTML = `
            <div class="avatar-wrap ai-avatar">
                <svg class="cm-logo-svg" width="30" height="30" viewBox="0 0 44 44" fill="none">
                    <rect width="44" height="44" rx="8" fill="#103529"/>
                    <path d="M15 14C11.5 17 9.5 21 9.5 25.5C9.5 32.5 15 36 22 36C26.5 36 30.5 33.5 33 29.5" stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round"/>
                    <path d="M18 27V17L23 23.5L28 17V27" stroke="#22C063" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
                    <circle cx="34" cy="13" r="3.2" fill="#22C063"/>
                </svg>
            </div>
            <div class="bubble bubble-ai">
                <div class="message-meta-header">
                    <span>CintaMama AI</span>
                    <span>${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                </div>
                <div class="message-body"><span class="body-text"></span><span class="cursor-blink"></span></div>
            </div>
        `;
        messagesList.appendChild(row);
        chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
        const bubbleEl = row.querySelector('.bubble-ai');
        const bodyEl = row.querySelector('.body-text');
        return { bubbleEl, bodyEl };
    }

    function finalizeAiMessage(bodyEl, text) {
        const parent = bodyEl.parentElement;
        const cursor = parent.querySelector('.cursor-blink');
        if (cursor) cursor.remove();

        if (window.marked && text) {
            try {
                bodyEl.innerHTML = marked.parse(text);

                // Syntax highlight & copy buttons
                bodyEl.querySelectorAll('pre code').forEach((block) => {
                    if (window.hljs) hljs.highlightElement(block);
                    const pre = block.parentElement;

                    let lang = 'CODE';
                    const match = block.className.match(/language-(\w+)/);
                    if (match) lang = match[1].toUpperCase();

                    const headerBar = document.createElement('div');
                    headerBar.className = 'code-header-bar';
                    headerBar.innerHTML = `
                        <span>${lang}</span>
                        <button class="btn-copy-code" title="Salin kode">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                            </svg>
                            <span>Salin</span>
                        </button>
                    `;

                    const copyBtn = headerBar.querySelector('.btn-copy-code');
                    copyBtn.addEventListener('click', () => {
                        navigator.clipboard.writeText(block.innerText).then(() => {
                            copyBtn.innerHTML = `
                                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#25d366" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                                    <polyline points="20 6 9 17 4 12"></polyline>
                                </svg>
                                <span>Tersalin</span>
                            `;
                            setTimeout(() => {
                                copyBtn.innerHTML = `
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                                    </svg>
                                    <span>Salin</span>
                                `;
                            }, 2000);
                        });
                    });

                    pre.insertBefore(headerBar, block);
                });
            } catch (e) {
                bodyEl.textContent = text;
            }
        } else {
            bodyEl.textContent = text;
        }
        chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
    }

    // Local Storage Session Management
    function saveMessageToCurrentSession(role, text) {
        if (!currentSessionId) return;
        const session = chatSessions.find(s => s.id === currentSessionId);
        if (session) {
            session.messages.push({
                role: role,
                text: text,
                timestamp: new Date().toISOString()
            });
            localStorage.setItem('cm_chat_sessions', JSON.stringify(chatSessions));
        }
    }

    function renderHistoryList() {
        historyList.innerHTML = '';
        if (!chatSessions || chatSessions.length === 0) {
            historyList.appendChild(historyEmptyState);
            return;
        }

        chatSessions.forEach(session => {
            const item = document.createElement('div');
            item.className = 'history-item' + (session.id === currentSessionId ? ' active' : '');
            item.innerHTML = `
                <div class="history-title-wrap">
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>
                    </svg>
                    <span class="history-title-text">${escapeHtml(session.title)}</span>
                </div>
                <button class="btn-delete-history" title="Hapus sesi">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polyline points="3 6 5 6 21 6"></polyline>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                    </svg>
                </button>
            `;

            // Load session
            item.addEventListener('click', (e) => {
                if (e.target.closest('.btn-delete-history')) return;
                loadSession(session.id);
            });

            // Delete session
            const delBtn = item.querySelector('.btn-delete-history');
            delBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                chatSessions = chatSessions.filter(s => s.id !== session.id);
                localStorage.setItem('cm_chat_sessions', JSON.stringify(chatSessions));
                if (currentSessionId === session.id) {
                    btnNewChat.click();
                } else {
                    renderHistoryList();
                }
            });

            historyList.appendChild(item);
        });
    }

    function loadSession(sessionId) {
        stopGeneration();
        const session = chatSessions.find(s => s.id === sessionId);
        if (!session) return;

        currentSessionId = sessionId;
        messagesList.innerHTML = '';
        heroWelcome.style.display = session.messages.length ? 'none' : 'flex';

        session.messages.forEach(msg => {
            if (msg.role === 'user') {
                appendUserMessage(msg.text);
            } else {
                const { bodyEl } = appendAiMessage();
                finalizeAiMessage(bodyEl, msg.text);
            }
        });

        renderHistoryList();
        if (window.innerWidth <= 768) {
            sidebar.classList.remove('mobile-open');
            sidebarOverlay.classList.remove('active');
        }
    }

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }
}

/* =====================================================================
   HALAMAN KNOWLEDGE BASE (app/templates/upload.html)
   Form tetap bekerja tanpa JavaScript; bagian ini hanya mempercantik:
   nama berkas terpilih, efek drag & drop, dan status "Memproses...".
   ===================================================================== */
function initUploadPage() {
    const form = document.getElementById('uploadForm');
    const fileInput = document.getElementById('fileInput');
    const dropzone = document.getElementById('dropzone');
    const dropzoneTitle = document.getElementById('dropzoneTitle');
    const btnUpload = document.getElementById('btnUpload');
    const btnUploadLabel = document.getElementById('btnUploadLabel');
    if (!form || !fileInput || !dropzone) return;

    const defaultTitle = dropzoneTitle.textContent;

    function showSelectedFile() {
        const file = fileInput.files && fileInput.files[0];
        if (file) {
            const sizeKb = Math.max(1, Math.round(file.size / 1024));
            dropzoneTitle.textContent = `${file.name} (${sizeKb} KB)`;
            dropzone.classList.add('has-file');
        } else {
            dropzoneTitle.textContent = defaultTitle;
            dropzone.classList.remove('has-file');
        }
    }

    fileInput.addEventListener('change', showSelectedFile);

    ['dragenter', 'dragover'].forEach((evt) => {
        dropzone.addEventListener(evt, () => dropzone.classList.add('dragover'));
    });
    ['dragleave', 'drop'].forEach((evt) => {
        dropzone.addEventListener(evt, () => dropzone.classList.remove('dragover'));
    });

    form.addEventListener('submit', () => {
        // Tombol saja yang dinonaktifkan; input file harus tetap aktif agar ikut terkirim.
        btnUpload.disabled = true;
        btnUpload.classList.add('is-loading');
        btnUploadLabel.textContent = 'Memproses...';
    });

    async function requestKnowledgeBase(url, options) {
        const response = await fetch(url, options);
        let result = {};
        try {
            result = await response.json();
        } catch (_error) {
            // Use the HTTP status when the server does not return JSON.
        }
        if (!response.ok) {
            throw new Error(result.detail || `Permintaan gagal (HTTP ${response.status}).`);
        }
        return result;
    }

    function reloadAfterKnowledgeBaseChange(message) {
        showToast(message);
        window.setTimeout(() => window.location.reload(), 1500);
    }

    const createForm = document.getElementById('createMaterialForm');
    const createButton = document.getElementById('btnCreateMaterial');
    if (createForm && createButton) {
        createForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            const formData = new FormData(createForm);
            createButton.disabled = true;
            createButton.textContent = 'Menyimpan dan mengindeks...';
            try {
                await requestKnowledgeBase('/documents/content', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        filename: formData.get('filename'),
                        content: formData.get('content'),
                    }),
                });
                reloadAfterKnowledgeBaseChange('Materi berhasil ditambahkan dan diindeks.');
            } catch (error) {
                showToast(error.message);
                createButton.disabled = false;
                createButton.textContent = 'Tambah Materi';
            }
        });
    }

    const editorDialog = document.getElementById('kbEditorDialog');
    const editorForm = document.getElementById('kbEditorForm');
    const editorContent = document.getElementById('kbEditorContent');
    const editorFilename = document.getElementById('kbEditorFilename');
    const saveButton = document.getElementById('btnSaveMaterial');
    let activeDocumentPath = '';

    document.querySelectorAll('[data-kb-edit]').forEach((button) => {
        button.addEventListener('click', async () => {
            const path = button.dataset.path;
            button.disabled = true;
            try {
                const payload = await requestKnowledgeBase(
                    `/documents/content?path=${encodeURIComponent(path)}`
                );
                activeDocumentPath = payload.path;
                editorFilename.textContent = payload.path;
                editorContent.value = payload.content;
                editorDialog.showModal();
            } catch (error) {
                showToast(error.message);
            } finally {
                button.disabled = false;
            }
        });
    });

    const closeEditorButton = document.getElementById('btnCloseEditor');
    if (closeEditorButton && editorDialog) {
        closeEditorButton.addEventListener('click', () => editorDialog.close());
    }

    if (editorForm && editorDialog && saveButton) {
        editorForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            saveButton.disabled = true;
            saveButton.textContent = 'Menyimpan dan mengindeks...';
            try {
                await requestKnowledgeBase(
                    `/documents/content?path=${encodeURIComponent(activeDocumentPath)}`,
                    {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ content: editorContent.value }),
                    }
                );
                editorDialog.close();
                reloadAfterKnowledgeBaseChange('Materi berhasil diperbarui dan diindeks.');
            } catch (error) {
                showToast(error.message);
            } finally {
                saveButton.disabled = false;
                saveButton.textContent = 'Simpan Perubahan';
            }
        });
    }

    document.querySelectorAll('[data-kb-delete]').forEach((button) => {
        button.addEventListener('click', async () => {
            const path = button.dataset.path;
            if (!window.confirm(`Hapus "${path}" dari Knowledge Base dan indeks RAG?`)) return;
            button.disabled = true;
            try {
                await requestKnowledgeBase(
                    `/documents/content?path=${encodeURIComponent(path)}`,
                    { method: 'DELETE' }
                );
                reloadAfterKnowledgeBaseChange('Dokumen dan chunk indeks berhasil dihapus.');
            } catch (error) {
                showToast(error.message);
                button.disabled = false;
            }
        });
    });

    document.querySelectorAll('[data-kb-replace]').forEach((input) => {
        input.addEventListener('change', async () => {
            const file = input.files && input.files[0];
            if (!file) return;
            const path = input.dataset.path;
            if (!window.confirm(`Ganti "${path}" dengan berkas yang dipilih?`)) {
                input.value = '';
                return;
            }

            input.disabled = true;
            const formData = new FormData();
            formData.append('file', file);
            try {
                await requestKnowledgeBase(
                    `/documents/file?path=${encodeURIComponent(path)}`,
                    { method: 'PUT', body: formData }
                );
                reloadAfterKnowledgeBaseChange('Berkas berhasil diganti dan diindeks.');
            } catch (error) {
                showToast(error.message);
                input.value = '';
                input.disabled = false;
            }
        });
    });
}

/* Jalankan hanya script milik halaman yang sedang dibuka */
const currentPage = document.body.dataset.page;
if (currentPage === 'chat') initChatPage();
if (currentPage === 'upload') initUploadPage();
