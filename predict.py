import json
import sys
from datetime import timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

try:
    import xgboost as xgb
    XGBOOST_AVAILABLE = True
    XGBOOST_VERSION = getattr(xgb, "__version__", "unknown")
    XGBOOST_IMPORT_ERROR = None
except Exception:
    xgb = None
    XGBOOST_AVAILABLE = False
    XGBOOST_VERSION = None
    XGBOOST_IMPORT_ERROR = str(sys.exc_info()[1])


def _to_metrics(y_true, y_pred):
    return {
        'mae': float(mean_absolute_error(y_true, y_pred)),
        'rmse': float(np.sqrt(mean_squared_error(y_true, y_pred))),
        'r2': float(r2_score(y_true, y_pred))
    }


def _format_metrics(metrics):
    return f"MAE: ${metrics['mae']:.2f} | RMSE: ${metrics['rmse']:.2f} | R²: {metrics['r2']:.4f}"


def _select_best(metrics_map, tol=1e-6):
    candidates = [(name, metrics) for name, metrics in metrics_map.items() if metrics is not None]
    if not candidates:
        raise ValueError("No candidate model metrics available.")

    best_name, best_metrics = candidates[0]
    reason = "highest R²"
    for name, metrics in candidates[1:]:
        r2_better = metrics['r2'] > best_metrics['r2'] + tol
        r2_tie = abs(metrics['r2'] - best_metrics['r2']) <= tol
        mae_better = metrics['mae'] < best_metrics['mae'] - tol
        mae_tie = abs(metrics['mae'] - best_metrics['mae']) <= tol
        rmse_better = metrics['rmse'] < best_metrics['rmse'] - tol

        if r2_better or (r2_tie and mae_better) or (r2_tie and mae_tie and rmse_better):
            best_name = name
            best_metrics = metrics
            if r2_better:
                reason = "highest R²"
            elif mae_better:
                reason = "R² tie -> lower MAE"
            else:
                reason = "R² and MAE tie -> lower RMSE"
    return best_name, best_metrics, reason


def _print_runtime_header(title):
    print(f"\n{'=' * 70}", file=sys.stderr)
    print(f"{title:^70}", file=sys.stderr)
    print(f"{'=' * 70}", file=sys.stderr)
    print(f"Python executable: {sys.executable}", file=sys.stderr)
    if XGBOOST_AVAILABLE:
        print(f"XGBoost: installed (version {XGBOOST_VERSION})", file=sys.stderr)
    else:
        print(f"XGBoost: skipped (reason: {XGBOOST_IMPORT_ERROR})", file=sys.stderr)


def _model_factories():
    return {
        'Linear': lambda: Pipeline([
            ('scaler', StandardScaler()),
            ('regressor', LinearRegression())
        ]),
        'Ridge': lambda: Pipeline([
            ('scaler', StandardScaler()),
            ('regressor', Ridge(alpha=1.0))
        ]),
        'RandomForest': lambda: RandomForestRegressor(
            n_estimators=220,
            max_depth=8,
            min_samples_leaf=2,
            random_state=42,
            n_jobs=1
        ),
        'XGBoost': (
            (lambda: xgb.XGBRegressor(
                objective='reg:squarederror',
                n_estimators=140,
                max_depth=4,
                learning_rate=0.06,
                subsample=0.9,
                colsample_bytree=0.9,
                reg_lambda=1.0,
                random_state=42,
                n_jobs=1
            )) if XGBOOST_AVAILABLE else None
        )
    }


# ---------------- Daily mode (existing) ----------------
def _create_daily_features(df):
    out = df.copy()
    out['open_lag_1'] = out['open'].shift(1)
    out['high_lag_1'] = out['high'].shift(1)
    out['low_lag_1'] = out['low'].shift(1)
    out['volume_lag_1'] = out['volume'].shift(1)
    out['close_lag_1'] = out['close'].shift(1)
    out['close_lag_2'] = out['close'].shift(2)
    out['close_lag_3'] = out['close'].shift(3)
    out['ma_7'] = out['close'].rolling(window=7).mean().shift(1)
    out['volatility'] = out['close'].rolling(window=7).std().shift(1)
    return out.dropna().reset_index(drop=True)


