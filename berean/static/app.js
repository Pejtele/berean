// Berean Web UI — Bible Evidence & Research Analysis Network

let currentLang = 'pl';  // Default language
let lastLookupRef = '';   // Last parallel lookup reference
let lastLookupData = null; // Last parallel lookup result data

// === Chat Conversation State ===
let currentConversationId = null;   // Active conversation ID (null = will create new)
let chatTurnsRemaining = 5;         // Turns left in current conversation
const MAX_CHAT_TURNS = 5;

// === Workspace State ===
let activeWorkspaceId = 1;

// === Reader State ===
let readerBook = null;
let readerChapter = null;
let readerTotalChapters = null;
let booksData = [];       // cached from /api/books
let pendingVerseHighlight = null;  // {verse, expandDivergence} set by citation clicks

// === Search ===

document.getElementById('search-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const ref = document.getElementById('search').value.trim();
    if (!ref) return;
    await doLookup(ref);
});

async function doLookup(reference) {
    showLoading(true);
    hideError();
    document.getElementById('results').style.display = 'none';

    try {
        const response = await fetch(`/api/lookup/${encodeURIComponent(reference)}?lang=${currentLang}`);
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Lookup failed');
        }
        const data = await response.json();
        lastLookupRef = reference;
        lastLookupData = data;
        renderResults(data);
        document.getElementById('results').style.display = 'block';

        // Fire discovery for this verse lookup
        if (data.mt && data.mt.reference) {
            const ref = data.mt.reference;
            fireDiscovery('verse_lookup', {book: ref.book || '', chapter: ref.chapter || 0, verse: ref.verse || 0});
        }
    } catch (err) {
        showError(err.message);
    } finally {
        showLoading(false);
    }
}

// === Render Functions ===

function renderResults(data) {
    renderMT(data.mt);
    renderLXX(data.lxx, data.unmapped_note);
    renderTranslations(data.translations || []);
    renderDivergence(data.divergence);
}

function renderMT(mt) {
    const panel = document.getElementById('mt-panel');
    if (!mt) { panel.style.display = 'none'; return; }
    panel.style.display = 'block';

    document.getElementById('mt-hebrew').textContent = mt.hebrew || '';
    document.getElementById('mt-transliteration').textContent = mt.transliteration || '';

    const tbody = document.querySelector('#mt-words tbody');
    tbody.innerHTML = '';
    (mt.words || []).forEach(w => {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td dir="rtl">${escapeHtml(w.hebrew || '')}</td><td>${escapeHtml(w.strongs || '')}</td><td>${escapeHtml(w.morph || '')}</td><td>${escapeHtml(w.gloss || '')}</td>`;
        tbody.appendChild(tr);
    });
}

function renderLXX(lxx, unmappedNote) {
    const panel = document.getElementById('lxx-panel');
    const unmappedPanel = document.getElementById('unmapped-panel');

    if (!lxx) {
        panel.style.display = 'none';
        unmappedPanel.style.display = 'block';
        document.getElementById('unmapped-note').textContent = unmappedNote || 'No LXX mapping available for this verse.';
        return;
    }

    unmappedPanel.style.display = 'none';
    panel.style.display = 'block';

    document.getElementById('lxx-greek').textContent = lxx.greek || '';
    document.getElementById('lxx-transliteration').textContent = lxx.transliteration || '';

    const badge = document.getElementById('lxx-confidence');
    badge.textContent = lxx.confidence || '';
    badge.className = 'confidence-badge confidence-' + (lxx.confidence || 'unknown');

    const tbody = document.querySelector('#lxx-words tbody');
    tbody.innerHTML = '';
    (lxx.words || []).forEach(w => {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td>${escapeHtml(w.greek || '')}</td><td>${escapeHtml(w.strongs || '')}</td><td>${escapeHtml(w.morph || '')}</td><td>${escapeHtml(w.gloss || '')}</td>`;
        tbody.appendChild(tr);
    });
}

function renderTranslations(translations) {
    const container = document.getElementById('translations-list');
    container.innerHTML = '';
    if (translations.length === 0) {
        const div = document.createElement('div');
        div.className = 'translation-entry';
        div.style.color = '#888';
        div.style.fontStyle = 'italic';
        div.textContent = 'No translations available for this reference.';
        container.appendChild(div);
        return;
    }
    translations.forEach(t => {
        const div = document.createElement('div');
        div.className = 'translation-entry';
        div.innerHTML = `<strong>${escapeHtml(t.id)}</strong> <span class="translation-lang">(${escapeHtml(t.language)})</span>: ${escapeHtml(t.text)}`;
        container.appendChild(div);
    });
}

function renderDivergence(div) {
    const panel = document.getElementById('divergence-panel');
    if (!div) { panel.style.display = 'none'; return; }
    panel.style.display = 'block';

    document.getElementById('div-category').textContent = div.category || '';
    document.getElementById('div-mt-reading').textContent = div.mt_reading || '';
    document.getElementById('div-lxx-reading').textContent = div.lxx_reading || '';

    const dssEl = document.getElementById('div-dss');
    if (div.dss_witness) {
        dssEl.style.display = 'block';
        document.getElementById('div-dss-text').textContent = div.dss_witness;
    } else {
        dssEl.style.display = 'none';
    }

    const ntEl = document.getElementById('div-nt');
    if (div.nt_citation || div.nt_follows) {
        ntEl.style.display = 'block';
        document.getElementById('div-nt-text').textContent = div.nt_citation || '';
        document.getElementById('div-nt-follows').textContent = div.nt_follows ? `follows ${div.nt_follows}` : '';
    } else {
        ntEl.style.display = 'none';
    }

    document.getElementById('div-consensus-text').textContent = div.scholarly_consensus || '';
}

// === Language Toggle ===

document.getElementById('lang-en').addEventListener('click', () => setLang('en'));
document.getElementById('lang-pl').addEventListener('click', () => setLang('pl'));

function setLang(lang) {
    currentLang = lang;
    document.querySelectorAll('.lang-btn').forEach(btn => btn.classList.remove('active'));
    document.getElementById(`lang-${lang}`).classList.add('active');
    // Re-fetch if a result is currently displayed
    const searchVal = document.getElementById('search').value.trim();
    if (searchVal && document.getElementById('results').style.display !== 'none') {
        doLookup(searchVal);
    }
    // Reload books for sidebar with new lang
    loadBooks();
    // Reload chapter if reader is active
    if (readerBook && readerChapter) {
        loadChapter(readerBook, readerChapter);
    }
}

// === Divergence Browser ===

async function loadDivergenceBrowser() {
    const category = document.getElementById('category-filter').value;
    const hasDss = document.getElementById('dss-filter').checked;

    let url = '/api/divergences?';
    if (category) url += `category=${encodeURIComponent(category)}&`;
    if (hasDss) url += 'has_dss=true&';

    try {
        const response = await fetch(url);
        if (!response.ok) throw new Error('Failed to load divergences');
        const data = await response.json();
        renderDivergenceTable(data);
        renderSidebarDivergences(data);
    } catch (err) {
        console.error('Failed to load divergences:', err);
    }
}

function renderDivergenceTable(divergences) {
    const tbody = document.querySelector('#divergence-table tbody');
    tbody.innerHTML = '';

    if (divergences.length === 0) {
        const tr = document.createElement('tr');
        tr.innerHTML = '<td colspan="4" style="text-align:center;color:#888;font-style:italic;padding:1rem;">No divergences found.</td>';
        tbody.appendChild(tr);
        return;
    }

    divergences.forEach(d => {
        const tr = document.createElement('tr');
        tr.addEventListener('click', () => {
            document.getElementById('search').value = d.reference;
            showSection('parallel-lookup');
            doLookup(d.reference);
        });
        tr.innerHTML = `<td>${escapeHtml(d.reference)}</td><td>${escapeHtml(d.category)}</td><td>${escapeHtml(d.mt_reading || '')}</td><td>${escapeHtml(d.lxx_reading || '')}</td>`;
        tbody.appendChild(tr);
    });
}

function renderSidebarDivergences(divergences) {
    const container = document.getElementById('sidebar-divergences');
    container.innerHTML = '';

    if (divergences.length === 0) {
        container.innerHTML = '<p style="color:#555570;font-size:0.78rem;font-style:italic;">No divergences loaded.</p>';
        return;
    }

    divergences.forEach(d => {
        const item = document.createElement('div');
        item.className = 'sidebar-div-item';
        item.innerHTML = `<span class="sidebar-div-ref">${escapeHtml(d.reference)}</span><span class="sidebar-div-cat">${escapeHtml(d.category || '')}</span>`;
        item.addEventListener('click', () => {
            document.getElementById('search').value = d.reference;
            showSection('parallel-lookup');
            doLookup(d.reference);
        });
        container.appendChild(item);
    });
}

// Filters
document.getElementById('category-filter').addEventListener('change', loadDivergenceBrowser);
document.getElementById('dss-filter').addEventListener('change', loadDivergenceBrowser);

// === Helpers ===

function showLoading(show) {
    document.getElementById('loading').style.display = show ? 'block' : 'none';
}

function showError(message) {
    const el = document.getElementById('error');
    el.textContent = message;
    el.style.display = 'block';
}

function hideError() {
    document.getElementById('error').style.display = 'none';
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

// === Navigation ===

function showSection(section) {
    document.querySelectorAll('.app-section').forEach(el => {
        el.style.display = 'none';
    });
    const sectionEl = document.getElementById('section-' + section);
    if (sectionEl) {
        // Reader uses flex for column layout, canvas uses flex for toolbar+container
        if (section === 'reader' || section === 'canvas') {
            sectionEl.style.display = 'flex';
        } else {
            sectionEl.style.display = 'block';
        }
    }

    document.querySelectorAll('.nav-btn').forEach(btn => btn.classList.remove('active'));
    const activeBtn = document.querySelector(`.nav-btn[data-section="${section}"]`);
    if (activeBtn) activeBtn.classList.add('active');

    // Load data on first visit
    if (section === 'word-study' && !wsConceptsLoaded) {
        loadConcepts();
    }
    if (section === 'claims' && !claimsLoaded) {
        loadClaims();
    }
    if (section === 'canvas' && !canvasLoaded) {
        loadCanvasWorkspaces();
        loadCanvas(canvasCurrentWorkspace);
        canvasLoaded = true;
    }
}


// === Word Study ===

let wsCurrentStrongs = '';
let wsCurrentOffset = 0;
let wsCurrentTotal = 0;
const WS_PAGE_SIZE = 50;
let wsConceptsLoaded = false;

document.getElementById('ws-search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const query = document.getElementById('ws-search').value.trim();
    if (!query) return;

    // Auto-detect: H/G prefix -> word study by Strong's, text -> search glosses
    if (/^[HGhg]\d+/.test(query)) {
        const strongs = query.toUpperCase();
        wsCurrentStrongs = strongs;
        wsCurrentOffset = 0;
        doWordStudy(strongs);
        if (strongs.startsWith('H')) {
            doReverseMap(strongs);
        } else {
            document.getElementById('ws-reverse-map').style.display = 'none';
        }
    } else {
        // Text search — find matching Strong's numbers by gloss/word text
        doTextSearch(query);
    }
});

