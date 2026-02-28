"""
SPY ETF Real-time Dashboard with REST API & ML Prediction
Fetches SPY data from Twelve Data REST API and predicts next closing price
using Linear Regression on 60-day historical data.
"""
from werkzeug.middleware.proxy_fix import ProxyFix
from flask import Flask, render_template, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_caching import Cache
from flask_cors import CORS
import os
import re
import sys
import json
import logging
import calendar
import inspect
from datetime import datetime
from twelvedata import TDClient
import subprocess
from dotenv import load_dotenv
load_dotenv()


# ============================================================================
# APPLICATION SETUP
# ============================================================================


app = Flask(__name__)


def load_text_config():
    """
    Load key=value config from config.txt in project root.
    Prints loaded values to terminal with sensitive fields masked.
    """
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.txt")
    loaded = {}

    if not os.path.exists(config_path):
        print(f"[CONFIG] config.txt not found at: {config_path}", flush=True)
        return loaded

    with open(config_path, "r", encoding="utf-8") as config_file:
        for raw_line in config_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if key:
                loaded[key] = value

    print(f"[CONFIG] Loaded {len(loaded)} entries from config.txt", flush=True)
    for key in sorted(loaded.keys()):
        is_sensitive = any(token in key.upper() for token in ("PASSWORD", "SECRET", "TOKEN", "KEY"))
        display_value = "***MASKED***" if is_sensitive else loaded[key]
        print(f"[CONFIG] {key}={display_value}", flush=True)

    return loaded


TEXT_CONFIG = load_text_config()
print ("line no 31")

CORS(app)  # Enable CORS for API connections
# Fix for Apache proxy on /nirmal path
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

# Environment variables (use .env file or export in shell)
TWELVE_DATA_API_KEY = os.getenv('TWELVE_DATA_API_KEY', 'your_api_key_here')
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
DEFAULT_STOCK_SYMBOL = "SPY"


# ============================================================================
# RATE LIMITING CONFIGURATION
# Rate limits prevent exceeding Twelve Data API quotas
# Free tier: 800 requests/day
# ============================================================================


limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["500 per day", "200 per hour"],
    storage_uri="memory://",  # Use Redis in production: "redis://localhost:6379"
    strategy="moving-window"  # More accurate than fixed-window
    
)


# ============================================================================
# CACHING CONFIGURATION
# Historical data is cached for 10-15 minutes to optimize API usage
# Cache prevents redundant requests when multiple users access dashboard
# ============================================================================


cache = Cache(app, config={
    'CACHE_TYPE': 'simple',  # Use Redis in production: 'redis'
    'CACHE_DEFAULT_TIMEOUT': 600  # 10 minutes (600 seconds)
    
    
})


