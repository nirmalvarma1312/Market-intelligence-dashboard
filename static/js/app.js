/**
 * SPY ETF Dashboard - Frontend Application
 * Handles real-time price updates via REST API, chart visualization, and API state
 */




// ============================================================================
// API BASE PATH DETECTION
// Calls Flask directly or via Apache reverse proxy under /nirmal
// ============================================================================



const API_BASE = window.location.pathname.startsWith('/nirmal') ? '/nirmal' : '';
console.log(`📡 API Base Path: ${API_BASE || '(direct Flask root)'}`);
const CLIENT_LOG_URL = `${API_BASE}/api/client-log`;
let TRACE_STEP = 0;

function sendTraceToTerminal(step, name, details) {
    try {
        const payload = {
            step,
            name,
            details: details || '',
            page: window.location.pathname,
            symbol: (typeof state !== 'undefined' && state && state.symbol) ? state.symbol : '',
            ts: new Date().toISOString()
        };
        const body = JSON.stringify(payload);
        if (navigator.sendBeacon) {
            const blob = new Blob([body], { type: 'application/json' });
            navigator.sendBeacon(CLIENT_LOG_URL, blob);
            return;
        }
        fetch(CLIENT_LOG_URL, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body,
            keepalive: true
        }).catch(() => {});
    } catch (e) {
        console.debug('trace-forward-failed', e);
    }
}

function trace(name, details = '') {
    TRACE_STEP += 1;
    const suffix = details ? ` | ${details}` : '';
    const stepLabel = String(TRACE_STEP).padStart(3, '0');
    console.log(`[TRACE ${stepLabel}] ${name}${suffix}`);
    sendTraceToTerminal(stepLabel, name, details);
}

function normalizeSymbol(raw) {
    const symbol = (raw || '').trim().toUpperCase();
    if (!symbol || symbol.length > 10 || !/^[A-Z0-9.-]+$/.test(symbol)) {
        return null;
    }
    return symbol;
}

function getSymbolFromPathname() {
    const parts = window.location.pathname.split('/').filter(Boolean);
    if (parts.length === 0) {
        return null;
    }
    if (parts[0] === 'nirmal') {
        if (parts.length >= 2 && parts[1] !== 'api') {
            return normalizeSymbol(parts[1]);
        }
        return null;
    }
    if (parts[0] === 'api') {
        return null;
    }
    return parts.length === 1 ? normalizeSymbol(parts[0]) : null;
}

function getInitialSymbol() {
    const pathSymbol = getSymbolFromPathname();
    if (pathSymbol) {
        return pathSymbol;
    }
    const querySymbol = normalizeSymbol(new URLSearchParams(window.location.search).get('symbol'));
    if (querySymbol) {
        return querySymbol;
    }
    return normalizeSymbol(window.DEFAULT_SYMBOL) || 'SPY';
}

function buildApiUrl(endpoint) {
    trace('buildApiUrl', `endpoint=${endpoint}, symbol=${state.symbol}, path_mode=${state.usePathSymbolRoutes}`);
    const encodedSymbol = encodeURIComponent(state.symbol);
    if (state.usePathSymbolRoutes) {
        return `${API_BASE}/${encodedSymbol}/api/${endpoint}`;
    }
    return `${API_BASE}/api/${endpoint}?symbol=${encodedSymbol}`;
}

function buildSymbolPageUrl(pathSuffix = '') {
    trace('buildSymbolPageUrl', `symbol=${state.symbol}, suffix=${pathSuffix}`);
    const encodedSymbol = encodeURIComponent(state.symbol);
    return API_BASE ? `${API_BASE}/${encodedSymbol}${pathSuffix}` : `/${encodedSymbol}${pathSuffix}`;
}

function syncBrowserPath() {
    trace('syncBrowserPath', `enabled=${state.usePathSymbolRoutes}, symbol=${state.symbol}`);
    if (!state.usePathSymbolRoutes || !window.history || !window.history.replaceState) {
        return;
    }
    const nextPath = `${API_BASE}/${encodeURIComponent(state.symbol)}`;
    if (window.location.pathname !== nextPath) {
        window.history.replaceState({}, '', nextPath);
    }
}