async function doTextSearch(query) {
    document.getElementById('ws-loading').style.display = 'block';
    document.getElementById('ws-error').style.display = 'none';
    document.getElementById('ws-results').style.display = 'none';
    document.getElementById('ws-reverse-map').style.display = 'none';

    try {
        const response = await fetch(`/api/word-search?q=${encodeURIComponent(query)}&lang=${currentLang}`);
        if (!response.ok) throw new Error('Search failed');
        const data = await response.json();

        document.getElementById('ws-loading').style.display = 'none';
        document.getElementById('ws-results').style.display = 'block';

        const header = document.getElementById('ws-header');
        const mtCount = (data.mt_results || []).length;
        const lxxCount = (data.lxx_results || []).length;
        header.textContent = `Search: "${query}" — ${mtCount} Hebrew + ${lxxCount} Greek matches`;

        // Build results table
        const tbody = document.querySelector('#ws-results table tbody');
        tbody.innerHTML = '';

        function addSection(label, results) {
            if (!results || results.length === 0) return;
            const headerRow = document.createElement('tr');
            headerRow.innerHTML = `<td colspan="4" style="font-weight:700; padding-top:0.75rem; color:#4a90d9; border-bottom:1px solid #eee;">${escapeHtml(label)}</td>`;
            tbody.appendChild(headerRow);

            results.forEach(r => {
                const tr = document.createElement('tr');
                tr.style.cursor = 'pointer';
                tr.innerHTML = `
                    <td style="font-family:monospace; color:#4a90d9;">${escapeHtml(r.strongs || '')}</td>
                    <td>${escapeHtml(r.word || '')}</td>
                    <td>${escapeHtml(r.gloss || '')}</td>
                    <td style="text-align:right; color:#888;">${r.count}x</td>
                `;
                tr.addEventListener('click', () => {
                    document.getElementById('ws-search').value = r.strongs;
                    wsCurrentStrongs = r.strongs;
                    wsCurrentOffset = 0;
                    doWordStudy(r.strongs);
                    if (r.strongs.startsWith('H')) doReverseMap(r.strongs);
                });
                tbody.appendChild(tr);
            });
        }

        addSection('Hebrew (MT)', data.mt_results);
        addSection('Greek (LXX)', data.lxx_results);

        if (mtCount === 0 && lxxCount === 0) {
            tbody.innerHTML = '<tr><td colspan="4" style="color:#888;">No results found</td></tr>';
        }

        // Hide pagination for text search results
        document.getElementById('ws-pagination').style.display = 'none';
    } catch (err) {
        document.getElementById('ws-loading').style.display = 'none';
        document.getElementById('ws-error').style.display = 'block';
        document.getElementById('ws-error').textContent = err.message;
    }
}

async function doWordStudy(strongs) {
    document.getElementById('ws-loading').style.display = 'block';
    document.getElementById('ws-error').style.display = 'none';
    document.getElementById('ws-results').style.display = 'none';

    try {
        const response = await fetch(`/api/word/${encodeURIComponent(strongs)}?lang=${currentLang}&limit=${WS_PAGE_SIZE}&offset=${wsCurrentOffset}`);
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Word study failed');
        }
        const data = await response.json();
        wsCurrentTotal = data.total_occurrences;
        renderWordStudy(data);
        document.getElementById('ws-results').style.display = 'block';

        // Fire discovery for this word study
        fireDiscovery('word_study', {strongs: strongs, gloss: data.gloss || ''});
    } catch (err) {
        document.getElementById('ws-error').textContent = err.message;
        document.getElementById('ws-error').style.display = 'block';
    } finally {
        document.getElementById('ws-loading').style.display = 'none';
    }
}

function renderWordStudy(data) {
    // Header
    const header = document.getElementById('ws-header');
    header.textContent = `${escapeHtml(data.strongs)} — ${escapeHtml(data.gloss || '(unknown)')} — ${data.total_occurrences} occurrence${data.total_occurrences !== 1 ? 's' : ''}`;

    // Occurrence table
    const tbody = document.querySelector('#ws-occurrences tbody');
    tbody.innerHTML = '';

    if (data.occurrences.length === 0) {
        const tr = document.createElement('tr');
        tr.innerHTML = '<td colspan="4" style="text-align:center;color:#888;font-style:italic;padding:1rem;">No occurrences found.</td>';
        tbody.appendChild(tr);
    } else {
        data.occurrences.forEach(occ => {
            const tr = document.createElement('tr');
            const ref = occ.reference;
            const refStr = `${ref.book}.${ref.chapter}.${ref.verse}`;
            tr.innerHTML = `<td><span class="ws-ref-link" data-ref="${escapeHtml(refStr)}">${escapeHtml(refStr)}</span></td><td>${escapeHtml(occ.word || '')}</td><td>${escapeHtml(occ.gloss || '')}</td><td>${escapeHtml(occ.verse_text || '')}</td>`;
            tbody.appendChild(tr);
        });

        // Attach click handlers for references
        tbody.querySelectorAll('.ws-ref-link').forEach(link => {
            link.addEventListener('click', () => {
                const ref = link.dataset.ref;
                document.getElementById('search').value = ref;
                showSection('parallel-lookup');
                doLookup(ref);
            });
        });
    }

    // Pagination
    updateWsPagination();
}

function updateWsPagination() {
    const pag = document.getElementById('ws-pagination');
    if (wsCurrentTotal <= WS_PAGE_SIZE) {
        pag.style.display = 'none';
        return;
    }
    pag.style.display = 'flex';

    const page = Math.floor(wsCurrentOffset / WS_PAGE_SIZE) + 1;
    const totalPages = Math.ceil(wsCurrentTotal / WS_PAGE_SIZE);
    document.getElementById('ws-page-info').textContent = `Page ${page} of ${totalPages}`;

    document.getElementById('ws-prev').disabled = wsCurrentOffset === 0;
    document.getElementById('ws-next').disabled = (wsCurrentOffset + WS_PAGE_SIZE) >= wsCurrentTotal;
}

document.getElementById('ws-prev').addEventListener('click', () => {
    wsCurrentOffset = Math.max(0, wsCurrentOffset - WS_PAGE_SIZE);
    doWordStudy(wsCurrentStrongs);
});

document.getElementById('ws-next').addEventListener('click', () => {
    wsCurrentOffset += WS_PAGE_SIZE;
    doWordStudy(wsCurrentStrongs);
});

async function doReverseMap(strongs) {
    const container = document.getElementById('ws-reverse-map');
    container.style.display = 'none';

    try {
        const response = await fetch(`/api/reverse-map/${encodeURIComponent(strongs)}`);
        if (!response.ok) return;
        const data = await response.json();

        if (data.translations && data.translations.length > 0) {
            renderReverseMap(data);
            container.style.display = 'block';
        }
    } catch (err) {
        console.error('Reverse map failed:', err);
    }
}

