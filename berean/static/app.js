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

// === Init ===

document.addEventListener('DOMContentLoaded', () => {
    loadDivergenceBrowser();
});