# ============================================================================
# LOGGING CONFIGURATION
# Logs all connection events, API calls, and errors to system.log
# ============================================================================


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('system.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


def _print_line(message=None):
    """Print caller line and function; ignore hardcoded 'Line XXX' message text."""
    caller = inspect.currentframe().f_back
    func_name = caller.f_code.co_name
    text = (message or "").strip()

    # Drop manually hardcoded line labels like "Line 531" / "line 129".
    if re.fullmatch(r"(?i)line(?:\s*no)?\s*\d+", text):
        text = ""

    if text:
        print(f"line no {caller.f_lineno} | {func_name} | {text}", flush=True)
    else:
        print(f"line no {caller.f_lineno} | {func_name}", flush=True)


# ============================================================================
# TWELVE DATA CLIENT INITIALIZATION
# ============================================================================


td_client = TDClient(apikey=TWELVE_DATA_API_KEY)
_print_line("line no 105")


# ============================================================================
# DATA HELPERS
# ============================================================================


def _index_to_unix_timestamp(index_value):
    """Convert pandas index value to unix timestamp safely."""
    _print_line("line 115")
    if hasattr(index_value, "timestamp"):
        return int(index_value.timestamp())
    try:
        return int(datetime.fromisoformat(str(index_value)).timestamp())
    except Exception:
        return int(datetime.now().timestamp())


def _parse_symbol(symbol_arg):
    """
    Parse and validate stock symbol.
    Allowed: letters, digits, dot, dash. Max length: 10.
    """
    _print_line("line 129")
    symbol = (symbol_arg or DEFAULT_STOCK_SYMBOL).strip().upper()
    if not symbol:
        symbol = DEFAULT_STOCK_SYMBOL
    if len(symbol) > 10 or not re.fullmatch(r"[A-Z0-9.\-]+", symbol):
        return None
    return symbol


def _parse_days(days_arg, default_days=60, max_days=365):
    """Parse optional days query param with safe bounds."""
    _print_line("line 140")
    if days_arg is None or str(days_arg).strip() == "":
        return default_days
    try:
        days = int(days_arg)
    except (TypeError, ValueError):
        return None
    if days < 5 or days > max_days:
        return None
    return days


def _shift_year_month(year, month, offset):
    """Shift YYYY/MM backward by offset months."""
    _print_line("Line 154")
    total_months = year * 12 + (month - 1) - offset
    shifted_year = total_months // 12
    shifted_month = (total_months % 12) + 1
    return shifted_year, shifted_month


def _parse_month_filters(args):
    """Parse optional year/month or month_offset filters."""
    _print_line("line 163")
    year_arg = args.get('year')
    month_arg = args.get('month')
    month_offset_arg = args.get('month_offset')

    year = None
    month = None
    month_offset = None

    if year_arg is not None or month_arg is not None:
        if year_arg is None or month_arg is None:
            return None, None, None, 'Both year and month are required together.'
        try:
            year = int(year_arg)
            month = int(month_arg)
        except (TypeError, ValueError):
            return None, None, None, 'Invalid year/month. Use integers (year=YYYY, month=MM).'
        if year < 1900 or year > 2100 or month < 1 or month > 12:
            return None, None, None, 'Invalid year/month range.'

    if month_offset_arg is not None:
        try:
            month_offset = int(month_offset_arg)
        except (TypeError, ValueError):
            return None, None, None, 'Invalid month_offset. Use integer >= 0.'
        if month_offset < 0 or month_offset > 240:
            return None, None, None, 'Invalid month_offset range. Use 0..240.'

    return year, month, month_offset, None


def _fetch_latest_intraday(symbol):
    """Fetch latest 1-minute close for the requested symbol."""
    _print_line("line 196")
    ts = td_client.time_series(
        symbol=symbol,
        interval='1min',
        outputsize=1,
        timezone='America/New_York'
    )
    df = ts.as_pandas()
    if df.empty:
        raise Exception("No intraday data returned")

    return {
        'symbol': symbol,
        'price': float(df['close'].iloc[0]),
        'timestamp': _index_to_unix_timestamp(df.index[0]),
        'source': 'twelve_data_intraday_1min',
        'market_status': 'open_or_recent'
    }


def _fetch_latest_daily_close(symbol):
    """Fallback: latest available daily close (useful when market is closed)."""
    _print_line('Line 218')
    ts = td_client.time_series(
        symbol=symbol,
        interval='1day',
        outputsize=1,
        timezone='America/New_York'
    )
    df = ts.as_pandas()
    if df.empty:
        raise Exception("No daily close data returned")

    return {
        'symbol': symbol,
        'price': float(df['close'].iloc[0]),
        'timestamp': _index_to_unix_timestamp(df.index[0]),
        'source': 'twelve_data_daily_close_fallback',
        'market_status': 'closed_or_unavailable'
    }


@cache.memoize(timeout=900)
def _get_historical_rows(symbol, days=60):
    """Return daily OHLC rows in chronological order (oldest -> newest)."""
    _print_line("line 241")
    ts = td_client.time_series(
        symbol=symbol,
        interval='1day',
        outputsize=days,
        timezone='America/New_York'
    )
    df = ts.as_pandas()
    if df.empty:
        raise Exception("No historical data returned")

    historical_data = []
    for date, row in df.iterrows():
        historical_data.append({
            'date': date.strftime('%Y-%m-%d'),
            'open': float(row['open']),
            'high': float(row['high']),
            'low': float(row['low']),
            'close': float(row['close']),
            'volume': int(row['volume'])
        })

    historical_data.reverse()
    return historical_data


@cache.memoize(timeout=900)
def _get_historical_response(symbol, days=365, year=None, month=None, month_offset=None):
    """
    Return historical payload with optional month filtering.
    Cache key includes symbol + days + month filter params.
    """
    print("line 273")
    historical_data = _get_historical_rows(symbol, days=days)

    # No month filter: return all rows.
    if year is None and month is None and month_offset is None:
        return {
            'symbol': symbol,
            'interval': '1day',
            'days': days,
            'data': historical_data
        }

    # month_offset takes latest available month in the historical dataset.
    if year is None or month is None:
        if not historical_data:
            return {
                'symbol': symbol,
                'interval': '1day',
                'days': days,
                'month_label': None,
                'start_date': None,
                'end_date': None,
                'total_points_returned': 0,
                'data': []
            }
        latest_date = datetime.fromisoformat(historical_data[-1]['date'])
        base_year = latest_date.year
        base_month = latest_date.month
        target_year, target_month = _shift_year_month(base_year, base_month, month_offset or 0)
    else:
        target_year, target_month = year, month

    month_key = f"{target_year:04d}-{target_month:02d}"
    filtered_data = [row for row in historical_data if str(row['date']).startswith(month_key)]
    last_day = calendar.monthrange(target_year, target_month)[1]
    start_date = f"{target_year:04d}-{target_month:02d}-01"
    end_date = f"{target_year:04d}-{target_month:02d}-{last_day:02d}"
    month_label = datetime(target_year, target_month, 1).strftime("%b %Y")

    return {
        'symbol': symbol,
        'interval': '1day',
        'days': days,
        'month_label': month_label,
        'start_date': start_date,
        'end_date': end_date,
        'total_points_returned': len(filtered_data),
        'data': filtered_data
    }


# ============================================================================
# PAGE + API ROUTES
# ============================================================================


def _resolve_symbol(path_symbol=None):
    """
    Resolve symbol with precedence:
    1) URL path param (if present)
    2) query param (?symbol=...)
    3) default symbol
    """
    _print_line("Line 336")
    candidate = path_symbol if path_symbol is not None else request.args.get('symbol')
    return _parse_symbol(candidate)


@app.route('/')
@app.route('/nirmal')
@app.route('/nirmal/')
@app.route('/<symbol>')
@app.route('/nirmal/<symbol>')
def index(symbol=None):
    """Render main dashboard page with optional path symbol."""
    _print_line("Line 348")
    resolved_symbol = _resolve_symbol(symbol)
    if not resolved_symbol:
        _print_line("Line 351")
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    _print_line("Line 353")
    return render_template('index1.html', default_symbol=resolved_symbol)


@app.route('/weekly')
@app.route('/nirmal/weekly')
@app.route('/<symbol>/weekly')
@app.route('/nirmal/<symbol>/weekly')
def weekly_page(symbol=None):
    """Render weekly prediction page with optional path symbol."""
    _print_line("Line 363")
    resolved_symbol = _resolve_symbol(symbol)
    if not resolved_symbol:
        _print_line("Line 366")
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    _print_line("Line 368")
    return render_template('weekly.html', default_symbol=resolved_symbol)


@app.route('/api/client-log', methods=['POST'])
@app.route('/nirmal/api/client-log', methods=['POST'])
@limiter.limit("240 per minute")
def client_log():
    """Receive ordered frontend traces and print them in backend terminal."""
    _print_line("Line 377")
    try:
        payload = request.get_json(silent=True) or {}
        step = payload.get('step', '--')
        name = str(payload.get('name', 'unknown'))
        details = str(payload.get('details', ''))
        page = str(payload.get('page', ''))
        symbol = str(payload.get('symbol', ''))
        ts = str(payload.get('ts', ''))
        logger.info(
            f"🧭 FRONTEND TRACE step={step} name={name} symbol={symbol} page={page} ts={ts} details={details}"
        )
    except Exception as e:
        logger.warning(f"⚠️ client-log parse failed: {str(e)}")
    _print_line("Line 391")
    return ('', 204)


@app.route('/api/health')
@app.route('/nirmal/api/health')
@app.route('/<symbol>/api/health')
@app.route('/nirmal/<symbol>/api/health')
def health_check(symbol=None):
    """
    System health endpoint - returns API connection status
    Used by frontend to display connection indicator
    """
    _print_line("Line 404")
    symbol = _resolve_symbol(symbol)
    if not symbol:
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    try:
        _fetch_latest_intraday(symbol)
        api_active = True
        connection_mode = 'intraday'
    except Exception as e:
        logger.warning(f"⚠️ Intraday health check unavailable: {str(e)}")
        try:
            _fetch_latest_daily_close(symbol)
            api_active = True
            connection_mode = 'daily_fallback'
        except Exception as fallback_error:
            logger.error(f"❌ Health check failed: {str(fallback_error)}")
            api_active = False
            connection_mode = 'down'
    
    _print_line("Line 423")
    return jsonify({
        'status': 'connected' if api_active else 'disconnected',
        'api_active': api_active,
        'connection_mode': connection_mode,
        'server_time': datetime.utcnow().isoformat(),
        'data_source': 'twelve_data_rest_api'
    })


@app.route('/api/realtime')
@app.route('/nirmal/api/realtime')
@app.route('/<symbol>/api/realtime')
@app.route('/nirmal/<symbol>/api/realtime')
@limiter.limit("30 per minute")  # Prevent quota exhaustion
def get_realtime_price(symbol=None):
    """
    Returns current symbol price via REST API.
    Rate limited to 30 requests/minute to stay within free tier quota (800/day)
    """
    _print_line("Line 443")
    symbol = _resolve_symbol(symbol)
    if not symbol:
        _print_line("Line 446")
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    try:
        logger.debug(f"📡 Fetching {symbol} realtime price...")
        payload = _fetch_latest_intraday(symbol)
        logger.info(f"✅ Intraday {symbol} price: ${payload['price']:.2f}")
        _print_line("Line 452")
        return jsonify(payload)
    except Exception as e:
        logger.warning(f"⚠️ Intraday fetch failed, using daily close fallback: {str(e)}")
        try:
            payload = _fetch_latest_daily_close(symbol)
            logger.info(f"✅ Daily close fallback {symbol} price: ${payload['price']:.2f}")
            _print_line("Line 459")
            return jsonify(payload)
        except Exception as fallback_error:
            logger.error(f"❌ Failed to fetch realtime price: {str(fallback_error)}")
            _print_line("Line 463")
            return jsonify({'error': 'Price data unavailable'}), 503


@app.route('/api/historical')
@app.route('/nirmal/api/historical')
@app.route('/<symbol>/api/historical')
@app.route('/nirmal/<symbol>/api/historical')
@limiter.limit("10 per minute")  # Strict limit on historical data requests
def get_historical_data(symbol=None):
    """
    Fetches daily OHLC data for the requested symbol from Twelve Data.
    Cached for 15 minutes to optimize API usage.
    Rate limited to 10 requests per minute per IP.
    """
    _print_line("Line 478")
    symbol = _resolve_symbol(symbol)
    if not symbol:
        _print_line("Line 481")
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    days = _parse_days(request.args.get('days'), default_days=365, max_days=365)
    if days is None:
        _print_line("Line 485")
        return jsonify({'error': 'Invalid days value. Use integer between 5 and 365.'}), 400
    year, month, month_offset, month_error = _parse_month_filters(request.args)
    if month_error:
        _print_line("Line 489")
        return jsonify({'error': month_error}), 400
    try:
        logger.info(f"📈 Fetching {days}-day historical data for {symbol}...")
        payload = _get_historical_response(
            symbol=symbol,
            days=days,
            year=year,
            month=month,
            month_offset=month_offset
        )
        logger.info(f"✅ Retrieved {len(payload.get('data', []))} rows for {symbol}")
        _print_line("Line 501")
        return jsonify(payload)
        
    except Exception as e:
        logger.error(f"❌ Historical data fetch failed: {str(e)}")
        _print_line("Line 506")
        return jsonify({'error': str(e)}), 500


@app.route('/api/prediction')
@app.route('/nirmal/api/prediction')
@app.route('/api/predict')
@app.route('/nirmal/api/predict')
@app.route('/<symbol>/api/prediction')
@app.route('/nirmal/<symbol>/api/prediction')
@app.route('/<symbol>/api/predict')
@app.route('/nirmal/<symbol>/api/predict')
@limiter.limit("5 per minute")  # Strict limit - ML prediction is CPU intensive
def get_prediction(symbol=None):
    """
    Generates ML prediction for next closing price of the requested symbol.
    
    LOGIC FLOW:
    1. Fetch 365-day historical data (cached)
    2. Pass data to predict.py via subprocess
    3. predict.py prints comparison to TERMINAL (baseline + model metrics)
    4. predict.py returns only prediction + model metrics JSON to frontend
    
    This ensures terminal shows full comparison while UI remains clean.
    """
    _print_line("Line 531")
    symbol = _resolve_symbol(symbol)
    if not symbol:
        _print_line("Line 534")
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    try:
        logger.info(f"🤖 Starting ML prediction process for {symbol}...")
        
        # Fetch historical data once from shared helper (cached)
        historical_data = _get_historical_rows(symbol, days=365)

        # Fetch one live snapshot and reuse it for both terminal + frontend output
        try:
            realtime_snapshot = _fetch_latest_intraday(symbol)
        except Exception:
            realtime_snapshot = _fetch_latest_daily_close(symbol)
        
        # Prepare one payload for predict.py; predict.py must not fetch external data.
        input_payload = {
            'historical_data': historical_data,
            'symbol': symbol,
            'current_price': round(realtime_snapshot['price'], 2),
            'current_price_source': realtime_snapshot['source'],
            'days': 365
        }
        
        # Execute predict.py as subprocess to capture terminal output
        logger.info("🔧 Executing multi-model prediction engine...")
        logger.info(f"🐍 Prediction subprocess interpreter: {sys.executable}")
        
        result = subprocess.run(
            [sys.executable, 'predict.py', json.dumps(input_payload)],
            capture_output=True,
            text=True,
            timeout=30
        )
        
        # Terminal output (comparison log) is automatically printed
        if result.stderr:
            print("\n" + "="*60, file=sys.stderr)
            print("PREDICTION ENGINE OUTPUT (Terminal Only)", file=sys.stderr)
            print("="*60, file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            print("="*60 + "\n", file=sys.stderr)
        
        if result.returncode != 0:
            logger.error(f"❌ Prediction script failed: {result.stderr}")
            return jsonify({'error': 'Prediction failed'}), 500
        
        # Parse JSON result from stdout
        prediction_result = json.loads(result.stdout)

        # Defensive normalization in case prediction script omits fields.
        if 'current_price' not in prediction_result:
            prediction_result['current_price'] = round(realtime_snapshot['price'], 2)
        if 'symbol' not in prediction_result:
            prediction_result['symbol'] = symbol
        if 'current_price_source' not in prediction_result:
            prediction_result['current_price_source'] = realtime_snapshot['source']
        if 'predicted_change' not in prediction_result and prediction_result.get('current_price'):
            prediction_result['predicted_change'] = round(
                ((prediction_result['predicted_price'] - prediction_result['current_price']) / prediction_result['current_price']) * 100,
                2
            )
        if 'metrics' not in prediction_result:
            prediction_result['metrics'] = {}
        if 'selected_model' not in prediction_result:
            prediction_result['selected_model'] = 'linear'
        
        # Log prediction to system.log
        logger.info(f"📊 SELECTED MODEL: {prediction_result['selected_model']}")
        logger.info(f"📊 PREDICTION: ${prediction_result['predicted_price']:.2f}")
        logger.info(f"📊 Model Confidence (R²): {prediction_result['confidence_score']*100:.1f}%")
        logger.info(f"📊 Predicted Change: {prediction_result['predicted_change']:+.2f}%")
        _print_line("Line 605")
        return jsonify(prediction_result)
        
    except subprocess.TimeoutExpired:
        logger.error("❌ Prediction timeout (>30s)")
        _print_line("Line610")
        return jsonify({'error': 'Prediction timeout'}), 504
    except Exception as e:
        logger.error(f"❌ Prediction error: {str(e)}")
        _print_line("Line 614")
        return jsonify({'error': str(e)}), 500


@app.route('/api/predict_weekly')
@app.route('/nirmal/api/predict_weekly')
@app.route('/<symbol>/api/predict_weekly')
@app.route('/nirmal/<symbol>/api/predict_weekly')
@limiter.limit("5 per minute")
def get_weekly_prediction(symbol=None):
    """
    Generates next-week predictions (avg close + avg high) via weekly model comparison.
    Supports both query style and path style symbol routing.
    """
    _print_line("Line 628")
    symbol = _resolve_symbol(symbol)
    if not symbol:
        _print_line("Line 631")
        return jsonify({'error': 'Invalid symbol format. Allowed: A-Z, 0-9, dot, dash; max 10 chars.'}), 400
    try:
        logger.info(f"🗓️ Starting WEEKLY prediction process for {symbol}...")

        # Fetch required data once per request.
        historical_data = _get_historical_rows(symbol, days=365)
        try:
            realtime_snapshot = _fetch_latest_intraday(symbol)
        except Exception:
            realtime_snapshot = _fetch_latest_daily_close(symbol)

        payload = {
            'symbol': symbol,
            'current_price': round(realtime_snapshot['price'], 2),
            'current_price_source': realtime_snapshot['source'],
            'historical_data': historical_data,
            'days': 365
        }

        logger.info("🔧 Executing weekly model engine...")
        logger.info(f"🐍 Weekly subprocess interpreter: {sys.executable}")
        result = subprocess.run(
            [sys.executable, 'predict.py', '--weekly', json.dumps(payload)],
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.stderr:
            print("\n" + "=" * 60, file=sys.stderr)
            print("WEEKLY PREDICTION ENGINE OUTPUT (Terminal Only)", file=sys.stderr)
            print("=" * 60, file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            print("=" * 60 + "\n", file=sys.stderr)

        if result.returncode != 0:
            parsed_error = 'Weekly prediction failed'
            for line in reversed((result.stderr or '').splitlines()):
                line = line.strip()
                if not line:
                    continue
                try:
                    err_obj = json.loads(line)
                    if isinstance(err_obj, dict) and err_obj.get('error'):
                        parsed_error = err_obj['error']
                        break
                except Exception:
                    continue
            status_code = 422 if 'Not enough completed weeks' in parsed_error else 500
            logger.error(f"❌ Weekly prediction failed: {parsed_error}")
            _print_line("Line 682")
            return jsonify({'error': parsed_error}), status_code

        weekly_result = json.loads(result.stdout)
        if 'symbol' not in weekly_result:
            weekly_result['symbol'] = symbol
        if 'horizon' not in weekly_result:
            weekly_result['horizon'] = 'weekly'
        if 'models' not in weekly_result:
            weekly_result['models'] = {}

        logger.info(
            f"📊 WEEKLY PREDICTION {symbol}: close=${weekly_result.get('best_predictions', {}).get('next_week_avg_close', 'N/A')}, "
            f"high=${weekly_result.get('best_predictions', {}).get('next_week_avg_high', 'N/A')}, "
            f"low=${weekly_result.get('best_predictions', {}).get('next_week_avg_low', 'N/A')}"
        )
        _print_line("Line 698")
        return jsonify(weekly_result)

    except subprocess.TimeoutExpired:
        logger.error("❌ Weekly prediction timeout (>30s)")
        _print_line("Line 703")
        return jsonify({'error': 'Weekly prediction timeout'}), 504
    except Exception as e:
        logger.error(f"❌ Weekly prediction error: {str(e)}")
        _print_line("Line 707")
        return jsonify({'error': str(e)}), 500


# ============================================================================
# ERROR HANDLERS
# ============================================================================


@app.errorhandler(429)
def ratelimit_handler(e):
    """Custom response for rate limit exceeded"""
    _print_line("Line 719")
    logger.warning(f"⚠️  Rate limit exceeded: {request.remote_addr}")
    return jsonify({
        'error': 'Rate limit exceeded',
        'message': 'Too many requests. Please try again later.',
        'retry_after': e.description
    }), 429


@app.errorhandler(500)
def internal_error(e):
    """Log internal server errors"""
    _print_line("Line 731")
    logger.error(f"💥 Internal server error: {str(e)}")
    return jsonify({'error': 'Internal server error'}), 500


# ============================================================================
# DEVELOPMENT SERVER
# ============================================================================


if __name__ == '__main__':
    # Development server - DO NOT use in production
    # For production, use wsgi.py with Apache/mod_wsgi or Gunicorn
    _print_line("Line 744")
    logger.info("🚀 Starting Flask server on 127.0.0.1:5001 (proxy backend mode)...")
    app.run(
        host='127.0.0.1',
        port=5001,
        debug=False,
        threaded=True
    )