function renderReverseMap(data) {
    const tbody = document.querySelector('#ws-reverse-table tbody');
    tbody.innerHTML = '';

    data.translations.forEach(t => {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td>${escapeHtml(t.greek_word || '')}</td><td>${escapeHtml(t.greek_strongs || '')}</td><td>${t.count}</td><td class="freq-bar-cell"><span class="freq-bar" style="width: ${Math.max(t.percentage, 2)}%"></span><span class="freq-pct">${t.percentage}%</span></td>`;
        tbody.appendChild(tr);
    });
}

async function loadConcepts() {
    try {
        const response = await fetch('/api/concepts');
        if (!response.ok) return;
        const concepts = await response.json();

        const select = document.getElementById('ws-concept-select');
        // Clear existing options beyond the default
        while (select.options.length > 1) select.remove(1);

        concepts.forEach(c => {
            const opt = document.createElement('option');
            opt.value = c.name;
            opt.textContent = `${c.name} — ${c.description}`;
            select.appendChild(opt);
        });

        wsConceptsLoaded = true;
    } catch (err) {
        console.error('Failed to load concepts:', err);
    }
}

document.getElementById('ws-concept-load').addEventListener('click', () => {
    const name = document.getElementById('ws-concept-select').value;
    if (name) doConceptStudy(name);
});

async function doConceptStudy(name) {
    document.getElementById('ws-concept-loading').style.display = 'block';
    document.getElementById('ws-concept-results').style.display = 'none';

    try {
        const response = await fetch(`/api/concept/${encodeURIComponent(name)}?lang=${currentLang}`);
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Concept study failed');
        }
        const data = await response.json();
        renderConceptStudy(data);
        document.getElementById('ws-concept-results').style.display = 'block';
    } catch (err) {
        document.getElementById('ws-error').textContent = err.message;
        document.getElementById('ws-error').style.display = 'block';
    } finally {
        document.getElementById('ws-concept-loading').style.display = 'none';
    }
}

function renderConceptStudy(data) {
    document.getElementById('ws-concept-desc').textContent = data.description || '';

    const mtContainer = document.getElementById('ws-concept-mt');
    const lxxContainer = document.getElementById('ws-concept-lxx');
    mtContainer.innerHTML = '';
    lxxContainer.innerHTML = '';

    function renderTermEntries(entries, container) {
        if (entries.length === 0) {
            container.innerHTML = '<p style="color:#888;font-style:italic;">No terms defined.</p>';
            return;
        }
        entries.forEach(entry => {
            const div = document.createElement('div');
            div.className = 'ws-concept-entry';
            div.innerHTML = `<strong>${escapeHtml(entry.strongs)}</strong> <span class="ws-concept-gloss">${escapeHtml(entry.gloss || '')}</span> <span class="ws-concept-count">(${entry.occurrences} occ.)</span>`;
            container.appendChild(div);
        });
    }

    renderTermEntries(data.mt_results || [], mtContainer);
    renderTermEntries(data.lxx_results || [], lxxContainer);
}

// ATC RAG query
document.getElementById('ws-atc-btn').addEventListener('click', async () => {
    // Use the current ws-search value as the query basis
    const searchInput = document.getElementById('ws-search').value.trim();
    if (!searchInput) {
        showToast('Enter a Strong\'s number first');
        return;
    }

    const headerText = document.getElementById('ws-header').textContent || '';
    const query = headerText || searchInput;

    const btn = document.getElementById('ws-atc-btn');
    btn.textContent = 'Searching...';
    btn.disabled = true;

    try {
        const response = await fetch(`/api/atc?q=${encodeURIComponent(query)}&limit=5`);
        const data = await response.json();
        const container = document.getElementById('ws-atc-list');
        const panel = document.getElementById('ws-atc-results');

        if (!data.available) {
            container.innerHTML = '<p class="ws-empty">ATC database not found. Copy atc.db to data/atc/atc.db</p>';
            panel.style.display = 'block';
            return;
        }

        if (!data.results || data.results.length === 0) {
            container.innerHTML = '<p class="ws-empty">No ATC results found.</p>';
            panel.style.display = 'block';
            return;
        }

        container.innerHTML = data.results.map(r => `
            <div class="atc-result">
                <div class="atc-score">${(r.score * 100).toFixed(1)}%</div>
                <div class="atc-content">
                    <div class="atc-title">${r.title || 'Untitled'}</div>
                    <div class="atc-chunk">${r.chunk_text.substring(0, 300)}${r.chunk_text.length > 300 ? '...' : ''}</div>
                    ${r.url ? `<a class="atc-link" href="${r.url}" target="_blank">Source</a>` : ''}
                </div>
            </div>
        `).join('');
        panel.style.display = 'block';
    } catch (err) {
        showToast('ATC query failed: ' + err.message);
    } finally {
        btn.textContent = 'Check ATC';
        btn.disabled = false;
    }
});

function showToast(message) {
    let toast = document.querySelector('.toast');
    if (!toast) {
        toast = document.createElement('div');
        toast.className = 'toast';
        document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add('visible');
    setTimeout(() => toast.classList.remove('visible'), 2500);
}


// === Claims ===

let claimsLoaded = false;
let currentClaimId = null;

document.getElementById('claims-load-all').addEventListener('click', () => loadClaims());
document.getElementById('claims-show-undertested').addEventListener('click', () => loadUndertested());

async function loadClaims(status) {
    document.getElementById('claims-loading').style.display = 'block';
    document.getElementById('claims-error').style.display = 'none';
    document.getElementById('claim-detail').style.display = 'none';

    let url = '/api/claims';
    if (status) url += `?status=${encodeURIComponent(status)}`;

    try {
        const response = await fetch(url);
        if (!response.ok) throw new Error('Failed to load claims');
        const data = await response.json();
        renderClaimsList(data);
        claimsLoaded = true;
    } catch (err) {
        document.getElementById('claims-error').textContent = err.message;
        document.getElementById('claims-error').style.display = 'block';
    } finally {
        document.getElementById('claims-loading').style.display = 'none';
    }
}

async function loadUndertested() {
    document.getElementById('claims-loading').style.display = 'block';
    document.getElementById('claims-error').style.display = 'none';
    document.getElementById('claim-detail').style.display = 'none';

    try {
        const response = await fetch('/api/claims/undertested');
        if (!response.ok) throw new Error('Failed to load undertested claims');
        const data = await response.json();
        renderClaimsList(data);
    } catch (err) {
        document.getElementById('claims-error').textContent = err.message;
        document.getElementById('claims-error').style.display = 'block';
    } finally {
        document.getElementById('claims-loading').style.display = 'none';
    }
}

function renderClaimsList(claims) {
    const tbody = document.querySelector('#claims-table tbody');
    tbody.innerHTML = '';

    if (claims.length === 0) {
        const tr = document.createElement('tr');
        tr.innerHTML = '<td colspan="4" style="text-align:center;color:#888;font-style:italic;padding:1rem;">No claims found.</td>';
        tbody.appendChild(tr);
        return;
    }

    claims.forEach(c => {
        const tr = document.createElement('tr');
        const statusClass = 'claim-status-' + (c.status || 'untested');
        tr.innerHTML = `<td><span class="claim-status-badge ${statusClass}">${escapeHtml(c.status || 'untested')}</span></td><td>${escapeHtml(c.claim)}</td><td>${escapeHtml(c.category || '')}</td><td>${escapeHtml(c.origin || '')}</td>`;
        tr.addEventListener('click', () => loadClaimDetail(c.id));
        tbody.appendChild(tr);
    });
}

async function loadClaimDetail(id) {
    currentClaimId = id;
    document.getElementById('claims-loading').style.display = 'block';

    try {
        const response = await fetch(`/api/claims/${id}`);
        if (!response.ok) throw new Error('Failed to load claim');
        const data = await response.json();
        renderClaimDetail(data);
    } catch (err) {
        document.getElementById('claims-error').textContent = err.message;
        document.getElementById('claims-error').style.display = 'block';
    } finally {
        document.getElementById('claims-loading').style.display = 'none';
    }
}

function renderClaimDetail(data) {
    const detail = document.getElementById('claim-detail');
    detail.style.display = 'block';

    document.getElementById('claim-detail-title').textContent = data.claim;

    const statusBadge = document.getElementById('claim-detail-status');
    statusBadge.textContent = data.status || 'untested';
    statusBadge.className = 'claim-status-badge claim-status-' + (data.status || 'untested');

    document.getElementById('claim-detail-category').textContent = data.category ? `Category: ${data.category}` : '';
    document.getElementById('claim-detail-origin').textContent = data.origin ? `Origin: ${data.origin}` : '';

    // Coverage
    const pct = data.coverage_pct || 0;
    document.getElementById('claim-detail-pct').textContent = pct.toFixed(1);
    document.getElementById('claim-detail-bar').style.width = pct + '%';

    const verdict = document.getElementById('claim-detail-verdict');
    if (data.coverage_total > 0) {
        if (pct < 50) {
            verdict.textContent = 'UNDERTESTED';
            verdict.className = 'claim-verdict claim-verdict-undertested';
        } else {
            verdict.textContent = 'SUFFICIENTLY TESTED';
            verdict.className = 'claim-verdict claim-verdict-sufficient';
        }
    } else {
        verdict.textContent = 'NO COVERAGE';
        verdict.className = 'claim-verdict claim-verdict-undertested';
    }

    // Examinations
    const examTbody = document.querySelector('#claim-exam-table tbody');
    examTbody.innerHTML = '';

    if (data.examinations && data.examinations.length > 0) {
        data.examinations.forEach(e => {
            const tr = document.createElement('tr');
            tr.innerHTML = `<td>${escapeHtml(e.reference)}</td><td>${escapeHtml(e.direction)}</td><td>${escapeHtml(e.strength)}</td><td>${escapeHtml(e.analysis)}</td>`;
            examTbody.appendChild(tr);
        });
    } else {
        const tr = document.createElement('tr');
        tr.innerHTML = '<td colspan="4" style="text-align:center;color:#888;font-style:italic;">No examinations yet.</td>';
        examTbody.appendChild(tr);
    }

    // Scroll to detail
    detail.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// Add claim form
document.getElementById('claim-add-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const claim = document.getElementById('claim-text').value.trim();
    if (!claim) return;

    const category = document.getElementById('claim-category').value || null;
    const origin = document.getElementById('claim-origin').value.trim() || null;

    try {
        const response = await fetch('/api/claims', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ claim, category, origin }),
        });
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Failed to add claim');
        }

        // Clear form
        document.getElementById('claim-text').value = '';
        document.getElementById('claim-category').value = '';
        document.getElementById('claim-origin').value = '';

        showToast('Claim added');
        loadClaims();
    } catch (err) {
        document.getElementById('claims-error').textContent = err.message;
        document.getElementById('claims-error').style.display = 'block';
    }
});

// Add coverage form
document.getElementById('claim-add-coverage-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!currentClaimId) return;

    const reference = document.getElementById('coverage-ref').value.trim();
    const relevance = document.getElementById('coverage-relevance').value;
    if (!reference) return;

    try {
        const response = await fetch(`/api/claims/${currentClaimId}/coverage`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ reference, relevance }),
        });
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Failed to add coverage');
        }

        document.getElementById('coverage-ref').value = '';
        showToast('Coverage added');
        loadClaimDetail(currentClaimId);
    } catch (err) {
        document.getElementById('claims-error').textContent = err.message;
        document.getElementById('claims-error').style.display = 'block';
    }
});

// Examine passage form
document.getElementById('claim-examine-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!currentClaimId) return;

    const reference = document.getElementById('examine-ref').value.trim();
    const direction = document.getElementById('examine-direction').value;
    const strength = document.getElementById('examine-strength').value;
    const analysis = document.getElementById('examine-analysis').value.trim();
    if (!reference || !analysis) return;

    try {
        const response = await fetch(`/api/claims/${currentClaimId}/examine`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ reference, direction, strength, analysis }),
        });
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Failed to examine passage');
        }

        document.getElementById('examine-ref').value = '';
        document.getElementById('examine-analysis').value = '';
        showToast('Examination recorded');
        loadClaimDetail(currentClaimId);
    } catch (err) {
        document.getElementById('claims-error').textContent = err.message;
        document.getElementById('claims-error').style.display = 'block';
    }
});


// ================================================================
// === Bible Reader ===
// ================================================================

async function loadBooks() {
    try {
        const response = await fetch(`/api/books?lang=${currentLang}`);
        if (!response.ok) throw new Error('Failed to load books');
        booksData = await response.json();
        renderBookSelect();
    } catch (err) {
        console.error('Failed to load books:', err);
    }
}

function renderBookSelect() {
    const select = document.getElementById('book-select');
    const currentVal = select.value;
    // Clear options after the default
    while (select.options.length > 1) select.remove(1);

    booksData.forEach(b => {
        const opt = document.createElement('option');
        opt.value = b.book_id;
        opt.textContent = b.name;
        select.appendChild(opt);
    });

    // Restore selection if possible
    if (currentVal) {
        select.value = currentVal;
    }
}

document.getElementById('book-select').addEventListener('change', (e) => {
    const bookId = e.target.value;
    if (!bookId) {
        document.getElementById('chapter-grid').innerHTML = '';
        return;
    }
    const book = booksData.find(b => b.book_id === bookId);
    if (!book) return;
    renderChapterGrid(bookId, book.total_chapters);
});

function renderChapterGrid(bookId, totalChapters) {
    const grid = document.getElementById('chapter-grid');
    grid.innerHTML = '';

    for (let i = 1; i <= totalChapters; i++) {
        const btn = document.createElement('button');
        btn.className = 'chapter-btn';
        btn.textContent = i;
        btn.addEventListener('click', () => {
            // Highlight active chapter
            grid.querySelectorAll('.chapter-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            // Navigate to reader
            showSection('reader');
            loadChapter(bookId, i);
        });

        // If this is the current chapter, highlight it
        if (bookId === readerBook && i === readerChapter) {
            btn.classList.add('active');
        }

        grid.appendChild(btn);
    }
}

// Quick jump
document.getElementById('quick-jump').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const val = e.target.value.trim();
    if (!val) return;

    // Try to parse "BookName Chapter" or "BookName Ch"
    const match = val.match(/^(.+?)\s+(\d+)$/);
    if (!match) {
        showToast('Format: Book Chapter (e.g. Gen 1)');
        return;
    }

    const bookQuery = match[1].toLowerCase();
    const chapter = parseInt(match[2], 10);

    // Find matching book
    const book = booksData.find(b =>
        b.book_id.toLowerCase() === bookQuery ||
        b.name.toLowerCase() === bookQuery ||
        b.name.toLowerCase().startsWith(bookQuery) ||
        (b.abbrev && b.abbrev.toLowerCase() === bookQuery)
    );

    if (!book) {
        showToast('Book not found: ' + match[1]);
        return;
    }

    if (chapter < 1 || chapter > book.total_chapters) {
        showToast(`Chapter ${chapter} invalid for ${book.name} (1-${book.total_chapters})`);
        return;
    }

    // Update book select and chapter grid
    document.getElementById('book-select').value = book.book_id;
    renderChapterGrid(book.book_id, book.total_chapters);

    // Navigate
    showSection('reader');
    loadChapter(book.book_id, chapter);
    e.target.value = '';
});

async function loadChapter(book, chapter) {
    const loadingEl = document.getElementById('reader-loading');
    const errorEl = document.getElementById('reader-error');
    const contentEl = document.getElementById('reader-content');

    loadingEl.style.display = 'block';
    errorEl.style.display = 'none';
    contentEl.innerHTML = '';
    document.getElementById('reader-toolbar-bottom').style.display = 'none';

    try {
        const response = await fetch(`/api/chapter/${encodeURIComponent(book)}/${chapter}?lang=${currentLang}`);
        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Failed to load chapter');
        }
        const data = await response.json();

        readerBook = data.book;
        readerChapter = data.chapter;
        readerTotalChapters = data.total_chapters;

        renderChapter(data);
        updateReaderNav();

        // Fire discovery for the first verse of the chapter
        if (data.verses && data.verses.length > 0) {
            fireDiscovery('verse_lookup', {book: data.book, chapter: data.chapter, verse: data.verses[0].verse});
        }

        // Show bottom toolbar
        document.getElementById('reader-toolbar-bottom').style.display = 'flex';

        // Update book select and chapter grid to match
        document.getElementById('book-select').value = data.book;
        renderChapterGrid(data.book, data.total_chapters);

        // Check for pending citation highlight
        if (pendingVerseHighlight) {
            const { verse, expandDivergence } = pendingVerseHighlight;
            pendingVerseHighlight = null;
            setTimeout(() => highlightVerse(verse, expandDivergence), 150);
        } else {
            // Scroll to top of reader (only when not navigating to a specific verse)
            document.getElementById('section-reader').scrollTop = 0;
        }
    } catch (err) {
        errorEl.textContent = err.message;
        errorEl.style.display = 'block';
        pendingVerseHighlight = null; // Clear on error
    } finally {
        loadingEl.style.display = 'none';
    }
}

function renderChapter(data) {
    const container = document.getElementById('reader-content');
    container.innerHTML = '';

    if (!data.verses || data.verses.length === 0) {
        container.innerHTML = '<div class="reader-placeholder"><p>No verse data available for this chapter.</p></div>';
        return;
    }

    data.verses.forEach(v => {
        // Verse row
        const row = document.createElement('div');
        row.className = 'reader-verse-row';
        row.dataset.verse = v.verse;
        if (v.has_divergence) {
            row.classList.add('has-divergence');
        }

        // Verse number
        const numEl = document.createElement('div');
        numEl.className = 'reader-verse-num';
        numEl.textContent = v.verse;
        row.appendChild(numEl);

        // MT column
        const mtCol = document.createElement('div');
        mtCol.className = 'reader-mt-col';
        if (v.mt && v.mt.hebrew_text) {
            const mtText = document.createElement('div');
            mtText.className = 'reader-mt-text';
            // Render individual words as clickable spans
            if (v.mt.words && v.mt.words.length > 0) {
                mtText.classList.add('interlinear');
                v.mt.words.forEach(w => {
                    const cell = document.createElement('span');
                    cell.className = 'reader-word interlinear-cell';
                    cell.dataset.strongs = w.strongs || '';
                    cell.dataset.morph = w.morph || '';
                    cell.dataset.gloss = w.gloss || '';
                    cell.dataset.type = 'mt';

                    const orig = document.createElement('span');
                    orig.className = 'interlinear-original';
                    orig.textContent = w.hebrew || '';
                    cell.appendChild(orig);

                    if (w.gloss) {
                        const gloss = document.createElement('span');
                        gloss.className = 'interlinear-gloss';
                        gloss.textContent = (w.gloss || '').replace(/<br\s*\/?>/gi, ' ').replace(/\s+/g, ' ').trim();
                        cell.appendChild(gloss);
                    }

                    mtText.appendChild(cell);
                });
            } else {
                mtText.textContent = v.mt.hebrew_text;
            }
            mtCol.appendChild(mtText);
        } else {
            mtCol.innerHTML = '<span class="reader-lxx-empty">-</span>';
        }
        row.appendChild(mtCol);

        // LXX column
        const lxxCol = document.createElement('div');
        lxxCol.className = 'reader-lxx-col';
        if (v.lxx && v.lxx.greek_text) {
            const lxxText = document.createElement('div');
            lxxText.className = 'reader-lxx-text';
            // Render individual words as clickable spans
            if (v.lxx.words && v.lxx.words.length > 0) {
                lxxText.classList.add('interlinear');
                v.lxx.words.forEach(w => {
                    const cell = document.createElement('span');
                    cell.className = 'reader-word interlinear-cell';
                    cell.dataset.strongs = w.strongs || '';
                    cell.dataset.morph = w.morph || '';
                    cell.dataset.gloss = w.gloss || '';
                    cell.dataset.type = 'lxx';

                    const orig = document.createElement('span');
                    orig.className = 'interlinear-original';
                    orig.textContent = w.greek || '';
                    cell.appendChild(orig);

                    if (w.gloss) {
                        const gloss = document.createElement('span');
                        gloss.className = 'interlinear-gloss';
                        gloss.textContent = (w.gloss || '').replace(/<br\s*\/?>/gi, ' ').replace(/\s+/g, ' ').trim();
                        cell.appendChild(gloss);
                    }

                    lxxText.appendChild(cell);
                });
            } else {
                lxxText.textContent = v.lxx.greek_text;
            }
            lxxCol.appendChild(lxxText);
        } else {
            lxxCol.innerHTML = '<span class="reader-lxx-empty">No LXX mapping</span>';
        }
        row.appendChild(lxxCol);

        // Divergence icon (if present)
        if (v.has_divergence) {
            const divIcon = document.createElement('div');
            divIcon.className = 'reader-div-icon';
            divIcon.textContent = '\u26A0';
            divIcon.title = 'Known divergence — click to expand';
            divIcon.dataset.verse = v.verse;
            row.appendChild(divIcon);
        }

        container.appendChild(row);

        // Translation rows — show all available translations
        // Order: BG first when Polish, KJV first when English
        if (v.translations) {
            const order = currentLang === 'pl'
                ? ['BG', 'KJV', 'BRENTON']
                : ['KJV', 'BG', 'BRENTON'];

            const transContainer = document.createElement('div');
            transContainer.className = 'reader-trans-container';

            for (const tid of order) {
                const text = v.translations[tid];
                if (!text) continue;
                const transRow = document.createElement('div');
                transRow.className = 'reader-trans-row';
                const label = document.createElement('span');
                label.className = 'reader-trans-label';
                label.textContent = tid;
                transRow.appendChild(label);
                const txt = document.createElement('span');
                txt.className = 'reader-trans-text';
                txt.textContent = text;
                transRow.appendChild(txt);
                transContainer.appendChild(transRow);
            }

            container.appendChild(transContainer);
        }

        // Divergence detail (hidden by default)
        if (v.has_divergence && v.divergence) {
            const divDetail = document.createElement('div');
            divDetail.className = 'reader-div-detail';
            divDetail.id = `reader-div-${v.verse}`;

            let html = '';
            if (v.divergence.category) {
                html += `<div class="div-row"><strong>Category:</strong> ${escapeHtml(v.divergence.category)}</div>`;
            }
            if (v.divergence.mt_reading) {
                html += `<div class="div-row"><strong>MT:</strong> ${escapeHtml(v.divergence.mt_reading)}</div>`;
            }
            if (v.divergence.lxx_reading) {
                html += `<div class="div-row"><strong>LXX:</strong> ${escapeHtml(v.divergence.lxx_reading)}</div>`;
            }
            if (v.divergence.dss_witness) {
                html += `<div class="div-row"><strong>DSS:</strong> ${escapeHtml(v.divergence.dss_witness)}</div>`;
            }
            if (v.divergence.scholarly_consensus) {
                html += `<div class="div-row"><strong>Consensus:</strong> ${escapeHtml(v.divergence.scholarly_consensus)}</div>`;
            }
            divDetail.innerHTML = html;
            container.appendChild(divDetail);
        }
    });
}

function updateReaderNav() {
    const bookInfo = booksData.find(b => b.book_id === readerBook);
    const bookName = bookInfo ? bookInfo.name : readerBook;
    const breadcrumb = `${bookName} > Chapter ${readerChapter}`;

    document.getElementById('reader-breadcrumb').textContent = breadcrumb;
    document.getElementById('reader-breadcrumb-bottom').textContent = breadcrumb;

    // Prev buttons
    const canPrev = readerChapter > 1;
    document.getElementById('reader-prev').disabled = !canPrev;
    document.getElementById('reader-prev-bottom').disabled = !canPrev;

    // Next buttons
    const canNext = readerChapter < readerTotalChapters;
    document.getElementById('reader-next').disabled = !canNext;
    document.getElementById('reader-next-bottom').disabled = !canNext;
}

function navigateChapter(direction) {
    if (!readerBook) return;
    const newChapter = readerChapter + direction;
    if (newChapter < 1 || newChapter > readerTotalChapters) return;
    loadChapter(readerBook, newChapter);
}

// Prev/Next button handlers
document.getElementById('reader-prev').addEventListener('click', () => navigateChapter(-1));
document.getElementById('reader-next').addEventListener('click', () => navigateChapter(1));
document.getElementById('reader-prev-bottom').addEventListener('click', () => navigateChapter(-1));
document.getElementById('reader-next-bottom').addEventListener('click', () => navigateChapter(1));

// === Word Tooltip (Reader) ===

const tooltip = document.getElementById('word-tooltip');

document.addEventListener('mouseover', (e) => {
    const word = e.target.closest('.reader-word');
    if (!word) return;

    const strongs = word.dataset.strongs;
    const morph = word.dataset.morph;
    const gloss = word.dataset.gloss;
    const type = word.dataset.type;

    if (!strongs && !morph && !gloss) return;

    let html = '';
    html += `<div class="tt-word">${escapeHtml(word.textContent)}</div>`;
    if (strongs) html += `<div class="tt-strongs">${escapeHtml(strongs)}</div>`;
    if (morph) html += `<div class="tt-morph">${escapeHtml(morph)}</div>`;
    if (gloss) html += `<div class="tt-gloss">${escapeHtml(gloss)}</div>`;

    tooltip.innerHTML = html;
    tooltip.style.display = 'block';

    // Position near the word
    const rect = word.getBoundingClientRect();
    let top = rect.bottom + 6;
    let left = rect.left;

    // Keep tooltip in viewport
    const ttRect = tooltip.getBoundingClientRect();
    if (left + ttRect.width > window.innerWidth - 10) {
        left = window.innerWidth - ttRect.width - 10;
    }
    if (top + ttRect.height > window.innerHeight - 10) {
        top = rect.top - ttRect.height - 6;
    }

    tooltip.style.top = top + 'px';
    tooltip.style.left = left + 'px';
});

document.addEventListener('mouseout', (e) => {
    const word = e.target.closest('.reader-word');
    if (word) {
        tooltip.style.display = 'none';
    }
});

// === Word Click (Reader -> Word Study) ===

document.addEventListener('click', (e) => {
    // Word click -> word study
    const word = e.target.closest('.reader-word');
    if (word) {
        const strongs = word.dataset.strongs;
        if (strongs) {
            document.getElementById('ws-search').value = strongs;
            showSection('word-study');
            wsCurrentStrongs = strongs.toUpperCase();
            wsCurrentOffset = 0;
            doWordStudy(wsCurrentStrongs);
            if (wsCurrentStrongs.startsWith('H')) {
                doReverseMap(wsCurrentStrongs);
            } else {
                document.getElementById('ws-reverse-map').style.display = 'none';
            }
        }
        return;
    }

    // Divergence icon click -> expand/collapse detail
    const divIcon = e.target.closest('.reader-div-icon');
    if (divIcon) {
        const verse = divIcon.dataset.verse;
        const detail = document.getElementById(`reader-div-${verse}`);
        if (detail) {
            detail.classList.toggle('expanded');
        }
        return;
    }
});

// === Keyboard Navigation ===

document.addEventListener('keydown', (e) => {
    // Only handle arrow keys when Reader is visible and no input is focused
    const activeTag = document.activeElement.tagName.toLowerCase();
    if (activeTag === 'input' || activeTag === 'textarea' || activeTag === 'select') return;

    const readerSection = document.getElementById('section-reader');
    if (readerSection.style.display === 'none') return;

    if (e.key === 'ArrowLeft') {
        e.preventDefault();
        navigateChapter(-1);
    } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        navigateChapter(1);
    }
});

// === Sidebar & Chat Panel Toggle ===

document.getElementById('sidebar-toggle').addEventListener('click', () => {
    const sidebar = document.getElementById('sidebar');
    const isMobile = window.innerWidth <= 1200;
    if (isMobile) {
        sidebar.classList.toggle('show-mobile');
    } else {
        sidebar.classList.toggle('collapsed');
    }
});

document.getElementById('chat-toggle').addEventListener('click', () => {
    const chat = document.getElementById('chat-panel');
    const isMobile = window.innerWidth <= 1200;
    if (isMobile) {
        chat.classList.toggle('show-mobile');
    } else {
        chat.classList.toggle('collapsed');
    }
});

// === Status Bar ===

async function loadStats() {
    try {
        const response = await fetch('/api/stats');
        if (!response.ok) return;
        const data = await response.json();
        document.getElementById('status-db').textContent = `DB: ${data.total || 0} divergences indexed`;
    } catch (err) {
        document.getElementById('status-db').textContent = 'DB: offline';
        const connEl = document.getElementById('status-connection');
        connEl.textContent = 'Disconnected';
        connEl.className = 'status-disconnected';
    }
}


// ================================================================
// === Documents ===
// ================================================================

let documentsData = [];

async function loadDocuments() {
    try {
        const response = await fetch('/api/documents');
        if (!response.ok) throw new Error('Failed to load documents');
        documentsData = await response.json();
        renderDocumentList();
        updateDocStats();
    } catch (err) {
        console.error('Failed to load documents:', err);
    }
}

function updateDocStats() {
    const countEl = document.getElementById('docs-count');
    if (documentsData.length > 0) {
        countEl.textContent = `(${documentsData.length})`;
        document.getElementById('docs-search-bar').style.display = documentsData.length >= 3 ? 'block' : 'none';
    } else {
        countEl.textContent = '';
        document.getElementById('docs-search-bar').style.display = 'none';
    }
}

function getDocTypeIcon(docType) {
    // Simple SVG icons for document types
    const icons = {
        pdf: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="9" y1="15" x2="15" y2="15"/></svg>',
        docx: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>',
        txt: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
    };
    return icons[docType] || icons.txt;
}

function renderDocumentList(filter) {
    const container = document.getElementById('docs-list');
    container.innerHTML = '';

    let docs = documentsData;
    if (filter) {
        const lc = filter.toLowerCase();
        docs = docs.filter(d => d.title.toLowerCase().includes(lc));
    }

    if (docs.length === 0 && !filter) {
        // Empty state handled by dropzone being visible
        return;
    }

    docs.forEach(doc => {
        const item = document.createElement('div');
        item.className = 'docs-item';
        item.innerHTML = `
            <span class="docs-item-icon">${getDocTypeIcon(doc.doc_type)}</span>
            <span class="docs-item-title" title="${escapeHtml(doc.title)}">${escapeHtml(doc.title)}</span>
            <span class="docs-item-type">${escapeHtml(doc.doc_type || '')}</span>
        `;
        item.addEventListener('click', () => openDocModal(doc.id));
        container.appendChild(item);
    });
}

async function uploadDocument(file) {
    const dropZone = document.getElementById('docs-drop-zone');
    const dropText = document.getElementById('docs-drop-text');
    dropZone.classList.add('uploading');
    dropText.textContent = 'Uploading...';

    try {
        const formData = new FormData();
        formData.append('file', file);
        const resp = await fetch('/api/documents/upload', { method: 'POST', body: formData });
        if (!resp.ok) {
            const err = await resp.json();
            throw new Error(err.detail || 'Upload failed');
        }
        const data = await resp.json();
        showToast(`Uploaded: ${data.title} (${data.chunks} chunks)`);
        await loadDocuments();
    } catch (err) {
        showToast('Upload failed: ' + err.message);
    } finally {
        dropZone.classList.remove('uploading');
        dropText.textContent = 'Drop files here';
    }
}

async function uploadMultipleFiles(files) {
    for (const file of files) {
        await uploadDocument(file);
    }
}

// Drag & drop
const docsDropZone = document.getElementById('docs-drop-zone');

docsDropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    e.stopPropagation();
    docsDropZone.classList.add('drag-over');
});

docsDropZone.addEventListener('dragleave', (e) => {
    e.preventDefault();
    e.stopPropagation();
    docsDropZone.classList.remove('drag-over');
});

docsDropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    e.stopPropagation();
    docsDropZone.classList.remove('drag-over');
    const files = e.dataTransfer.files;
    if (files.length > 0) {
        uploadMultipleFiles(files);
    }
});

// Click dropzone to open file picker too
docsDropZone.addEventListener('click', () => {
    document.getElementById('docs-file-input').click();
});

// Upload button
document.getElementById('docs-upload-btn').addEventListener('click', () => {
    document.getElementById('docs-file-input').click();
});

// File input change
document.getElementById('docs-file-input').addEventListener('change', (e) => {
    if (e.target.files.length > 0) {
        uploadMultipleFiles(e.target.files);
        e.target.value = '';  // Reset so same file can be re-uploaded
    }
});

// Document search filter
document.getElementById('docs-search-input').addEventListener('input', (e) => {
    renderDocumentList(e.target.value.trim());
});

// Document detail modal
async function openDocModal(docId) {
    const modal = document.getElementById('doc-modal');
    const titleEl = document.getElementById('doc-modal-title');
    const typeEl = document.getElementById('doc-modal-type');
    const pagesEl = document.getElementById('doc-modal-pages');
    const chunksEl = document.getElementById('doc-modal-chunks');
    const dateEl = document.getElementById('doc-modal-date');
    const textEl = document.getElementById('doc-modal-text');

    titleEl.textContent = 'Loading...';
    typeEl.textContent = '';
    pagesEl.textContent = '';
    chunksEl.textContent = '';
    dateEl.textContent = '';
    textEl.textContent = '';
    modal.style.display = 'flex';

    try {
        const resp = await fetch(`/api/documents/${docId}`);
        if (!resp.ok) throw new Error('Failed to load document');
        const doc = await resp.json();

        titleEl.textContent = doc.title;
        typeEl.textContent = doc.doc_type ? doc.doc_type.toUpperCase() : '';
        pagesEl.textContent = doc.page_count ? `${doc.page_count} pages` : '';
        chunksEl.textContent = doc.chunk_count ? `${doc.chunk_count} chunks` : '';
        dateEl.textContent = doc.uploaded_at ? new Date(doc.uploaded_at).toLocaleDateString() : '';

        // Fire discovery for this document
        fireDiscovery('document_read', {document_id: docId, title: doc.title || ''});

        // Show content (truncate if very long)
        const content = doc.content_text || '';
        if (content.length > 50000) {
            textEl.textContent = content.substring(0, 50000) + '\n\n[Content truncated at 50,000 characters]';
        } else {
            textEl.textContent = content;
        }

        // Wire up delete button
        const deleteBtn = document.getElementById('doc-modal-delete');
        deleteBtn.onclick = async () => {
            if (!confirm('Delete this document and all its chunks?')) return;
            try {
                const delResp = await fetch(`/api/documents/${docId}`, { method: 'DELETE' });
                if (!delResp.ok) throw new Error('Delete failed');
                modal.style.display = 'none';
                showToast('Document deleted');
                await loadDocuments();
            } catch (err) {
                showToast('Delete failed: ' + err.message);
            }
        };
    } catch (err) {
        titleEl.textContent = 'Error';
        textEl.textContent = err.message;
    }
}

// Close modal
document.getElementById('doc-modal-close').addEventListener('click', () => {
    document.getElementById('doc-modal').style.display = 'none';
});

document.querySelector('.doc-modal-backdrop').addEventListener('click', () => {
    document.getElementById('doc-modal').style.display = 'none';
});

// Close modal on Escape
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        const modal = document.getElementById('doc-modal');
        if (modal.style.display !== 'none') {
            modal.style.display = 'none';
        }
    }
});


// ================================================================
// === Chat Panel ===
// ================================================================

let chatLLMAvailable = false;

async function checkChatStatus() {
    try {
        const resp = await fetch('/api/chat/status');
        if (!resp.ok) throw new Error('Status check failed');
        const data = await resp.json();
        chatLLMAvailable = data.available;

        const statusEl = document.getElementById('chat-status');
        if (!data.available) {
            statusEl.textContent = `LLM not connected. Start Ollama or configure config.toml (${data.provider}: ${data.model})`;
            statusEl.classList.add('visible');
        } else {
            statusEl.classList.remove('visible');
        }
    } catch (err) {
        // API not reachable — still show the chat panel but note LLM is unavailable
        const statusEl = document.getElementById('chat-status');
        statusEl.textContent = 'LLM status unknown — server may be starting up.';
        statusEl.classList.add('visible');
    }
}

async function loadChatHistory() {
    try {
        const resp = await fetch(`/api/chat/history?workspace_id=${activeWorkspaceId}&limit=50`);
        if (!resp.ok) return;
        const messages = await resp.json();
        if (messages.length > 0) {
            // Clear welcome message
            const container = document.getElementById('chat-messages');
            container.innerHTML = '';
            messages.forEach(msg => {
                appendChatMessage(msg.role, msg.content, false);
            });
            scrollChatToBottom();
        }
    } catch (err) {
        console.error('Failed to load chat history:', err);
    }
}

function scrollChatToBottom() {
    const container = document.getElementById('chat-messages');
    container.scrollTop = container.scrollHeight;
}

function appendChatMessage(role, text, scroll = true) {
    const container = document.getElementById('chat-messages');

    // Remove welcome message if present
    const welcome = container.querySelector('.chat-welcome');
    if (welcome) welcome.remove();

    const msg = document.createElement('div');
    msg.className = `chat-msg chat-msg-${role}`;

    const roleLabel = role === 'user' ? 'You' : 'Berean';
    msg.innerHTML = `
        <div class="chat-role">${roleLabel}</div>
        <div class="chat-text">${text ? renderChatMarkdown(escapeHtml(text)) : ''}</div>
    `;

    container.appendChild(msg);
    if (scroll) scrollChatToBottom();
    return msg;
}

function showChatTyping(show) {
    const typing = document.getElementById('chat-typing');
    typing.style.display = show ? 'flex' : 'none';
    if (show) scrollChatToBottom();
}

function renderChatMarkdown(text) {
    // Simple inline markdown rendering
    return text
        // Headings: ### text -> <h4>text</h4>
        .replace(/^### (.+)$/gm, '<h4>$1</h4>')
        .replace(/^## (.+)$/gm, '<h4>$1</h4>')
        // Bold: **text** -> <strong>text</strong>
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        // Italic: *text* -> <em>text</em>
        .replace(/\*(.+?)\*/g, '<em>$1</em>')
        // Inline code: `text` -> <code>text</code>
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        // Newlines -> <br>
        .replace(/\n/g, '<br>');
}

// === Citation Click-Through Helpers ===

function navigateToVerse(book, chapter, verse, expandDivergence = false) {
    const chapterNum = parseInt(chapter);
    pendingVerseHighlight = { verse, expandDivergence };
    showSection('reader');
    // If already on the right chapter, highlight immediately
    if (readerBook === book && readerChapter === chapterNum) {
        pendingVerseHighlight = null;
        setTimeout(() => highlightVerse(verse, expandDivergence), 100);
    } else {
        loadChapter(book, chapterNum);
    }
}

function highlightVerse(verse, expandDivergence = false) {
    const verseRow = document.querySelector(`.reader-verse-row[data-verse="${verse}"]`);
    if (!verseRow) return;

    verseRow.scrollIntoView({ behavior: 'smooth', block: 'center' });
    verseRow.classList.add('cited-highlight');
    verseRow.addEventListener('animationend', () => {
        verseRow.classList.remove('cited-highlight');
    }, { once: true });

    // Auto-expand divergence panel if requested
    if (expandDivergence) {
        const divDetail = document.getElementById(`reader-div-${verse}`);
        if (divDetail && !divDetail.classList.contains('expanded')) {
            divDetail.classList.add('expanded');
            // Also highlight the divergence panel
            divDetail.classList.add('cited-highlight');
            divDetail.addEventListener('animationend', () => {
                divDetail.classList.remove('cited-highlight');
            }, { once: true });
        }
    }
}

function highlightCanvasNode(nodeId) {
    const nodeInfo = canvasNodes[nodeId];
    if (!nodeInfo) return;

    const container = document.getElementById('canvas-container');
    const nodeEl = nodeInfo.el;

    // Pan canvas to center the node
    container.scrollTo({
        left: nodeInfo.data.x - container.clientWidth / 2 + (nodeInfo.data.width || 280) / 2,
        top: nodeInfo.data.y - container.clientHeight / 2 + 100,
        behavior: 'smooth'
    });

    // Pulse highlight
    nodeEl.classList.add('node-cited');
    nodeEl.addEventListener('animationend', () => {
        nodeEl.classList.remove('node-cited');
    }, { once: true });
}

function parseChatCitations(msgEl) {
    const textEl = msgEl.querySelector('.chat-text');
    if (!textEl) return;

    textEl.innerHTML = textEl.innerHTML
        .replace(/\[verse:([A-Z0-9]+\.\d+\.\d+)\]/g,
            '<a class="citation citation-verse" data-ref="$1" href="#">$1</a>')
        .replace(/\[word:(H\d+|G\d+)\]/g,
            '<a class="citation citation-word" data-strongs="$1" href="#">$1</a>')
        .replace(/\[divergence:([A-Z0-9]+\.\d+\.\d+)\]/g,
            '<a class="citation citation-divergence" data-ref="$1" href="#">$1</a>')
        .replace(/\[doc:(\d+)\]/g,
            '<a class="citation citation-doc" data-docid="$1" href="#">Doc #$1</a>')
        .replace(/\[atc:([^\]]+)\]/g,
            '<a class="citation citation-atc" data-url="$1" href="#">ATC</a>');

    // Click handlers for verse citations -> navigate to Reader, highlight verse
    textEl.querySelectorAll('.citation-verse').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            const ref = el.dataset.ref;
            const parts = ref.split('.');
            if (parts.length === 3) {
                navigateToVerse(parts[0], parts[1], parseInt(parts[2]));
            }
        });
    });

    // Click handlers for word citations -> navigate to Word Study, run search
    textEl.querySelectorAll('.citation-word').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            const strongs = el.dataset.strongs.toUpperCase();
            showSection('word-study');
            document.getElementById('ws-search').value = strongs;
            wsCurrentStrongs = strongs;
            wsCurrentOffset = 0;
            doWordStudy(strongs);
            if (strongs.startsWith('H')) {
                doReverseMap(strongs);
            } else {
                document.getElementById('ws-reverse-map').style.display = 'none';
            }
        });
    });

    // Click handlers for divergence citations -> navigate to Reader, highlight + expand divergence
    textEl.querySelectorAll('.citation-divergence').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            const ref = el.dataset.ref;
            const parts = ref.split('.');
            if (parts.length === 3) {
                navigateToVerse(parts[0], parts[1], parseInt(parts[2]), true);
            }
        });
    });

    // Click handlers for document citations -> open on canvas or show in modal
    textEl.querySelectorAll('.citation-doc').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            const docId = parseInt(el.dataset.docid);

            // Open the document modal
            openDocModal(docId);

            // Check if a node for this document exists on canvas
            const existingNodeId = Object.keys(canvasNodes).find(id => {
                const node = canvasNodes[id];
                return node.data.node_type === 'document' && node.data.reference_id === String(docId);
            });

            if (existingNodeId) {
                // Switch to canvas and highlight the existing node
                showSection('canvas');
                setTimeout(() => highlightCanvasNode(existingNodeId), 300);
            }
        });
    });

    // Click handlers for ATC citations -> open in new tab
    textEl.querySelectorAll('.citation-atc').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            const url = el.dataset.url;
            window.open(url, '_blank');
            showToast('Opening ATC article...');
        });
    });
}

async function sendChatMessage() {
    const input = document.getElementById('chat-input');
    const message = input.value.trim();
    if (!message) return;

    // Check if conversation limit reached
    if (chatTurnsRemaining <= 0) {
        appendChatMessage('assistant', 'This conversation has reached its 5-question limit. Start a new conversation to continue researching.');
        return;
    }

    // Add user message to UI
    appendChatMessage('user', message);
    input.value = '';
    input.style.height = 'auto';

    // Fire discovery for the chat message
    fireDiscovery('chat_message', {message: message});

    // Show typing indicator
    showChatTyping(true);

    // Disable send button while processing
    const sendBtn = document.getElementById('chat-send');
    sendBtn.disabled = true;

    // Use SSE for streaming
    try {
        let url = `/api/chat/stream?message=${encodeURIComponent(message)}&workspace_id=${activeWorkspaceId}`;
        if (currentConversationId) {
            url += `&conversation_id=${currentConversationId}`;
        }
        const eventSource = new EventSource(url);

        let assistantText = '';
        const msgEl = appendChatMessage('assistant', '');
        const textEl = msgEl.querySelector('.chat-text');

        eventSource.onmessage = (event) => {
            if (event.data === '[DONE]') {
                eventSource.close();
                showChatTyping(false);
                sendBtn.disabled = false;
                parseChatCitations(msgEl);
                updateChatTurnsUI();
                return;
            }

            if (event.data.startsWith('ERROR:')) {
                eventSource.close();
                showChatTyping(false);
                sendBtn.disabled = false;
                textEl.innerHTML = `<span style="color: #d9a04a">${escapeHtml(event.data)}</span>`;
                if (!chatLLMAvailable) {
                    fallbackChatContext(message, textEl);
                }
                return;
            }

            // Check for meta event (first event with conversation info)
            if (event.data.startsWith('{')) {
                try {
                    const meta = JSON.parse(event.data);
                    if (meta.meta) {
                        currentConversationId = meta.meta.conversation_id;
                        chatTurnsRemaining = meta.meta.turns_remaining;
                        updateChatTurnsUI();
                        return;
                    }
                } catch (e) {
                    // Not JSON meta, treat as normal text
                }
            }

            assistantText += event.data;
            textEl.innerHTML = renderChatMarkdown(escapeHtml(assistantText));
            scrollChatToBottom();
        };

        eventSource.onerror = () => {
            eventSource.close();
            showChatTyping(false);
            sendBtn.disabled = false;
            if (!assistantText) {
                fallbackChatContext(message, textEl);
            }
        };
    } catch (err) {
        showChatTyping(false);
        sendBtn.disabled = false;
        fallbackChat(message);
    }
}

function updateChatTurnsUI() {
    let indicator = document.getElementById('chat-turns-indicator');
    if (!indicator) {
        // Create the indicator above the input area
        indicator = document.createElement('div');
        indicator.id = 'chat-turns-indicator';
        indicator.style.cssText = 'padding: 0.25rem 0.75rem; font-size: 0.7rem; color: #8a9ab5; text-align: center;';
        const inputArea = document.querySelector('.chat-input-area');
        if (inputArea) inputArea.parentNode.insertBefore(indicator, inputArea);
    }

    if (chatTurnsRemaining <= 0) {
        indicator.innerHTML = '<span style="color: #d9a04a;">Conversation limit reached.</span> <a href="#" id="chat-new-conv" style="color: #4a90d9;">Start new conversation</a>';
        document.getElementById('chat-new-conv')?.addEventListener('click', (e) => {
            e.preventDefault();
            startNewConversation();
        });
        // Disable input
        const input = document.getElementById('chat-input');
        if (input) { input.disabled = true; input.placeholder = 'Start a new conversation to continue'; }
        const sendBtn = document.getElementById('chat-send');
        if (sendBtn) sendBtn.disabled = true;
    } else {
        indicator.textContent = `${chatTurnsRemaining}/${MAX_CHAT_TURNS} questions remaining`;
        const input = document.getElementById('chat-input');
        if (input) { input.disabled = false; input.placeholder = 'Ask about the text...'; }
    }
}

function startNewConversation() {
    currentConversationId = null;
    chatTurnsRemaining = MAX_CHAT_TURNS;
    const container = document.getElementById('chat-messages');
    container.innerHTML = `
        <div class="chat-welcome">
            <p>New conversation started.</p>
            <p class="chat-welcome-hint">Ask about any passage, word, or theological topic.</p>
        </div>
    `;
    updateChatTurnsUI();
    const input = document.getElementById('chat-input');
    if (input) { input.disabled = false; input.focus(); }
}

async function fallbackChat(message) {
    try {
        const body = { message, workspace_id: activeWorkspaceId };
        if (currentConversationId) body.conversation_id = currentConversationId;

        const resp = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        const data = await resp.json();

        if (data.conversation_id) currentConversationId = data.conversation_id;
        if (data.turns_remaining !== undefined) {
            chatTurnsRemaining = data.turns_remaining;
            updateChatTurnsUI();
        }

        if (data.response) {
            const msgEl = appendChatMessage('assistant', data.response);
            parseChatCitations(msgEl);
        } else if (data.error) {
            const msgEl = appendChatMessage('assistant', '');
            const textEl = msgEl.querySelector('.chat-text');
            fallbackChatContext(message, textEl, data.context_summary);
        }
    } catch (err) {
        appendChatMessage('assistant', 'Unable to reach the server. Please check your connection.');
    }
}

function fallbackChatContext(message, textEl, summary) {
    // Show what Berean data was found even without LLM
    let html = '<span style="color: #d9a04a">LLM not available.</span><br>';
    if (summary) {
        if (summary.references_found && summary.references_found.length > 0) {
            html += `<br>References found: ${summary.references_found.map(r => `<a class="citation citation-verse" data-ref="${escapeHtml(r)}" href="#">${escapeHtml(r)}</a>`).join(', ')}`;
        }
        if (summary.atc_count > 0) {
            html += `<br>ATC results: ${summary.atc_count} matches`;
        }
        if (summary.doc_count > 0) {
            html += `<br>Document results: ${summary.doc_count} matches`;
        }
    }
    html += '<br><br>Start Ollama or configure your LLM in config.toml to enable chat responses.';
    textEl.innerHTML = html;
}

async function clearChatHistory() {
    startNewConversation();
}

async function loadConversationList() {
    try {
        const resp = await fetch(`/api/conversations?workspace_id=${activeWorkspaceId}&limit=20`);
        const conversations = await resp.json();
        showConversationPicker(conversations);
    } catch (err) {
        console.error('Failed to load conversations:', err);
    }
}

async function loadConversation(convId) {
    try {
        const resp = await fetch(`/api/conversations/${convId}/messages`);
        const data = await resp.json();

        currentConversationId = data.conversation_id;
        chatTurnsRemaining = data.turns_remaining;

        // Clear and re-render messages
        const container = document.getElementById('chat-messages');
        container.innerHTML = '';

        data.messages.forEach(msg => {
            const msgEl = appendChatMessage(msg.role, msg.content);
            if (msg.role === 'assistant') parseChatCitations(msgEl);
        });

        updateChatTurnsUI();
        hideConversationPicker();
        scrollChatToBottom();
    } catch (err) {
        console.error('Failed to load conversation:', err);
    }
}

function showConversationPicker(conversations) {
    // Remove existing picker
    hideConversationPicker();

    const picker = document.createElement('div');
    picker.id = 'conversation-picker';
    picker.style.cssText = 'position: absolute; top: 2.5rem; right: 0; left: 0; background: #1a1f2e; border: 1px solid #2a3040; border-radius: 0 0 6px 6px; z-index: 1000; max-height: 300px; overflow-y: auto; box-shadow: 0 4px 12px rgba(0,0,0,0.5);';

    // New conversation option
    const newBtn = document.createElement('div');
    newBtn.style.cssText = 'padding: 0.6rem 0.75rem; cursor: pointer; border-bottom: 1px solid #2a3040; color: #4a90d9; font-size: 0.8rem; font-weight: 600;';
    newBtn.textContent = '+ New conversation';
    newBtn.addEventListener('click', () => { startNewConversation(); hideConversationPicker(); });
    picker.appendChild(newBtn);

    if (conversations.length === 0) {
        const empty = document.createElement('div');
        empty.style.cssText = 'padding: 0.75rem; color: #666; font-size: 0.75rem; text-align: center;';
        empty.textContent = 'No previous conversations';
        picker.appendChild(empty);
    } else {
        conversations.forEach(conv => {
            const item = document.createElement('div');
            item.style.cssText = 'padding: 0.5rem 0.75rem; cursor: pointer; border-bottom: 1px solid #1e2535; font-size: 0.75rem;';
            item.addEventListener('mouseenter', () => item.style.background = '#252b3d');
            item.addEventListener('mouseleave', () => item.style.background = 'transparent');

            const title = document.createElement('div');
            title.style.cssText = 'color: #c8d0e0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;';
            title.textContent = conv.title || 'Untitled';
            item.appendChild(title);

            const meta = document.createElement('div');
            meta.style.cssText = 'color: #5a6a80; font-size: 0.65rem; margin-top: 2px;';
            const date = new Date(conv.updated_at).toLocaleDateString();
            meta.textContent = `${conv.user_turns}/${MAX_CHAT_TURNS} questions \u00B7 ${date}`;
            item.appendChild(meta);

            const isActive = conv.id === currentConversationId;
            if (isActive) item.style.borderLeft = '3px solid #4a90d9';

            item.addEventListener('click', () => loadConversation(conv.id));
            picker.appendChild(item);
        });
    }

    // Insert into chat panel (positioned relative to panel so it doesn't get clipped)
    const chatPanel = document.getElementById('chat-panel');
    if (chatPanel) {
        chatPanel.style.position = 'relative';
        chatPanel.appendChild(picker);
    }
}

function hideConversationPicker() {
    const existing = document.getElementById('conversation-picker');
    if (existing) existing.remove();
}

// Chat event listeners
document.getElementById('chat-new-btn').addEventListener('click', () => {
    startNewConversation();
});

document.getElementById('chat-send').addEventListener('click', sendChatMessage);

document.getElementById('chat-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendChatMessage();
    }
});

// Auto-resize textarea
document.getElementById('chat-input').addEventListener('input', (e) => {
    const textarea = e.target;
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 120) + 'px';
});

document.getElementById('chat-clear').addEventListener('click', () => {
    // Toggle conversation picker (shows history + new conversation option)
    const existing = document.getElementById('conversation-picker');
    if (existing) {
        hideConversationPicker();
    } else {
        loadConversationList();
    }
});


// === Investigation Canvas ===

let canvasNodes = {};           // {id: {el, data}}
let canvasConnectionsData = []; // cached connection array
let canvasZoom = 1.0;
let canvasDragging = null;      // {nodeId, offsetX, offsetY}
let canvasPanning = null;       // {startX, startY, scrollLeft, scrollTop}
let connectingFrom = null;      // node ID when drawing a connection
let canvasCurrentWorkspace = 1;
let canvasLoaded = false;
let canvasSaveTimeout = null;

async function loadCanvasWorkspaces() {
    try {
        const resp = await fetch('/api/workspaces');
        const workspaces = await resp.json();
        const select = document.getElementById('canvas-workspace-select');
        select.innerHTML = '';
        workspaces.forEach(ws => {
            const opt = document.createElement('option');
            opt.value = ws.id;
            opt.textContent = ws.name;
            if (ws.id === canvasCurrentWorkspace) opt.selected = true;
            select.appendChild(opt);
        });
    } catch (err) {
        console.error('Failed to load workspaces:', err);
    }
}

document.getElementById('canvas-workspace-select').addEventListener('change', (e) => {
    canvasCurrentWorkspace = parseInt(e.target.value);
    loadCanvas(canvasCurrentWorkspace);
});

async function loadCanvas(workspaceId) {
    try {
        const resp = await fetch(`/api/canvas/${workspaceId}/nodes`);
        const data = await resp.json();
        renderCanvas(data.nodes, data.connections);
    } catch (err) {
        console.error('Failed to load canvas:', err);
    }
}

function renderCanvas(nodes, connections) {
    const container = document.getElementById('canvas-nodes');
    container.innerHTML = '';
    canvasNodes = {};

    nodes.forEach(node => {
        const el = createNodeElement(node);
        container.appendChild(el);
        canvasNodes[node.id] = { el, data: node };
    });

    canvasConnectionsData = connections || [];
    renderCanvasConnections();
}

function createNodeElement(node) {
    const el = document.createElement('div');
    el.className = `canvas-node canvas-node-${node.node_type}`;
    el.dataset.nodeId = node.id;
    el.style.left = `${node.x}px`;
    el.style.top = `${node.y}px`;
    el.style.width = `${node.width || 280}px`;

    const content = typeof node.content === 'string' ? JSON.parse(node.content) : node.content;

    el.innerHTML = `
        <div class="node-header" data-node-id="${node.id}">
            <span class="node-type-badge">${escapeHtml(node.node_type)}</span>
            <span class="node-title">${escapeHtml(content.title || '')}</span>
            <div class="node-actions">
                <button class="node-connect-btn" data-node-id="${node.id}" title="Draw connection">&#10230;</button>
                <button class="node-delete-btn" data-node-id="${node.id}" title="Delete">&times;</button>
            </div>
        </div>
        <div class="node-body" data-node-id="${node.id}">${escapeHtml(content.body || '').substring(0, 500)}</div>
    `;

    // Drag via header
    const header = el.querySelector('.node-header');
    header.addEventListener('mousedown', (e) => {
        if (e.target.tagName === 'BUTTON') return;
        const rect = document.getElementById('canvas-container').getBoundingClientRect();
        canvasDragging = {
            nodeId: node.id,
            offsetX: e.clientX / canvasZoom - node.x,
            offsetY: e.clientY / canvasZoom - node.y,
            scrollLeft: document.getElementById('canvas-container').scrollLeft,
            scrollTop: document.getElementById('canvas-container').scrollTop,
        };
        el.style.zIndex = '1000';
        el.classList.add('dragging');
        e.preventDefault();
    });

    // Delete handler
    el.querySelector('.node-delete-btn').addEventListener('click', () => {
        deleteCanvasNode(node.id);
    });

    // Connect handler
    el.querySelector('.node-connect-btn').addEventListener('click', () => {
        if (connectingFrom === null) {
            connectingFrom = node.id;
            el.classList.add('connecting');
            document.getElementById('canvas-cancel-connect').style.display = 'inline-flex';
        } else if (connectingFrom !== node.id) {
            createCanvasConnection(connectingFrom, node.id);
            cancelCanvasConnect();
        }
    });

    // Double-click body to edit (note nodes)
    el.querySelector('.node-body').addEventListener('dblclick', (e) => {
        const bodyEl = e.currentTarget;
        if (bodyEl.contentEditable === 'true') return;
        bodyEl.contentEditable = 'true';
        bodyEl.classList.add('editing');
        bodyEl.focus();

        const saveEdit = () => {
            bodyEl.contentEditable = 'false';
            bodyEl.classList.remove('editing');
            const newBody = bodyEl.textContent.trim();
            const nodeData = canvasNodes[node.id]?.data;
            if (nodeData) {
                const currentContent = typeof nodeData.content === 'string'
                    ? JSON.parse(nodeData.content) : nodeData.content;
                currentContent.body = newBody;
                nodeData.content = currentContent;
                saveCanvasNodeContent(node.id, currentContent);
            }
        };

        bodyEl.addEventListener('blur', saveEdit, { once: true });
        bodyEl.addEventListener('keydown', (ke) => {
            if (ke.key === 'Escape') {
                bodyEl.blur();
            }
        });
    });

    return el;
}

// Mouse move handler for node dragging + canvas panning
document.addEventListener('mousemove', (e) => {
    // Pan canvas
    if (canvasPanning) {
        const container = document.getElementById('canvas-container');
        container.scrollLeft = canvasPanning.scrollLeft - (e.clientX - canvasPanning.startX);
        container.scrollTop  = canvasPanning.scrollTop  - (e.clientY - canvasPanning.startY);
        return; // don't process node drag while panning
    }

    if (!canvasDragging) return;

    const { nodeId, offsetX, offsetY } = canvasDragging;
    const container = document.getElementById('canvas-container');
    const newX = Math.max(0, e.clientX / canvasZoom - offsetX + (container.scrollLeft - canvasDragging.scrollLeft) / canvasZoom);
    const newY = Math.max(0, e.clientY / canvasZoom - offsetY + (container.scrollTop - canvasDragging.scrollTop) / canvasZoom);

    const nodeInfo = canvasNodes[nodeId];
    if (!nodeInfo) return;
    nodeInfo.el.style.left = `${newX}px`;
    nodeInfo.el.style.top = `${newY}px`;
    nodeInfo.data.x = newX;
    nodeInfo.data.y = newY;
    renderCanvasConnections();
});

document.addEventListener('mouseup', () => {
    // End pan
    if (canvasPanning) {
        canvasPanning = null;
        const container = document.getElementById('canvas-container');
        container.classList.remove('panning');
    }

    if (!canvasDragging) return;
    const { nodeId } = canvasDragging;
    const nodeInfo = canvasNodes[nodeId];
    if (nodeInfo) {
        nodeInfo.el.style.zIndex = '';
        nodeInfo.el.classList.remove('dragging');
        saveCanvasNodePosition(nodeId, nodeInfo.data.x, nodeInfo.data.y);
    }
    canvasDragging = null;
});

function saveCanvasNodePosition(nodeId, x, y) {
    clearTimeout(canvasSaveTimeout);
    canvasSaveTimeout = setTimeout(async () => {
        try {
            await fetch(`/api/canvas/${canvasCurrentWorkspace}/nodes/${nodeId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ x: Math.round(x), y: Math.round(y) }),
            });
        } catch (err) {
            console.error('Failed to save node position:', err);
        }
    }, 300);
}