function appendQueryParams(url, paramsObject) {
    trace('appendQueryParams', `url=${url}`);
    const query = new URLSearchParams();
    Object.entries(paramsObject).forEach(([key, value]) => {
        if (value !== undefined && value !== null) {
            query.set(key, String(value));
        }
    });
    const queryString = query.toString();
    if (!queryString) {
        return url;
    }
    return `${url}${url.includes('?') ? '&' : '?'}${queryString}`;
}

function buildHistoricalUrl() {
    trace('buildHistoricalUrl', `month_offset=${state.monthOffset}`);
    return appendQueryParams(buildApiUrl('historical'), {
        days: 365,
        month_offset: state.monthOffset
    });
}




// ============================================================================
// GLOBAL STATE
// ============================================================================



const state = {
    symbol: getInitialSymbol(),
    usePathSymbolRoutes: Boolean(getSymbolFromPathname()),
    monthOffset: 0,
    monthLabel: null,
    monthAnchorYear: null,
    monthAnchorMonth: null,
    connected: false,
    currentPrice: null,
    historicalData: [],
    prediction: null,
    chart: null
};




// ============================================================================
// DOM ELEMENTS
// ============================================================================



const elements = {
    symbolForm: document.getElementById('symbolForm'),
    symbolInput: document.getElementById('symbolInput'),
    symbolSubmit: document.getElementById('symbolSubmit'),
    symbolTitle: document.getElementById('symbolTitle'),
    symbolSubtitle: document.getElementById('symbolSubtitle'),
    chartTitle: document.getElementById('chartTitle'),
    statusIndicator: document.getElementById('statusIndicator'),
    statusText: document.getElementById('statusText'),
    currentPrice: document.getElementById('currentPrice').querySelector('.price-value'),
    priceTimestamp: document.getElementById('priceTimestamp'),
    predictedPrice: document.getElementById('predictedPrice').querySelector('.price-value'),
    predictionChange: document.getElementById('predictionChange'),
    predictionConfidence: document.getElementById('predictionConfidence'),
    selectedModelInfo: document.getElementById('selectedModelInfo'),
    linearR2Info: document.getElementById('linearR2Info'),
    ridgeR2Info: document.getElementById('ridgeR2Info'),
    randomForestR2Info: document.getElementById('randomForestR2Info'),
    xgboostR2Info: document.getElementById('xgboostR2Info'),
    weeklyPageBtn: document.getElementById('weeklyPageBtn'),
    prevMonthBtn: document.getElementById('prevMonthBtn'),
    nextMonthBtn: document.getElementById('nextMonthBtn'),
    monthLabel: document.getElementById('monthLabel'),
    viewChartBtn: document.getElementById('viewChartBtn'),
    chartModal: document.getElementById('chartModal'),
    closeModalBtn: document.getElementById('closeModalBtn'),
    priceChart: document.getElementById('priceChart')
};




// ============================================================================
// INITIALIZATION
// ============================================================================



document.addEventListener('DOMContentLoaded', () => {
    trace('DOMContentLoaded', `initial_symbol=${state.symbol}`);
    console.log('🚀 SPY Dashboard initializing...');
    elements.symbolInput.value = state.symbol;
    resetModelInfo();
    updateMonthUI();
    updateSymbolUI();
    
    // Start real-time price updates
    startPricePolling();
    
    // Setup event listeners
    setupEventListeners();
    
    console.log('✅ Dashboard ready');
});




// ============================================================================
// EVENT LISTENERS
// ============================================================================