def predict_next_day(payload):
    historical_data = payload['historical_data']
    symbol = payload.get('symbol', 'SPY')
    current_price_input = payload.get('current_price', payload.get('live_current_price'))
    current_price_source = payload.get('current_price_source', payload.get('live_current_source', 'historical_close'))

    df = pd.DataFrame(historical_data)
    if df.empty:
        raise ValueError("No historical_data provided.")

    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date').reset_index(drop=True)

    _print_runtime_header("ML STOCK PREDICTION (DAILY)")
    print(
        f"Raw data: {len(df)} days ({df['date'].iloc[0].strftime('%Y-%m-%d')} to {df['date'].iloc[-1].strftime('%Y-%m-%d')})",
        file=sys.stderr
    )

    feat_df = _create_daily_features(df)
    print(f"After feature engineering: {len(feat_df)} samples", file=sys.stderr)
    if len(feat_df) < 30:
        raise ValueError("Not enough daily samples for prediction.")

    split_idx = len(feat_df) - 20 if len(feat_df) > 45 else len(feat_df) - max(5, len(feat_df) // 5)
    train_df = feat_df.iloc[:split_idx]
    test_df = feat_df.iloc[split_idx:]
    print(f"\nTRAINING INFO\n{'-'*60}", file=sys.stderr)
    print(f"Training samples: {len(train_df)}", file=sys.stderr)
    print(f"Test samples: {len(test_df)}", file=sys.stderr)

    feature_cols = [
        'open_lag_1', 'high_lag_1', 'low_lag_1', 'volume_lag_1',
        'close_lag_1', 'close_lag_2', 'close_lag_3', 'ma_7', 'volatility'
    ]
    X_train = train_df[feature_cols]
    y_train = train_df['close']
    X_test = test_df[feature_cols]
    y_test = test_df['close']

    baseline_pred = test_df['ma_7'].values
    baseline_metrics = _to_metrics(y_test, baseline_pred)
    print(f"\nBASELINE: 7-Day Moving Average\n{'-'*60}", file=sys.stderr)
    print(_format_metrics(baseline_metrics), file=sys.stderr)

    metrics_map = {}
    fitted = {}
    preds_next = {}
    for model_name, factory in _model_factories().items():
        if factory is None:
            print(f"\n{model_name}\n{'-'*60}", file=sys.stderr)
            print(f"Skipped: {XGBOOST_IMPORT_ERROR}", file=sys.stderr)
            metrics_map[model_name] = None
            preds_next[model_name] = None
            continue
        model = factory()
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)
        metrics = _to_metrics(y_test, y_pred)
        metrics_map[model_name] = metrics
        fitted[model_name] = model
        preds_next[model_name] = float(model.predict(feat_df[feature_cols].iloc[[-1]])[0])
        print(f"\n{model_name}\n{'-'*60}", file=sys.stderr)
        if model_name == 'XGBoost':
            print(f"XGBoost: installed (version {XGBOOST_VERSION}) / trained OK", file=sys.stderr)
        print(_format_metrics(metrics), file=sys.stderr)

    best_model, best_metrics, reason = _select_best(metrics_map)
    prediction = preds_next[best_model]
    training_reference_close = float(feat_df['close'].iloc[-1])
    current_price = float(current_price_input) if current_price_input is not None else training_reference_close
    change_pct = ((prediction - current_price) / current_price) * 100

    print(f"\nMODEL SELECTION\n{'-'*60}", file=sys.stderr)
    print(f"Selected best model: {best_model}", file=sys.stderr)
    print(f"Reason: {reason}", file=sys.stderr)
    print(f"Predicted close: ${prediction:.2f}", file=sys.stderr)

    return {
        'symbol': symbol,
        'predicted_price': round(prediction, 2),
        'current_price': round(current_price, 2),
        'training_reference_close': round(training_reference_close, 2),
        'current_price_source': current_price_source,
        'predicted_change': round(change_pct, 2),
        'confidence_score': round(max(0.0, min(1.0, best_metrics['r2'])), 3),
        'raw_r2': round(best_metrics['r2'], 6),
        'r2_score': round(best_metrics['r2'], 6),
        'selected_model': best_model.lower().replace('forest', '_forest'),
        'model_type': best_model,
        'training_date': feat_df['date'].iloc[-1].strftime('%Y-%m-%d'),
        'mae': round(best_metrics['mae'], 4),
        'rmse': round(best_metrics['rmse'], 4),
        'metrics': {
            'linear': None if metrics_map.get('Linear') is None else {k: round(v, 6) for k, v in metrics_map['Linear'].items()},
            'ridge': None if metrics_map.get('Ridge') is None else {k: round(v, 6) for k, v in metrics_map['Ridge'].items()},
            'random_forest': None if metrics_map.get('RandomForest') is None else {k: round(v, 6) for k, v in metrics_map['RandomForest'].items()},
            'xgboost': None if metrics_map.get('XGBoost') is None else {k: round(v, 6) for k, v in metrics_map['XGBoost'].items()},
        },
        'model_predictions': {
            'linear': None if preds_next.get('Linear') is None else round(preds_next['Linear'], 2),
            'ridge': None if preds_next.get('Ridge') is None else round(preds_next['Ridge'], 2),
            'random_forest': None if preds_next.get('RandomForest') is None else round(preds_next['RandomForest'], 2),
            'xgboost': None if preds_next.get('XGBoost') is None else round(preds_next['XGBoost'], 2),
        }
    }


