# Market Intelligence Dashboard (Daily & Weekly ML Forecasting)

A Flask-based stock dashboard with:
- Realtime price monitoring
- Historical daily OHLCV charting with month-by-month view
- Daily close prediction using multiple ML models
- Weekly average close/high/low forecasting
- Dynamic symbol support (`SPY`, `AAPL`, `GOOGL`, `QQQ`, etc.)
- Dual deployment support: direct Flask + Apache reverse proxy

## Features

### Realtime + Historical
- Realtime endpoint with intraday source and daily-close fallback
- Historical endpoint supports:
  - configurable `days` (up to 365)
  - month slicing by `year/month` or `month_offset`
- 15-minute backend cache for historical data

### Daily ML Prediction
- Compares:
  - Linear Regression
  - Ridge Regression
  - RandomForest Regressor
  - XGBoost Regressor (if available)
- Selection rule:
  - highest R²
  - tie-break lower MAE
  - tie-break lower RMSE
- Returns best prediction and per-model outputs

### Weekly ML Prediction
- Builds weekly dataset from daily OHLCV
- Excludes ongoing week
- Predicts next week:
  - average close
  - average high
  - average low
- Same model comparison and selection logic per target

### Symbol Routing
- Query style:
  - `/api/realtime?symbol=SPY`
  - `/api/prediction?symbol=AAPL`
- Path style:
  - `/SPY/api/realtime`
  - `/AAPL/api/predict_weekly`
- Path symbol takes precedence over query symbol

### Proxy Base Path
- Current proxy base path is `/nirmal` (not `/spy`)
- Works for:
  - direct Flask (`http://127.0.0.1:5001`)
  - Apache reverse proxy (`http://localhost/nirmal`)

## Tech Stack

- Python 3.13
- Flask
- Flask-Limiter
- Flask-Caching
- Flask-CORS
- Twelve Data SDK
- pandas, numpy, scikit-learn
- xgboost (optional, auto-skip if unavailable)
- Chart.js (frontend)
- Apache/XAMPP (optional)

## Project Structure

```text
SPY/
├── app.py
├── predict.py
├── wsgi.py
├── config.py
├── config.txt
├── Requirements.txt
├── .env.example
├── Apache/
│   └── spy_dashboard.config
├── Templates/
│   ├── index1.html
│   └── weekly.html
└── static/
    ├── css/style.css
    └── js/
        ├── app.js
        └── weekly.js
```

## Deployment/Dev Files Clarification

- `wsgi.py`
  - Used when running behind a WSGI server (for example Apache `mod_wsgi`).
  - Not required for normal local `python app.py` development runs.

- `Apache/spy_dashboard.config`
  - Sample Apache virtual host/reverse-proxy/mod_wsgi reference config.
  - Useful for Apache-based environments; optional for local direct Flask runs.

- `config.py`
  - Legacy class-based config module kept for development/reference.
  - Current app startup uses `.env` and `config.txt` directly from `app.py`.

## Configuration

### 1) Environment file (`.env`)

Copy and edit:

```bash
cp .env.example .env
```

Typical values:

```env
TWELVE_DATA_API_KEY=your_twelve_data_api_key_here
SECRET_KEY=your_random_secret_key_here
FLASK_ENV=production
```

### 2) Text config (`config.txt`)

Loaded automatically at app startup from project root.

Example:

```txt
DB_HOST=localhost
DB_PORT=5432
DB_NAME=stockdb
DB_USER=admin
DB_PASSWORD=secret123
LOGIN_ENABLED=true
```

Notes:
- Parsed as `key=value`
- Invalid/empty lines are ignored
- Sensitive keys are masked in startup terminal output

## Installation

```bash
cd /Users/nirmalvegesna/Desktop/SPY
python3 -m venv venv
source venv/bin/activate
pip install -r Requirements.txt
```

## Run Modes

## Mode A: Direct Flask

Start:

```bash
cd /Users/nirmalvegesna/Desktop/SPY
source venv/bin/activate
python app.py
```

Open:
- `http://127.0.0.1:5001/`
- `http://127.0.0.1:5001/SPY`
- `http://127.0.0.1:5001/SPY/weekly`

## Mode B: Apache Reverse Proxy (XAMPP)

Configure Apache to proxy `/nirmal` to Flask backend `127.0.0.1:5001`.

Example proxy block:

```apache
ProxyRequests Off
ProxyPreserveHost On
RequestHeader set X-Forwarded-Prefix "/nirmal"

ProxyPass "/nirmal/api/" "http://127.0.0.1:5001/api/"
ProxyPassReverse "/nirmal/api/" "http://127.0.0.1:5001/api/"

ProxyPass "/nirmal/" "http://127.0.0.1:5001/"
ProxyPassReverse "/nirmal/" "http://127.0.0.1:5001/"
```

Then open:
- `http://localhost/nirmal/`
- `http://localhost/nirmal/SPY`
- `http://localhost/nirmal/SPY/weekly`

## API Endpoints

### Health
- `GET /api/health?symbol=SPY`
- `GET /SPY/api/health`
- `GET /nirmal/SPY/api/health`

### Realtime
- `GET /api/realtime?symbol=SPY`
- `GET /SPY/api/realtime`
- `GET /nirmal/SPY/api/realtime`

### Historical
- `GET /api/historical?symbol=SPY&days=365`
- `GET /api/historical?symbol=SPY&days=365&month_offset=0`
- `GET /api/historical?symbol=SPY&year=2026&month=02`
- `GET /SPY/api/historical`

### Daily Prediction
- `GET /api/prediction?symbol=SPY`
- `GET /api/predict?symbol=SPY`
- `GET /SPY/api/prediction`
- `GET /nirmal/SPY/api/predict`

### Weekly Prediction
- `GET /api/predict_weekly?symbol=SPY`
- `GET /SPY/api/predict_weekly`
- `GET /nirmal/SPY/api/predict_weekly`

## Frontend Pages

- Main dashboard: `/<symbol>` (or `/nirmal/<symbol>`)
- Weekly dashboard: `/<symbol>/weekly` (or `/nirmal/<symbol>/weekly`)
- Symbol input changes data source dynamically

## Validation Checklist

Run syntax checks:

```bash
python -m py_compile app.py predict.py
node --check static/js/app.js
node --check static/js/weekly.js
```

Quick endpoint tests:

```bash
curl -i "http://127.0.0.1:5001/api/realtime?symbol=SPY"
curl -i "http://127.0.0.1:5001/api/prediction?symbol=SPY"
curl -i "http://127.0.0.1:5001/api/predict_weekly?symbol=SPY"
curl -i "http://127.0.0.1:5001/api/historical?symbol=SPY&days=365&month_offset=0"
```

## Troubleshooting

- `503` from proxy:
  - backend not running on `127.0.0.1:5001`
- Rate limit errors:
  - wait and retry (Flask-Limiter active)
- XGBoost skipped:
  - check venv package install and import compatibility
- Stale timestamps:
  - market may be closed or upstream data delay

## Security Notes

- Never commit real API keys or secrets
- Keep `.env` private
- Rotate keys if exposed

## License

Use as per your repository license policy.