function setupEventListeners() {
    trace('setupEventListeners');
    // Symbol form
    elements.symbolForm.addEventListener('submit', onSymbolSubmit);

    // View chart button
    elements.viewChartBtn.addEventListener('click', openChartModal);
    elements.weeklyPageBtn.addEventListener('click', () => {
        window.location.href = buildSymbolPageUrl('/weekly');
    });
    elements.prevMonthBtn.addEventListener('click', () => changeMonth(1));
    elements.nextMonthBtn.addEventListener('click', () => changeMonth(-1));
    
    // Close modal button
    elements.closeModalBtn.addEventListener('click', closeChartModal);
    
    // Close modal on outside click
    elements.chartModal.addEventListener('click', (e) => {
        if (e.target === elements.chartModal) {
            closeChartModal();
        }
    });
    
    // Close modal on Escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && elements.chartModal.classList.contains('active')) {
            closeChartModal();
        }
    });
}

function sanitizeSymbol(raw) {
    return normalizeSymbol(raw);
}

function formatPredictedPrice(value) {
    if (typeof value !== 'number' || !Number.isFinite(value)) {
        return 'N/A';
    }
    return `$${value.toFixed(2)}`;
}

function formatModelName(modelKey) {
    const names = {
        linear: 'Linear',
        ridge: 'Ridge',
        random_forest: 'RandomForest',
        xgboost: 'XGBoost'
    };
    return names[modelKey] || '--';
}

function resetModelInfo() {
    trace('resetModelInfo');
    elements.selectedModelInfo.textContent = '--';
    elements.linearR2Info.textContent = '--';
    elements.ridgeR2Info.textContent = '--';
    elements.randomForestR2Info.textContent = '--';
    elements.xgboostR2Info.textContent = '--';
}

function updateMonthUI() {
    trace('updateMonthUI', `label=${state.monthLabel || 'Current Month'}, offset=${state.monthOffset}`);
    elements.monthLabel.textContent = state.monthLabel || 'Current Month';
    elements.nextMonthBtn.disabled = state.monthOffset === 0;
}

function getMonthLabelFromAnchor(offset) {
    trace('getMonthLabelFromAnchor', `offset=${offset}`);
    if (!state.monthAnchorYear || !state.monthAnchorMonth) {
        return null;
    }
    const totalMonths = (state.monthAnchorYear * 12 + (state.monthAnchorMonth - 1)) - offset;
    const year = Math.floor(totalMonths / 12);
    const month = (totalMonths % 12) + 1;
    const date = new Date(year, month - 1, 1);
    return date.toLocaleString('en-US', { month: 'short', year: 'numeric' });
}

async function changeMonth(offsetDelta) {
    trace('changeMonth', `delta=${offsetDelta}, current_offset=${state.monthOffset}`);
    const nextOffset = state.monthOffset + offsetDelta;
    if (nextOffset < 0) {
        return;
    }
    state.monthOffset = nextOffset;
    state.monthLabel = getMonthLabelFromAnchor(nextOffset) || state.monthLabel;
    updateMonthUI();
    if (elements.chartModal.classList.contains('active')) {
        await openChartModal();
    }
}

function renderModelInfo(modelPredictions, selectedModel) {
    trace('renderModelInfo', `selected_model=${selectedModel || '--'}`);
    const safePredictions = modelPredictions || {};
    elements.selectedModelInfo.textContent = formatModelName(selectedModel);
    elements.linearR2Info.textContent = formatPredictedPrice(safePredictions.linear);
    elements.ridgeR2Info.textContent = formatPredictedPrice(safePredictions.ridge);
    elements.randomForestR2Info.textContent = formatPredictedPrice(safePredictions.random_forest);
    elements.xgboostR2Info.textContent = formatPredictedPrice(safePredictions.xgboost);
}

function updateSymbolUI() {
    trace('updateSymbolUI', `symbol=${state.symbol}, month_label=${state.monthLabel || 'Current Month'}`);
    elements.symbolTitle.textContent = state.symbol;
    elements.chartTitle.textContent = `${state.symbol} • ${(state.monthLabel || 'Current Month')} (Daily Close)`;
    elements.symbolSubtitle.textContent = `${state.symbol} Market Data`;
}

function applyFetchedSymbol(apiSymbol) {
    trace('applyFetchedSymbol', `api_symbol=${apiSymbol || '--'}`);
    if (typeof apiSymbol !== 'string' || !apiSymbol.trim()) {
        return;
    }
    const normalized = apiSymbol.toUpperCase();
    state.symbol = normalized;
    elements.symbolInput.value = normalized;
    updateSymbolUI();
    syncBrowserPath();
}