# ---------------- Weekly mode (new) ----------------
def _build_weekly_frame(df):
    out = df.copy()
    out['iso_year'] = out['date'].dt.isocalendar().year.astype(int)
    out['iso_week'] = out['date'].dt.isocalendar().week.astype(int)

    weekly = out.groupby(['iso_year', 'iso_week'], as_index=False).agg(
        wk_start=('date', 'min'),
        wk_end=('date', 'max'),
        wk_avg_close=('close', 'mean'),
        wk_avg_high=('high', 'mean'),
        wk_avg_low=('low', 'mean'),
        wk_avg_volume=('volume', 'mean'),
        wk_first_close=('close', 'first'),
        wk_last_close=('close', 'last'),
        wk_volatility=('close', lambda s: float(np.std(s, ddof=0))),
        day_count=('close', 'count')
    )

    weekly['wk_return'] = (weekly['wk_last_close'] / weekly['wk_first_close']) - 1.0
    weekly = weekly.sort_values(['wk_start']).reset_index(drop=True)
    return weekly


def _exclude_ongoing_week(weekly):
    if weekly.empty:
        return weekly
    today = pd.Timestamp.now()
    today_iso = today.isocalendar()
    mask = ~(
        (weekly['iso_year'] == int(today_iso.year)) &
        (weekly['iso_week'] == int(today_iso.week))
    )
    filtered = weekly.loc[mask].copy().reset_index(drop=True)
    return filtered


def _create_weekly_features(weekly):
    out = weekly.copy()
    out['wk_avg_close_lag1'] = out['wk_avg_close'].shift(1)
    out['wk_avg_close_lag2'] = out['wk_avg_close'].shift(2)
    out['wk_avg_high_lag1'] = out['wk_avg_high'].shift(1)
    out['wk_avg_high_lag2'] = out['wk_avg_high'].shift(2)
    out['wk_return_lag1'] = out['wk_return'].shift(1)
    out['wk_return_lag2'] = out['wk_return'].shift(2)
    out['wk_volatility_lag1'] = out['wk_volatility'].shift(1)
    out['wk_volatility_lag2'] = out['wk_volatility'].shift(2)
    return out


def _evaluate_weekly_target(eval_df, latest_features, feature_cols, target_col):
    split_idx = int(len(eval_df) * 0.8)
    split_idx = min(max(split_idx, 8), len(eval_df) - 2)
    train_df = eval_df.iloc[:split_idx]
    test_df = eval_df.iloc[split_idx:]

    X_train = train_df[feature_cols]
    y_train = train_df[target_col]
    X_test = test_df[feature_cols]
    y_test = test_df[target_col]

    metrics_map = {}
    pred_map = {}
    for model_name, factory in _model_factories().items():
        if factory is None:
            metrics_map[model_name] = None
            pred_map[model_name] = None
            continue

        model = factory()
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)
        metrics = _to_metrics(y_test, y_pred)
        next_pred = float(model.predict(latest_features[feature_cols])[0])

        metrics_map[model_name] = metrics
        pred_map[model_name] = next_pred
    best_model, best_metrics, reason = _select_best(metrics_map)
    return metrics_map, pred_map, best_model, best_metrics, reason, len(train_df), len(test_df)