async function saveCanvasNodeContent(nodeId, content) {
    try {
        await fetch(`/api/canvas/${canvasCurrentWorkspace}/nodes/${nodeId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ content }),
        });
    } catch (err) {
        console.error('Failed to save node content:', err);
    }
}

function renderCanvasConnections() {
    const svg = document.getElementById('canvas-connections');
    // Keep the defs element
    const defs = svg.querySelector('defs');
    svg.innerHTML = '';
    if (defs) svg.appendChild(defs);

    (canvasConnectionsData || []).forEach(conn => {
        const fromNode = canvasNodes[conn.from_node_id];
        const toNode = canvasNodes[conn.to_node_id];
        if (!fromNode || !toNode) return;

        const fromX = fromNode.data.x + (fromNode.data.width || 280) / 2;
        const fromY = fromNode.data.y + 20;
        const toX = toNode.data.x + (toNode.data.width || 280) / 2;
        const toY = toNode.data.y + 20;

        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        line.setAttribute('x1', fromX);
        line.setAttribute('y1', fromY);
        line.setAttribute('x2', toX);
        line.setAttribute('y2', toY);
        line.setAttribute('stroke', conn.color || '#cc0000');
        line.setAttribute('stroke-width', '2');
        line.setAttribute('marker-end', 'url(#arrowhead)');
        line.setAttribute('data-conn-id', conn.id);
        line.classList.add('canvas-connection-line');
        svg.appendChild(line);

        // Label
        if (conn.label) {
            const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            text.setAttribute('x', (fromX + toX) / 2);
            text.setAttribute('y', (fromY + toY) / 2 - 8);
            text.setAttribute('text-anchor', 'middle');
            text.setAttribute('class', 'connection-label');
            text.textContent = conn.label;
            svg.appendChild(text);
        }

        // Click to delete connection
        line.addEventListener('dblclick', async () => {
            if (!confirm('Delete this connection?')) return;
            try {
                await fetch(`/api/canvas/${canvasCurrentWorkspace}/connections/${conn.id}`, { method: 'DELETE' });
                canvasConnectionsData = canvasConnectionsData.filter(c => c.id !== conn.id);
                renderCanvasConnections();
            } catch (err) {
                console.error('Failed to delete connection:', err);
            }
        });
    });
}

// Add note button
document.getElementById('canvas-add-note').addEventListener('click', async () => {
    const title = prompt('Note title:');
    if (!title) return;
    try {
        const container = document.getElementById('canvas-container');
        const resp = await fetch(`/api/canvas/${canvasCurrentWorkspace}/nodes`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                node_type: 'note',
                content: { title, body: '' },
                x: 100 + Math.round(Math.random() * 400) + container.scrollLeft,
                y: 100 + Math.round(Math.random() * 300) + container.scrollTop,
            }),
        });
        if (resp.ok) {
            loadCanvas(canvasCurrentWorkspace);
            showToast('Note added');
        }
    } catch (err) {
        console.error('Failed to add note:', err);
    }
});

async function deleteCanvasNode(nodeId) {
    if (!confirm('Delete this node?')) return;
    try {
        await fetch(`/api/canvas/${canvasCurrentWorkspace}/nodes/${nodeId}`, { method: 'DELETE' });
        loadCanvas(canvasCurrentWorkspace);
        showToast('Node deleted');
    } catch (err) {
        console.error('Failed to delete node:', err);
    }
}

async function createCanvasConnection(fromId, toId) {
    const label = prompt('Connection label (optional):') || null;
    try {
        const resp = await fetch(`/api/canvas/${canvasCurrentWorkspace}/connections`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ from_node_id: fromId, to_node_id: toId, label }),
        });
        if (resp.ok) {
            loadCanvas(canvasCurrentWorkspace);
            showToast('Connection added');
        }
    } catch (err) {
        console.error('Failed to create connection:', err);
    }
}

function cancelCanvasConnect() {
    if (connectingFrom !== null) {
        const el = document.querySelector('.canvas-node.connecting');
        if (el) el.classList.remove('connecting');
        connectingFrom = null;
        document.getElementById('canvas-cancel-connect').style.display = 'none';
    }
}

document.getElementById('canvas-cancel-connect').addEventListener('click', cancelCanvasConnect);

// Zoom controls
document.getElementById('canvas-zoom-in').addEventListener('click', () => {
    canvasZoom = Math.min(canvasZoom * 1.2, 3.0);
    applyCanvasZoom();
});
document.getElementById('canvas-zoom-out').addEventListener('click', () => {
    canvasZoom = Math.max(canvasZoom / 1.2, 0.3);
    applyCanvasZoom();
});
document.getElementById('canvas-zoom-reset').addEventListener('click', () => {
    canvasZoom = 1.0;
    applyCanvasZoom();
});

function applyCanvasZoom() {
    const nodesContainer = document.getElementById('canvas-nodes');
    nodesContainer.style.transform = `scale(${canvasZoom})`;
    nodesContainer.style.transformOrigin = '0 0';
    const svg = document.getElementById('canvas-connections');
    svg.style.transform = `scale(${canvasZoom})`;
    svg.style.transformOrigin = '0 0';
    document.getElementById('canvas-zoom-level').textContent = `${Math.round(canvasZoom * 100)}%`;
}

// Canvas pan: hold LMB on empty space and drag to scroll
document.getElementById('canvas-container').addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;                       // LMB only
    if (e.target.closest('.canvas-node')) return;     // ignore clicks on nodes
    if (connectingFrom !== null) return;              // ignore during connection drawing

    const container = e.currentTarget;
    canvasPanning = {
        startX: e.clientX,
        startY: e.clientY,
        scrollLeft: container.scrollLeft,
        scrollTop: container.scrollTop,
    };
    container.classList.add('panning');
    e.preventDefault();
});

// Ctrl+wheel: zoom toward mouse cursor
document.getElementById('canvas-container').addEventListener('wheel', (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();

    const container = document.getElementById('canvas-container');
    const rect = container.getBoundingClientRect();

    // Mouse position relative to container viewport
    const mouseX = e.clientX - rect.left;
    const mouseY = e.clientY - rect.top;

    // Canvas-space point under cursor before zoom
    const canvasX = (container.scrollLeft + mouseX) / canvasZoom;
    const canvasY = (container.scrollTop + mouseY) / canvasZoom;

    const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
    canvasZoom = Math.min(Math.max(canvasZoom * factor, 0.2), 3.0);
    applyCanvasZoom();

    // Re-center on the same canvas point
    container.scrollLeft = canvasX * canvasZoom - mouseX;
    container.scrollTop  = canvasY * canvasZoom - mouseY;
}, { passive: false });

// Pin to Canvas: generic function callable from other tabs
async function pinToCanvas(nodeType, content, referenceId) {
    const container = document.getElementById('canvas-container');
    try {
        const resp = await fetch(`/api/canvas/${canvasCurrentWorkspace}/nodes`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                node_type: nodeType,
                content: content,
                reference_id: referenceId || null,
                x: 100 + Math.round(Math.random() * 400),
                y: 100 + Math.round(Math.random() * 300),
            }),
        });
        if (resp.ok) {
            showToast('Pinned to Canvas');
            // Reload canvas if currently visible
            if (document.getElementById('section-canvas').style.display !== 'none') {
                loadCanvas(canvasCurrentWorkspace);
            } else {
                canvasLoaded = false; // Force reload on next visit
            }
        }
    } catch (err) {
        showToast('Failed to pin: ' + err.message);
    }
}


// === Pin to Canvas button handlers ===

// Pin verse from Parallel Lookup
document.getElementById('pin-verse-btn').addEventListener('click', () => {
    if (!lastLookupData || !lastLookupRef) {
        showToast('No verse loaded to pin');
        return;
    }
    const d = lastLookupData;
    const mtText = d.mt ? d.mt.hebrew || '' : '';
    const lxxText = d.lxx ? d.lxx.greek || '' : '';
    const body = [];
    if (mtText) body.push('MT: ' + mtText);
    if (lxxText) body.push('LXX: ' + lxxText);
    const translations = (d.translations || []).map(t => `${t.translation_id}: ${t.verse_text}`).slice(0, 3);
    body.push(...translations);
    pinToCanvas('verse', {
        title: lastLookupRef,
        body: body.join('\n'),
    }, lastLookupRef);
});

// Pin divergence from Parallel Lookup
document.getElementById('pin-divergence-btn').addEventListener('click', () => {
    if (!lastLookupData || !lastLookupData.divergence) {
        showToast('No divergence data to pin');
        return;
    }
    const div = lastLookupData.divergence;
    const body = [
        'MT: ' + (div.mt_reading || ''),
        'LXX: ' + (div.lxx_reading || ''),
    ];
    if (div.dss_witness) body.push('DSS: ' + div.dss_witness);
    if (div.scholarly_consensus) body.push('Consensus: ' + div.scholarly_consensus);
    pinToCanvas('divergence', {
        title: div.reference || lastLookupRef,
        body: body.join('\n'),
        category: div.category,
    }, div.reference || lastLookupRef);
});

// Pin word study
document.getElementById('pin-wordstudy-btn').addEventListener('click', () => {
    if (!wsCurrentStrongs) {
        showToast('No word study loaded to pin');
        return;
    }
    const headerText = document.getElementById('ws-header').textContent || wsCurrentStrongs;
    pinToCanvas('note', {
        title: wsCurrentStrongs + ' Word Study',
        body: headerText,
    }, wsCurrentStrongs);
});

// Pin document from modal
document.getElementById('doc-modal-pin').addEventListener('click', () => {
    const title = document.getElementById('doc-modal-title').textContent;
    const text = document.getElementById('doc-modal-text').textContent;
    if (!title || title === 'Loading...') {
        showToast('No document loaded to pin');
        return;
    }
    pinToCanvas('document', {
        title: title,
        body: text.substring(0, 500),
    }, null);
});


// === Serendipity Engine (Discovery) ===

let discoveriesExpanded = true;

async function fireDiscovery(actionType, context) {
    // Non-blocking — fire and forget
    try {
        const resp = await fetch('/api/discover', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                action_type: actionType,
                context: context,
                workspace_id: activeWorkspaceId
            })
        });
        const data = await resp.json();
        if (data.discoveries && data.discoveries.length > 0) {
            renderDiscoveries(data.discoveries);
        }
    } catch (e) {
        // Silently ignore — discovery is optional
    }
}

function renderDiscoveries(discoveries) {
    const panel = document.getElementById('discoveries-panel');
    const list = document.getElementById('discoveries-list');
    const badge = document.getElementById('discoveries-badge');

    panel.style.display = 'flex';
    badge.textContent = discoveries.length;

    list.innerHTML = discoveries.map(d => `
        <div class="discovery-card" data-source-type="${escapeHtml(d.source_type)}" data-source-id="${escapeHtml(d.source_id)}">
            <div class="discovery-header">
                <span class="discovery-type discovery-type-${escapeHtml(d.source_type)}">${escapeHtml(d.source_type)}</span>
                <span class="discovery-workspace">${escapeHtml(d.source_workspace)}</span>
                <span class="discovery-score">${Math.round(d.score * 100)}%</span>
                <button class="discovery-dismiss" title="Dismiss">&times;</button>
            </div>
            <div class="discovery-title">${escapeHtml(d.title)}</div>
            <div class="discovery-snippet">${escapeHtml(d.snippet)}</div>
            <div class="discovery-why">${escapeHtml(d.why)}</div>
            <div class="discovery-actions">
                <button class="discovery-pin" title="Pin to canvas">Pin</button>
            </div>
        </div>
    `).join('');

    // Dismiss handler
    list.querySelectorAll('.discovery-dismiss').forEach(btn => {
        btn.addEventListener('click', async (e) => {
            const card = e.target.closest('.discovery-card');
            try {
                await fetch('/api/discover/dismiss', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        source_type: card.dataset.sourceType,
                        source_id: card.dataset.sourceId,
                        workspace_id: activeWorkspaceId
                    })
                });
            } catch (err) { /* ignore */ }
            card.remove();
            badge.textContent = list.children.length;
            if (list.children.length === 0) panel.style.display = 'none';
        });
    });

    // Pin to canvas handler
    list.querySelectorAll('.discovery-pin').forEach(btn => {
        btn.addEventListener('click', async (e) => {
            const card = e.target.closest('.discovery-card');
            const title = card.querySelector('.discovery-title').textContent;
            const snippet = card.querySelector('.discovery-snippet').textContent;
            const sourceType = card.dataset.sourceType;

            const nodeType = sourceType === 'atc' ? 'atc' : sourceType === 'document' ? 'document' : 'note';
            try {
                await fetch('/api/canvas/1/nodes', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        node_type: nodeType,
                        content: {title: 'Discovery: ' + title, body: snippet},
                        x: 100 + Math.random() * 400,
                        y: 100 + Math.random() * 300
                    })
                });
                showSection('canvas');
                loadCanvas(1);
            } catch (err) { /* ignore */ }
        });
    });
}

// Toggle discoveries panel expand/collapse
document.getElementById('discoveries-header').addEventListener('click', () => {
    const list = document.getElementById('discoveries-list');
    const toggleBtn = document.getElementById('discoveries-toggle');
    discoveriesExpanded = !discoveriesExpanded;
    if (discoveriesExpanded) {
        list.classList.remove('collapsed');
        toggleBtn.classList.remove('collapsed');
    } else {
        list.classList.add('collapsed');
        toggleBtn.classList.add('collapsed');
    }
});


// === Panel Resize Handles ===

(function initResizeHandles() {
    const sidebar = document.getElementById('sidebar');
    const chatPanel = document.getElementById('chat-panel');
    const leftHandle = document.getElementById('resize-left');
    const rightHandle = document.getElementById('resize-right');

    function setupResize(handle, getTarget, getSide) {
        let startX, startWidth;

        handle.addEventListener('mousedown', (e) => {
            e.preventDefault();
            const target = getTarget();
            if (!target || target.classList.contains('collapsed')) return;

            startX = e.clientX;
            startWidth = target.getBoundingClientRect().width;
            handle.classList.add('active');
            document.body.style.cursor = 'col-resize';
            document.body.style.userSelect = 'none';

            function onMouseMove(e) {
                const delta = e.clientX - startX;
                const side = getSide();
                const newWidth = side === 'left'
                    ? Math.max(150, Math.min(600, startWidth + delta))
                    : Math.max(200, Math.min(700, startWidth - delta));
                target.style.width = newWidth + 'px';
                target.style.minWidth = newWidth + 'px';
            }

            function onMouseUp() {
                handle.classList.remove('active');
                document.body.style.cursor = '';
                document.body.style.userSelect = '';
                document.removeEventListener('mousemove', onMouseMove);
                document.removeEventListener('mouseup', onMouseUp);
            }

            document.addEventListener('mousemove', onMouseMove);
            document.addEventListener('mouseup', onMouseUp);
        });
    }

    setupResize(leftHandle, () => sidebar, () => 'left');
    setupResize(rightHandle, () => chatPanel, () => 'right');
})();


// === Workspace Management ===

async function loadWorkspaces() {
    try {
        const resp = await fetch('/api/workspaces');
        const workspaces = await resp.json();
        const select = document.getElementById('workspace-select');
        select.innerHTML = '';
        workspaces.forEach(ws => {
            const opt = document.createElement('option');
            opt.value = ws.id;
            opt.textContent = ws.name;
            if (ws.id === activeWorkspaceId) opt.selected = true;
            select.appendChild(opt);
        });
    } catch (err) {
        console.error('Failed to load workspaces:', err);
    }
}

function switchWorkspace(wsId) {
    activeWorkspaceId = wsId;
    // Reset conversation state
    currentConversationId = null;
    chatTurnsRemaining = MAX_CHAT_TURNS;
    // Reload workspace-scoped data
    loadDocuments();
    loadChatHistory();
    startNewConversation();
}

document.getElementById('workspace-select').addEventListener('change', (e) => {
    switchWorkspace(parseInt(e.target.value));
});

document.getElementById('workspace-new').addEventListener('click', () => {
    const switcher = document.querySelector('.workspace-switcher');
    // If input already showing, ignore
    if (document.getElementById('workspace-name-input')) return;

    const input = document.createElement('input');
    input.id = 'workspace-name-input';
    input.type = 'text';
    input.placeholder = 'Workspace name...';
    input.style.cssText = 'background: #1a1f2e; color: #c8d0e0; border: 1px solid #4a90d9; border-radius: 4px; padding: 0.25rem 0.5rem; font-size: 0.75rem; width: 140px; outline: none;';
    switcher.appendChild(input);
    input.focus();

    async function createWorkspace() {
        const name = input.value.trim();
        input.remove();
        if (!name) return;
        try {
            const resp = await fetch('/api/workspaces', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name }),
            });
            const ws = await resp.json();
            await loadWorkspaces();
            document.getElementById('workspace-select').value = ws.id;
            switchWorkspace(ws.id);
        } catch (err) {
            console.error('Failed to create workspace:', err);
        }
    }

    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') createWorkspace();
        if (e.key === 'Escape') input.remove();
    });
    input.addEventListener('blur', createWorkspace);
});

// === Init ===

document.addEventListener('DOMContentLoaded', () => {
    loadWorkspaces();
    loadDivergenceBrowser();
    loadBooks();
    loadStats();
    loadDocuments();
    checkChatStatus();
    loadChatHistory();
    // Show Reader tab by default
    showSection('reader');
});