function onSymbolSubmit(event) {
    trace('onSymbolSubmit', `input=${elements.symbolInput.value || ''}, current=${state.symbol}`);
    event.preventDefault();
    const next = sanitizeSymbol(elements.symbolInput.value);
    if (!next) {
        alert('Invalid symbol. Use letters/digits/dot/dash, max 10 chars.');
        elements.symbolInput.value = state.symbol;
        return;
    }
    if (next === state.symbol) {
        return;
    }
    state.symbol = next;
    syncBrowserPath();
    state.monthOffset = 0;
    state.monthLabel = null;
    state.monthAnchorYear = null;
    state.monthAnchorMonth = null;
    state.currentPrice = null;
    state.prediction = null;
    elements.currentPrice.textContent = '--';
    elements.predictedPrice.textContent = '--';
    elements.predictionChange.textContent = '--';
    elements.predictionConfidence.textContent = '--';
    resetModelInfo();
    updateMonthUI();
    updateSymbolUI();
    checkHealth();
    updateRealtimePrice();
    loadPrediction();
}




// ============================================================================
// REAL-TIME PRICE UPDATES
// Polls realtime endpoint every 2 minutes
// ============================================================================



function startPricePolling() {
    trace('startPricePolling');
    // Initial health check (shows "Connected" immediately)
    checkHealth();
    
    // Initial price load
    updateRealtimePrice();
    
    // Keep prediction card updated with latest model output
    loadPrediction();
    
    // Poll every 2 minutes (120 seconds) to stay within API quota (800/day)
    setInterval(updateRealtimePrice, 120000);
    setInterval(loadPrediction, 120000);
    
    // Check health status every 5 minutes (300 seconds)
    setInterval(checkHealth, 300000);
}




async function updateRealtimePrice() {
    trace('updateRealtimePrice', `symbol=${state.symbol}`);
    try {
        const response = await fetch(buildApiUrl('realtime'), { cache: 'no-store' });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        applyFetchedSymbol(data.symbol);
        
        // Update price with pulse animation
        if (state.currentPrice !== data.price) {
            const priceElement = document.getElementById('currentPrice');
            priceElement.classList.add('pulse');
            setTimeout(() => priceElement.classList.remove('pulse'), 500);
        }
        
        state.currentPrice = data.price;
        elements.currentPrice.textContent = `$${data.price.toFixed(2)}`;
        updatePredictionChangeDisplay();
        
        // Update timestamp
        if (data.timestamp) {
            const date = new Date(data.timestamp * 1000);
            const ageMs = Date.now() - date.getTime();
            const ageMin = Math.floor(ageMs / 60000);
            const isStale = ageMin >= 5;
            const stamp = date.toLocaleString('en-US', {
                timeZone: 'America/New_York',
                month: 'short',
                day: 'numeric',
                year: 'numeric',
                hour: 'numeric',
                minute: '2-digit',
                second: '2-digit',
                hour12: true
            });
            const staleText = isStale ? ` • stale ${ageMin}m` : '';
            elements.priceTimestamp.textContent = `Updated: ${stamp} ET${staleText}`;
        }
        
        updateConnectionStatus(true);
        
    } catch (error) {
        console.error('❌ Failed to fetch realtime price:', error);
        updateConnectionStatus(false);
    }
}




async function checkHealth() {
    trace('checkHealth', `symbol=${state.symbol}`);
    try {
        const response = await fetch(buildApiUrl('health'));
        const data = await response.json();
        updateConnectionStatus(data.api_active);
    } catch (error) {
        console.error('❌ Health check failed:', error);
        updateConnectionStatus(false);
    }
}




// ============================================================================
// CONNECTION STATUS INDICATOR
// Green = Connected (API active), Gray = Disconnected (API error)
// ============================================================================