def predict_next_week(payload):
    historical_data = payload['historical_data']
    symbol = payload.get('symbol', 'SPY')

    df = pd.DataFrame(historical_data)
    if df.empty:
        raise ValueError("No historical_data provided.")
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date').reset_index(drop=True)

    print(f"\n{'='*60}", file=sys.stderr)
    print(f"{'ML STOCK PREDICTION (WEEKLY)':^60}", file=sys.stderr)
    print(f"{'='*60}", file=sys.stderr)
    print(f"Python executable: {sys.executable}", file=sys.stderr)
    if XGBOOST_AVAILABLE:
        print(f"XGBoost: installed (version {XGBOOST_VERSION})", file=sys.stderr)
    else:
        print(f"XGBoost: skipped (reason: {XGBOOST_IMPORT_ERROR})", file=sys.stderr)
    print(
        f"Raw data: {len(df)} daily rows ({df['date'].iloc[0].strftime('%Y-%m-%d')} to {df['date'].iloc[-1].strftime('%Y-%m-%d')})",
        file=sys.stderr
    )

    weekly = _build_weekly_frame(df)
    weekly = _exclude_ongoing_week(weekly)
    if len(weekly) < 10:
        raise ValueError("Not enough completed weeks for weekly prediction (need at least 10).")

    weekly_feat = _create_weekly_features(weekly)
    feature_cols = [
        'wk_avg_close', 'wk_avg_high', 'wk_avg_low', 'wk_avg_volume', 'wk_return', 'wk_volatility',
        'wk_avg_close_lag1', 'wk_avg_close_lag2',
        'wk_avg_high_lag1', 'wk_avg_high_lag2',
        'wk_return_lag1', 'wk_return_lag2',
        'wk_volatility_lag1', 'wk_volatility_lag2'
    ]

    latest_feature_row = weekly_feat.dropna(subset=feature_cols).iloc[[-1]]
    eval_df = weekly_feat.copy()
    eval_df['y_close'] = eval_df['wk_avg_close'].shift(-1)
    eval_df['y_high'] = eval_df['wk_avg_high'].shift(-1)
    eval_df['y_low'] = eval_df['wk_avg_low'].shift(-1)
    eval_df = eval_df.dropna(subset=feature_cols + ['y_close', 'y_high', 'y_low']).reset_index(drop=True)

    if len(eval_df) < 10:
        raise ValueError("Not enough completed weeks after feature engineering for weekly prediction.")

    print(f"After weekly feature engineering: {len(eval_df)} samples", file=sys.stderr)
    split_idx = int(len(eval_df) * 0.8)
    split_idx = min(max(split_idx, 8), len(eval_df) - 2)
    print(f"Training samples: {split_idx}", file=sys.stderr)
    print(f"Test samples: {len(eval_df) - split_idx}", file=sys.stderr)

    close_metrics, close_preds, best_close_model, best_close_metrics, close_reason, _, _ = _evaluate_weekly_target(
        eval_df, latest_feature_row, feature_cols, 'y_close'
    )
    high_metrics, high_preds, best_high_model, best_high_metrics, high_reason, _, _ = _evaluate_weekly_target(
        eval_df, latest_feature_row, feature_cols, 'y_high'
    )
    low_metrics, low_preds, best_low_model, best_low_metrics, low_reason, _, _ = _evaluate_weekly_target(
        eval_df, latest_feature_row, feature_cols, 'y_low'
    )
    latest_completed_week = weekly.iloc[-1]
    next_week_start = latest_completed_week['wk_start'] + timedelta(days=7)
    forecast_week_label = f"Week of {next_week_start.strftime('%b %d, %Y')}"

    best_next_close = float(close_preds[best_close_model])
    best_next_high = float(high_preds[best_high_model])
    best_next_low = float(low_preds[best_low_model])

    print(f"\nWEEKLY AVG CLOSE", file=sys.stderr)
    print(f"{'-' * 60}", file=sys.stderr)
    for model_name in ['Linear', 'Ridge', 'RandomForest', 'XGBoost']:
        m = close_metrics.get(model_name)
        if m is None:
            print(f"{model_name} → Skipped: {XGBOOST_IMPORT_ERROR}", file=sys.stderr)
        else:
            print(f"{model_name} → MAE={m['mae']:.4f}, RMSE={m['rmse']:.4f}, R²={m['r2']:.4f}", file=sys.stderr)
    print(f"Selected best model: {best_close_model} ({close_reason})", file=sys.stderr)
    print(f"Predicted next week avg close: {best_next_close:.4f}", file=sys.stderr)

    print(f"\nWEEKLY AVG HIGH", file=sys.stderr)
    print(f"{'-' * 60}", file=sys.stderr)
    for model_name in ['Linear', 'Ridge', 'RandomForest', 'XGBoost']:
        m = high_metrics.get(model_name)
        if m is None:
            print(f"{model_name} → Skipped: {XGBOOST_IMPORT_ERROR}", file=sys.stderr)
        else:
            print(f"{model_name} → MAE={m['mae']:.4f}, RMSE={m['rmse']:.4f}, R²={m['r2']:.4f}", file=sys.stderr)
    print(f"Selected best model: {best_high_model} ({high_reason})", file=sys.stderr)
    print(f"Predicted next week avg high: {best_next_high:.4f}", file=sys.stderr)

    print(f"\nWEEKLY AVG LOW", file=sys.stderr)
    print(f"{'-' * 60}", file=sys.stderr)
    for model_name in ['Linear', 'Ridge', 'RandomForest', 'XGBoost']:
        m = low_metrics.get(model_name)
        if m is None:
            print(f"{model_name} → Skipped: {XGBOOST_IMPORT_ERROR}", file=sys.stderr)
        else:
            print(f"{model_name} → MAE={m['mae']:.4f}, RMSE={m['rmse']:.4f}, R²={m['r2']:.4f}", file=sys.stderr)
    print(f"Selected best model: {best_low_model} ({low_reason})", file=sys.stderr)
    print(f"Predicted next week avg low: {best_next_low:.4f}", file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)

    models_payload = {}
    for model_name in ['Linear', 'Ridge', 'RandomForest', 'XGBoost']:
        close_m = close_metrics.get(model_name)
        high_m = high_metrics.get(model_name)
        low_m = low_metrics.get(model_name)
        if close_m is None or high_m is None or low_m is None:
            models_payload[model_name] = None
            continue
        models_payload[model_name] = {
            'pred_close': round(float(close_preds[model_name]), 4),
            'pred_high': round(float(high_preds[model_name]), 4),
            'pred_low': round(float(low_preds[model_name]), 4),
            'r2_close': round(close_m['r2'], 6),
            'mae_close': round(close_m['mae'], 6),
            'rmse_close': round(close_m['rmse'], 6),
            'r2_high': round(high_m['r2'], 6),
            'mae_high': round(high_m['mae'], 6),
            'rmse_high': round(high_m['rmse'], 6),
            'r2_low': round(low_m['r2'], 6),
            'mae_low': round(low_m['mae'], 6),
            'rmse_low': round(low_m['rmse'], 6),
        }

    result = {
        'symbol': symbol,
        'horizon': 'weekly',
        'forecast_week_label': forecast_week_label,
        'best_predictions': {
            'next_week_avg_close': round(best_next_close, 4),
            'next_week_avg_high': round(best_next_high, 4),
            'next_week_avg_low': round(best_next_low, 4),
        },
        'selected_models': {
            'close_model': best_close_model,
            'high_model': best_high_model,
            'low_model': best_low_model,
            'close_r2': round(best_close_metrics['r2'], 6),
            'high_r2': round(best_high_metrics['r2'], 6),
            'low_r2': round(best_low_metrics['r2'], 6),
            'common_r2': round((best_close_metrics['r2'] + best_high_metrics['r2'] + best_low_metrics['r2']) / 3.0, 6),
        },
        'models': models_payload,
    }
    if not XGBOOST_AVAILABLE:
        result['xgboost_skip_reason'] = XGBOOST_IMPORT_ERROR
    return result


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        weekly_mode = False
        if args and args[0] == '--weekly':
            weekly_mode = True
            args = args[1:]

        if len(args) < 1:
            print(json.dumps({'error': 'No input data'}))
            sys.exit(1)

        payload = json.loads(args[0])
        result = predict_next_week(payload) if weekly_mode else predict_next_day(payload)
        print(json.dumps(result))
    except Exception as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        sys.exit(1)
