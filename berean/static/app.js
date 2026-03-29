// Berean Web UI — Bible Evidence & Research Analysis Network

let currentLang = 'pl';  // Default language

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
        renderResults(data);
        document.getElementById('results').style.display = 'block';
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
            doLookup(d.reference);
            window.scrollTo({ top: 0, behavior: 'smooth' });
        });
        tr.innerHTML = `<td>${escapeHtml(d.reference)}</td><td>${escapeHtml(d.category)}</td><td>${escapeHtml(d.mt_reading || '')}</td><td>${escapeHtml(d.lxx_reading || '')}</td>`;
        tbody.appendChild(tr);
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
    document.getElementById('section-' + section).style.display = 'block';

    document.querySelectorAll('.nav-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelector(`.nav-btn[data-section="${section}"]`).classList.add('active');

    // Load data on first visit
    if (section === 'word-study' && !wsConceptsLoaded) {
        loadConcepts();
    }
    if (section === 'claims' && !claimsLoaded) {
        loadClaims();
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

    // Auto-detect: H/G prefix → word study, text → concept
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
        // Treat as concept name
        doConceptStudy(query);
    }
});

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

// ATC placeholder
document.getElementById('ws-atc-btn').addEventListener('click', () => {
    showToast('ATC integration coming soon');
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


// === Init ===

document.addEventListener('DOMContentLoaded', () => {
    loadDivergenceBrowser();
});
