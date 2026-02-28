/**
 * Weekly Prediction Page
 * Renders next-week forecasts and per-model weekly metrics.
 */

const API_BASE = window.location.pathname.startsWith('/nirmal') ? '/nirmal' : '';

function normalizeSymbol(raw) {
    const symbol = (raw || '').trim().toUpperCase();
    if (!symbol || symbol.length > 10 || !/^[A-Z0-9.-]+$/.test(symbol)) {
        return null;
    }
    return symbol;
}

function getSymbolFromPathname() {
    const parts = window.location.pathname.split('/').filter(Boolean);
    if (parts.length === 0) return null;

    if (parts[0] === 'nirmal') {
        if (parts.length >= 3 && parts[2] === 'weekly') {
            return normalizeSymbol(parts[1]);
        }
        return null;
    }

    if (parts[0] === 'api' || parts[0] === 'weekly') return null;
    if (parts.length >= 2 && parts[1] === 'weekly') {
        return normalizeSymbol(parts[0]);
    }
    return parts.length === 1 ? normalizeSymbol(parts[0]) : null;
}

function getInitialSymbol() {
    const fromPath = getSymbolFromPathname();
    if (fromPath) return fromPath;
    const query = normalizeSymbol(new URLSearchParams(window.location.search).get('symbol'));
    if (query) return query;
    return normalizeSymbol(window.DEFAULT_SYMBOL) || 'SPY';
}

function buildApiUrl(endpoint, symbol) {
    const encoded = encodeURIComponent(symbol);
    const usePathSymbolRoutes = Boolean(getSymbolFromPathname());
    if (usePathSymbolRoutes) {
        return `${API_BASE}/${encoded}/api/${endpoint}`;
    }
    return `${API_BASE}/api/${endpoint}?symbol=${encoded}`;
}

function buildDashboardUrl(symbol) {
    const encoded = encodeURIComponent(symbol);
    return API_BASE ? `${API_BASE}/${encoded}` : `/${encoded}`;
}

function buildWeeklyUrl(symbol) {
    const encoded = encodeURIComponent(symbol);
    return API_BASE ? `${API_BASE}/${encoded}/weekly` : `/${encoded}/weekly`;
}

const state = {
    symbol: getInitialSymbol()
};

const elements = {
    symbolForm: document.getElementById('symbolForm'),
    symbolInput: document.getElementById('symbolInput'),
    weeklySymbolTitle: document.getElementById('weeklySymbolTitle'),
    weeklySubtitle: document.getElementById('weeklySubtitle'),
    backToDashboardBtn: document.getElementById('backToDashboardBtn'),
    nextWeekAvgClose: document.getElementById('nextWeekAvgClose'),
    nextWeekAvgHigh: document.getElementById('nextWeekAvgHigh'),
    nextWeekAvgLow: document.getElementById('nextWeekAvgLow'),
    selectedModelClose: document.getElementById('selectedModelClose'),
    selectedModelHigh: document.getElementById('selectedModelHigh'),
    selectedModelLow: document.getElementById('selectedModelLow'),
    closeR2Info: document.getElementById('closeR2Info'),
    highR2Info: document.getElementById('highR2Info'),
    lowR2Info: document.getElementById('lowR2Info'),
    weeklyConfidence: document.getElementById('weeklyConfidence'),
    weeklyCommonR2: document.getElementById('weeklyCommonR2'),
    selectedModelSummary: document.getElementById('selectedModelSummary'),
    weeklyModelsBody: document.getElementById('weeklyModelsBody'),
    xgboostSkipNote: document.getElementById('xgboostSkipNote')
};

function formatMoney(value) {
    if (typeof value !== 'number' || !Number.isFinite(value)) return '--';
    return `$${value.toFixed(2)}`;
}

function formatMetric(value) {
    if (typeof value !== 'number' || !Number.isFinite(value)) return '--';
    return `${(value * 100).toFixed(1)}%`;
}

function formatR2(value) {
    if (typeof value !== 'number' || !Number.isFinite(value)) return '--';
    return value.toFixed(3);
}

function updateHeader() {
    elements.weeklySymbolTitle.textContent = `${state.symbol} Weekly Prediction`;
    elements.weeklySubtitle.textContent = `${state.symbol} Weekly Model Forecast`;
}

function syncWeeklyPath() {
    if (window.history && window.history.replaceState) {
        const next = buildWeeklyUrl(state.symbol);
        if (window.location.pathname !== next) {
            window.history.replaceState({}, '', next);
        }
    }
}