function updateConnectionStatus(connected) {
    trace('updateConnectionStatus', `connected=${connected}`);
    state.connected = connected;
    
    if (connected) {
        elements.statusIndicator.classList.add('connected');
        elements.statusText.textContent = 'Connected';
    } else {
        elements.statusIndicator.classList.remove('connected');
        elements.statusText.textContent = 'Disconnected';
    }
}




// ============================================================================
// ML PREDICTION
// Fetches best-model prediction and per-model metrics from /api/prediction
// ============================================================================



async function loadPrediction() {
    trace('loadPrediction', `symbol=${state.symbol}`);
    try {
        console.log('🤖 Loading ML prediction...');
        
        const response = await fetch(buildApiUrl('prediction'), { cache: 'no-store' });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        state.prediction = data;
        applyFetchedSymbol(data.symbol);

        // Keep current price in sync with terminal/log value used by prediction API.
        // Backend includes current_price on /api/prediction response.
        if (typeof data.current_price === 'number' && Number.isFinite(data.current_price)) {
            state.currentPrice = data.current_price;
            elements.currentPrice.textContent = `$${data.current_price.toFixed(2)}`;
        }
        
        // Update predicted price
        elements.predictedPrice.textContent = `$${data.predicted_price.toFixed(2)}`;
        renderModelInfo(data.model_predictions, data.selected_model);
        
        // Recompute change from latest current price so UI never uses stale delta
        updatePredictionChangeDisplay();
        
        // Update confidence
        const confidence = (data.confidence_score * 100).toFixed(1);
        elements.predictionConfidence.textContent = `Confidence: ${confidence}% (R² = ${data.r2_score.toFixed(3)})`;
        
        console.log('✅ Prediction loaded:', data);
        
    } catch (error) {
        console.error('❌ Failed to load prediction:', error);
        elements.predictedPrice.textContent = 'N/A';
        elements.predictionChange.textContent = 'Error loading prediction';
        elements.predictionConfidence.textContent = '';
        resetModelInfo();
    }
}



function updatePredictionChangeDisplay() {
    trace('updatePredictionChangeDisplay', `has_prediction=${Boolean(state.prediction)}, has_price=${typeof state.currentPrice === 'number'}`);
    if (!state.prediction || typeof state.prediction.predicted_price !== 'number') {
        return;
    }

    // If realtime price not available yet, fall back to API-provided percentage.
    if (typeof state.currentPrice !== 'number') {
        const fallbackPct = Number(state.prediction.predicted_change || 0);
        const fallbackClass = fallbackPct >= 0 ? 'positive' : 'negative';
        const fallbackSymbol = fallbackPct >= 0 ? '▲' : '▼';
        elements.predictionChange.textContent = `${fallbackSymbol} ${Math.abs(fallbackPct).toFixed(2)}%`;
        elements.predictionChange.className = `prediction-change ${fallbackClass}`;
        return;
    }

    const delta = state.prediction.predicted_price - state.currentPrice;
    const deltaPct = (delta / state.currentPrice) * 100;
    const changeClass = delta >= 0 ? 'positive' : 'negative';
    const changeSymbol = delta >= 0 ? '▲' : '▼';
    elements.predictionChange.textContent = `${changeSymbol} $${Math.abs(delta).toFixed(2)} (${Math.abs(deltaPct).toFixed(2)}%)`;
    elements.predictionChange.className = `prediction-change ${changeClass}`;
}




// ============================================================================
// CHART MODAL
// Displays month-sliced historical price chart using Chart.js
// ============================================================================