function renderModels(models) {
    const modelOrder = ['Linear', 'Ridge', 'RandomForest', 'XGBoost'];
    const rows = [];

    modelOrder.forEach((name) => {
        const model = models ? models[name] : null;
        if (!model) {
            rows.push(
                `<tr><td>${name}</td><td colspan="3">Skipped / unavailable</td></tr>`
            );
            return;
        }
        rows.push(
            `<tr>
                <td>${name}</td>
                <td>${formatMoney(model.pred_close)}</td>
                <td>${formatMoney(model.pred_high)}</td>
                <td>${formatMoney(model.pred_low)}</td>
            </tr>`
        );
    });

    elements.weeklyModelsBody.innerHTML = rows.join('');
}

async function loadWeeklyPrediction() {
    try {
        const url = buildApiUrl('predict_weekly', state.symbol);
        console.log(`🗓️ Weekly request URL: ${url}`);
        const response = await fetch(url, { cache: 'no-store' });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || `HTTP ${response.status}`);
        }

        if (typeof data.symbol === 'string' && data.symbol.trim()) {
            state.symbol = data.symbol.toUpperCase();
            elements.symbolInput.value = state.symbol;
            syncWeeklyPath();
        }

        updateHeader();
        elements.nextWeekAvgClose.textContent = formatMoney(data.best_predictions?.next_week_avg_close);
        elements.nextWeekAvgHigh.textContent = formatMoney(data.best_predictions?.next_week_avg_high);
        elements.nextWeekAvgLow.textContent = formatMoney(data.best_predictions?.next_week_avg_low);
        
        elements.selectedModelClose.textContent = `Selected Model (Close): ${data.selected_models?.close_model || '--'}`;
        elements.selectedModelHigh.textContent = `Selected Model (High): ${data.selected_models?.high_model || '--'}`;
        elements.selectedModelLow.textContent = `Selected Model (Low): ${data.selected_models?.low_model || '--'}`;
        elements.closeR2Info.textContent = `R²: ${formatR2(data.selected_models?.close_r2)}`;
        elements.highR2Info.textContent = `R²: ${formatR2(data.selected_models?.high_r2)}`;
        elements.lowR2Info.textContent = `R²: ${formatR2(data.selected_models?.low_r2)}`;
        elements.weeklyConfidence.textContent = `Forecast Week: ${data.forecast_week_label || '--'}`;
        elements.weeklyCommonR2.textContent = `Average Confidence: ${formatMetric(data.selected_models?.common_r2)}`;
        elements.selectedModelSummary.textContent = `Selected Models: Close=${data.selected_models?.close_model || '--'}, High=${data.selected_models?.high_model || '--'}, Low=${data.selected_models?.low_model || '--'}`;
        renderModels(data.models);

        if (data.xgboost_skip_reason) {
            elements.xgboostSkipNote.textContent = `XGBoost Skipped: ${data.xgboost_skip_reason}`;
        } else {
            elements.xgboostSkipNote.textContent = '';
        }
    } catch (error) {
        elements.weeklyModelsBody.innerHTML = `<tr><td colspan="4">Error loading weekly prediction: ${error.message}</td></tr>`;
        elements.weeklyConfidence.textContent = 'Forecast Week: --';
        elements.weeklyCommonR2.textContent = 'Average Confidence: --';
        elements.selectedModelSummary.textContent = 'Selected Models: --';
        elements.closeR2Info.textContent = 'R²: --';
        elements.highR2Info.textContent = 'R²: --';
        elements.lowR2Info.textContent = 'R²: --';
        elements.xgboostSkipNote.textContent = '';
    }
}

function setupEventListeners() {
    elements.symbolForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const next = normalizeSymbol(elements.symbolInput.value);
        if (!next) {
            alert('Invalid symbol. Use letters/digits/dot/dash, max 10 chars.');
            elements.symbolInput.value = state.symbol;
            return;
        }
        state.symbol = next;
        syncWeeklyPath();
        updateHeader();
        await loadWeeklyPrediction();
    });

    elements.backToDashboardBtn.addEventListener('click', () => {
        window.location.href = buildDashboardUrl(state.symbol);
    });
}

document.addEventListener('DOMContentLoaded', () => {
    elements.symbolInput.value = state.symbol;
    updateHeader();
    setupEventListeners();
    loadWeeklyPrediction();
});