async function openChartModal() {
    trace('openChartModal', `symbol=${state.symbol}, month_offset=${state.monthOffset}`);
    try {
        console.log('📊 Loading historical data...');
        elements.chartModal.classList.add('active');
        
        // Fetch historical data (cached on backend)
        const historicalUrl = buildHistoricalUrl();
        console.log(`📊 Historical request URL: ${historicalUrl}`);
        const response = await fetch(historicalUrl);
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const result = await response.json();
        state.historicalData = result.data;
        if (result.start_date) {
            const [anchorYear, anchorMonth] = String(result.start_date).split('-').map(v => parseInt(v, 10));
            if (Number.isInteger(anchorYear) && Number.isInteger(anchorMonth)) {
                if (state.monthOffset === 0 || !state.monthAnchorYear || !state.monthAnchorMonth) {
                    state.monthAnchorYear = anchorYear;
                    state.monthAnchorMonth = anchorMonth;
                }
            }
        }
        state.monthLabel = result.month_label || state.monthLabel;
        updateMonthUI();
        updateSymbolUI();
        
        // Render chart
        renderChart(state.historicalData);
        
        console.log(`✅ Loaded ${state.historicalData.length} days of data`);
        
    } catch (error) {
        console.error('❌ Failed to load historical data:', error);
        alert('Failed to load chart data. Please try again.');
        closeChartModal();
    }
}




function closeChartModal() {
    trace('closeChartModal');
    elements.chartModal.classList.remove('active');
    
    // Destroy chart instance to prevent memory leaks
    if (state.chart) {
        state.chart.destroy();
        state.chart = null;
    }
}




// ============================================================================
// CHART.JS RENDERING
// Creates interactive line chart of 30-day price history
// ============================================================================



function renderChart(data) {
    trace('renderChart', `points=${Array.isArray(data) ? data.length : 0}, symbol=${state.symbol}`);
    const ctx = elements.priceChart.getContext('2d');
    
    // Destroy existing chart if present
    if (state.chart) {
        state.chart.destroy();
    }
    
    // Prepare data for Chart.js
    const labels = data.map(d => {
        const date = new Date(d.date);
        return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
    });
    
    const prices = data.map(d => d.close);
    
    // Create gradient for line
    const gradient = ctx.createLinearGradient(0, 0, 0, 400);
    gradient.addColorStop(0, 'rgba(59, 130, 246, 0.5)');
    gradient.addColorStop(1, 'rgba(59, 130, 246, 0)');
    
    // Chart configuration
    state.chart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: `${state.symbol} Closing Price`,
                data: prices,
                borderColor: '#3b82f6',
                backgroundColor: gradient,
                borderWidth: 2,
                fill: true,
                tension: 0.4,
                pointRadius: 0,
                pointHoverRadius: 6,
                pointHoverBackgroundColor: '#3b82f6',
                pointHoverBorderColor: '#fff',
                pointHoverBorderWidth: 2
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            aspectRatio: 2,
            interaction: {
                intersect: false,
                mode: 'index'
            },
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    backgroundColor: 'rgba(10, 14, 39, 0.9)',
                    titleColor: '#e0e6ff',
                    bodyColor: '#8b9dc3',
                    borderColor: 'rgba(255, 255, 255, 0.1)',
                    borderWidth: 1,
                    padding: 12,
                    displayColors: false,
                    callbacks: {
                        title: (items) => {
                            return data[items[0].dataIndex].date;
                        },
                        label: (item) => {
                            const d = data[item.dataIndex];
                            return [
                                `Close: $${d.close.toFixed(2)}`,
                                `Open: $${d.open.toFixed(2)}`,
                                `High: $${d.high.toFixed(2)}`,
                                `Low: $${d.low.toFixed(2)}`
                            ];
                        }
                    }
                }
            },
            scales: {
                x: {
                    grid: {
                        color: 'rgba(255, 255, 255, 0.05)',
                        drawBorder: false
                    },
                    ticks: {
                        color: '#8b9dc3',
                        maxRotation: 45,
                        minRotation: 45
                    }
                },
                y: {
                    grid: {
                        color: 'rgba(255, 255, 255, 0.05)',
                        drawBorder: false
                    },
                    ticks: {
                        color: '#8b9dc3',
                        callback: (value) => `$${value.toFixed(2)}`
                    }
                }
            }
        }
    });
}




// ============================================================================
// UTILITY FUNCTIONS
// ============================================================================



function formatCurrency(value) {
    return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    }).format(value);
}




function formatTimestamp(timestamp) {
    const date = new Date(timestamp * 1000);
    return date.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
}




console.log('📊 SPY Dashboard loaded successfully (REST API mode)');
