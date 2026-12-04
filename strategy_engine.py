"""Shared research engine: config schema, data layer, signals, execution plan, simulator, metrics.

Both runners consume the SAME execution plan (``build_positions``), so they cannot drift apart.

Conventions (all tested in tests/test_engine.py):
* A signal is computed from bar i's close and filled at bar i+1's open.
* ``exec_pos[j]`` is the position held over bar j (open[j] -> open[j+1]).
* Equity is marked to market at every bar open, after fills at that open.
* Cached funding is applied at its actual UTC settlement timestamps, including 1/2/4/6-hour schedules.
  The 00/08/16 UTC schedule remains the fallback/reference for legacy coverage and fallback rates. Strict
  cached_required mode rejects missing data and gaps longer than eight hours.
* Fills: entry/exit price = open * (1 +/- slippage); fee = fee_per_side * fill notional.
* Position size is fixed at entry: ``equity * equity_fraction * leverage`` (no intra-trade rebalancing).
* An open position is closed at the last bar's close ("end_of_data") with the same costs.
* Leverage > 1 requires an explicit margin model. Fixed-MMR proxies use a fixed maintenance-margin rate.
  The isolated tiered proxy uses a timestamped current OKX linear-USDT tier snapshot and mark OHLC for triggers,
  but traded OHLC for estimated fills. It is not a historical tier schedule or an exchange liquidation engine.
"""
from __future__ import annotations

import copy
import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
import platform
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

import signals as sg

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"

TF_MINUTES = {"5m": 5, "15m": 15, "1H": 60}
FUNDING_SETTLEMENT_HOURS_UTC = (0, 8, 16)      # standard 8h reference/fallback; cached settlements may be more frequent
_TF_ALIAS = {"5m": "5m", "15m": "15m", "1H": "1H", "1h": "1H"}


apply_trend_state = sg.apply_trend_state          # re-exported: tests and tools import it from here


class ConfigError(ValueError):
    """Invalid or unsupported strategy configuration."""


class DataError(ValueError):
    """Missing or malformed market data."""


# ------------------------------------------------------------------ config
_ALLOWED = {
    "strategy_id": None, "name": None,
    "data": {"instrument": None, "timeframe": None, "higher_timeframe": None, "start": None, "end": None},
    "signals": {"type": None, "variant": None, "overlay": None,  # MTF family selectors
                "higher_timeframe": {"fast_ema": None, "slow_ema": None, "require_alignment": None,
                                     "mode": None, "max_gap": None}},
    "exits": {"atr_period": None, "stop_atr": None, "trail_atr": None, "max_hold_bars": None,
              "giveback_atr": None, "giveback_frac": None},
    "execution": {"signal_execution": None, "position_mode": None, "leverage": None, "pyramiding": None,
                  "flat_before_funding": {"enabled": None, "bars_before": None, "funding_hours_utc": None}},
    "risk": {"position_sizing": None, "equity_fraction": None, "initial_equity": None,
             "margin_model": None, "maintenance_margin_rate": None, "margin_spec_dir": None},
    "costs": {"fee_per_side": None, "slippage_per_side": None, "liquidation_fee_rate": None,
              "funding": {"mode": None, "fallback_rate_per_8h": None}},
    "validation": {"data_source": None, "out_of_sample_fraction": None},
}

_DEFAULTS = {
    "name": "",
    "signals": {"type": "ema_trend", "overlay": None,
                "higher_timeframe": {"require_alignment": True, "mode": "trend_follow", "max_gap": 0.01}},
    "exits": {"atr_period": 14, "stop_atr": None, "trail_atr": None, "max_hold_bars": None,
              "giveback_atr": None, "giveback_frac": None},
    "execution": {"signal_execution": "next_bar_open", "position_mode": "long_short", "leverage": 1,
                  "pyramiding": False,
                  "flat_before_funding": {"enabled": False, "bars_before": 1, "funding_hours_utc": [0, 8, 16]}},
    "risk": {"position_sizing": "equity_fraction", "margin_model": "none",
             "maintenance_margin_rate": 0.005, "margin_spec_dir": "risk_specs"},
    "costs": {"liquidation_fee_rate": 0.005,
              "funding": {"mode": "none", "fallback_rate_per_8h": 0.0}},
    "validation": {"data_source": "local_okx_cache", "out_of_sample_fraction": 0.3},
}

_REQUIRED = [
    "strategy_id", "data.instrument", "data.timeframe", "data.higher_timeframe", "data.start", "data.end",
    "signals.higher_timeframe.fast_ema",
    "signals.higher_timeframe.slow_ema", "risk.equity_fraction", "risk.initial_equity",
    "costs.fee_per_side", "costs.slippage_per_side",
]

_LEGACY_HINTS = {
    "execution.force_flat_at_utc": "replaced by execution.flat_before_funding {enabled, bars_before, funding_hours_utc}",
    "execution.force_flat_before_funding": "replaced by execution.flat_before_funding {enabled, bars_before, funding_hours_utc}",
}


def _check_keys(user, allowed, path, errors):
    for k, v in user.items():
        dotted = f"{path}.{k}" if path else k
        if k not in allowed:
            hint = _LEGACY_HINTS.get(dotted)
            errors.append(f"unknown key '{dotted}'" + (f" ({hint})" if hint else ""))
        elif isinstance(allowed[k], dict):
            if not isinstance(v, dict):
                errors.append(f"'{dotted}' must be a mapping, got {type(v).__name__}")
            else:
                _check_keys(v, allowed[k], dotted, errors)


def _merge(defaults, user):
    out = copy.deepcopy(defaults)
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _get(cfg, dotted):
    node = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _ts(value, key, errors):
    try:
        t = pd.Timestamp(value)
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        return t.isoformat()
    except Exception:  # noqa: BLE001
        errors.append(f"'{key}' is not a valid timestamp: {value!r}")
        return value


def validate_config(raw):
    """Return a normalised deep copy of ``raw`` or raise ConfigError listing every problem."""
    if not isinstance(raw, dict):
        raise ConfigError("config must be a mapping")
    errors: list[str] = []
    raw_sig = raw.get("signals")
    stype = raw_sig.get("type", "ema_trend") if isinstance(raw_sig, dict) else "ema_trend"
    mtf_type = "mtf_ema_rsi_macd"
    custom_types = {mtf_type, "ema50_bounce_trend"}
    if stype not in sg.FAMILIES and stype not in custom_types:
        raise ConfigError(f"'signals.type' must be one of {sorted((*sg.FAMILIES, *custom_types))}, got {stype!r}")
    fam = sg.FAMILIES.get(stype)
    allowed = copy.deepcopy(_ALLOWED)
    if fam is not None:
        allowed["signals"].update({p.name: None for p in fam.params})
    _check_keys(raw, allowed, "", errors)
    if errors:
        raise ConfigError("; ".join(errors))
    defaults = {"signals": {p.name: p.default for p in fam.params if not p.required}} if fam else {}
    cfg = _merge(_merge(_DEFAULTS, defaults), raw)
    required = list(_REQUIRED)
    if mtf_type == stype:
        required = [x for x in required if x not in {"signals.higher_timeframe.fast_ema", "signals.higher_timeframe.slow_ema"}]
        required += ["signals.variant"]
    elif stype == "ema50_bounce_trend":
        required = [x for x in required if x not in {"signals.higher_timeframe.fast_ema", "signals.higher_timeframe.slow_ema"}]
    else:
        required += [f"signals.{p.name}" for p in fam.params if p.required]

    for dotted in required:
        if _get(cfg, dotted) is None:
            errors.append(f"missing required key '{dotted}'")
    if errors:
        raise ConfigError("; ".join(errors))

    def num(dotted, lo=None, hi=None, lo_incl=True, hi_incl=True):
        v = _get(cfg, dotted)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            errors.append(f"'{dotted}' must be a number, got {v!r}")
            return
        if lo is not None and (v < lo if lo_incl else v <= lo):
            errors.append(f"'{dotted}' must be {'>=' if lo_incl else '>'} {lo}, got {v}")
        if hi is not None and (v > hi if hi_incl else v >= hi):
            errors.append(f"'{dotted}' must be {'<=' if hi_incl else '<'} {hi}, got {v}")

    def one_of(dotted, options):
        v = _get(cfg, dotted)
        if v not in options:
            errors.append(f"'{dotted}' must be one of {sorted(options)}, got {v!r}")

    d = cfg["data"]
    for key in ("timeframe", "higher_timeframe"):
        if d[key] not in _TF_ALIAS:
            errors.append(f"'data.{key}' must be one of {sorted(_TF_ALIAS)}, got {d[key]!r}")
        else:
            d[key] = _TF_ALIAS[d[key]]
    d["start"], d["end"] = _ts(d["start"], "data.start", errors), _ts(d["end"], "data.end", errors)
    if not errors and pd.Timestamp(d["start"]) >= pd.Timestamp(d["end"]):
        errors.append("'data.start' must be before 'data.end'")
    if not errors and TF_MINUTES[d["higher_timeframe"]] < TF_MINUTES[d["timeframe"]]:
        errors.append("'data.higher_timeframe' must not be shorter than 'data.timeframe'")

    s = cfg["signals"]
    hs = s["higher_timeframe"]
    if stype == "mtf_ema_rsi_macd":
        from mtf_ema_rsi_macd import VARIANTS, OVERLAYS
        if s["variant"] not in VARIANTS:
            errors.append(f"'signals.variant' must be one of {list(VARIANTS)}, got {s['variant']!r}")
        if s.get("overlay") not in (None, *OVERLAYS):
            errors.append(f"'signals.overlay' must be null or one of {list(OVERLAYS)}, got {s.get('overlay')!r}")
        hi_min, lo_min = TF_MINUTES.get(d["higher_timeframe"]), TF_MINUTES.get(d["timeframe"])
        if hi_min and lo_min and (hi_min <= lo_min or hi_min % lo_min):
            errors.append("'data.higher_timeframe' must be an integer multiple of 'data.timeframe' for MTF strategies")
        if (hi_min, lo_min) not in {(60, 15), (15, 5)}:
            errors.append("MTF EMA/RSI/MACD supports only 1H/15m and 15m/5m timeframe pairs")
    elif stype == "ema50_bounce_trend":
        if (TF_MINUTES.get(d["higher_timeframe"]), TF_MINUTES.get(d["timeframe"])) != (60, 15):
            errors.append("EMA50 bounce trend-follow v1 requires 1H regime and 15m entry timeframes")
    else:
        sg.validate_params(s, stype, errors)
    if stype not in {"mtf_ema_rsi_macd", "ema50_bounce_trend"} and not all(isinstance(x, int) and not isinstance(x, bool) and x >= 1 for x in (hs["fast_ema"], hs["slow_ema"])):
        errors.append("'signals.higher_timeframe.fast_ema' and 'slow_ema' must be integers >= 1")
    elif stype not in {"mtf_ema_rsi_macd", "ema50_bounce_trend"} and hs["fast_ema"] >= hs["slow_ema"]:
        errors.append(f"'signals.higher_timeframe.fast_ema' ({hs['fast_ema']}) must be smaller than slow_ema "
                      f"({hs['slow_ema']})")
    if not isinstance(hs["require_alignment"], bool):
        errors.append("'signals.higher_timeframe.require_alignment' must be true or false")
    one_of("signals.higher_timeframe.mode", {"trend_follow", "range_only"})
    num("signals.higher_timeframe.max_gap", 0, lo_incl=False)

    ex = cfg["exits"]
    if stype in {mtf_type, "ema50_bounce_trend"}:
        if ex["atr_period"] != 14:
            errors.append(f"{stype} requires exits.atr_period = 14")
        if ex["stop_atr"] != 2.0:
            errors.append(f"{stype} requires exits.stop_atr = 2.0")
        if any(ex[key] is not None for key in ("trail_atr", "max_hold_bars", "giveback_atr", "giveback_frac")):
            errors.append(f"{stype} v1 does not allow trailing, time or giveback exits")
    if not (isinstance(ex["atr_period"], int) and not isinstance(ex["atr_period"], bool) and ex["atr_period"] >= 1):
        errors.append(f"'exits.atr_period' must be an integer >= 1, got {ex['atr_period']!r}")
    for key in ("stop_atr", "trail_atr", "giveback_atr"):
        v = ex[key]
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0):
            errors.append(f"'exits.{key}' must be null or a number > 0, got {v!r}")
    gf = ex["giveback_frac"]
    if (ex["giveback_atr"] is None) != (gf is None):
        errors.append("'exits.giveback_atr' and 'exits.giveback_frac' must be set together (or both null)")
    elif gf is not None and (isinstance(gf, bool) or not isinstance(gf, (int, float)) or not 0 < gf < 1):
        errors.append(f"'exits.giveback_frac' must be a number strictly between 0 and 1, got {gf!r}")
    mh = ex["max_hold_bars"]
    if mh is not None and not (isinstance(mh, int) and not isinstance(mh, bool) and mh >= 1):
        errors.append(f"'exits.max_hold_bars' must be null or an integer >= 1, got {mh!r}")

    e = cfg["execution"]
    one_of("execution.signal_execution", {"next_bar_open"})
    one_of("execution.position_mode", {"long_short", "long_only", "short_only"})
    num("execution.leverage", 0, lo_incl=False)
    if e["pyramiding"] is not False:
        errors.append("'execution.pyramiding' must be false (adding to positions is not supported)")
    fb = e["flat_before_funding"]
    if not isinstance(fb["enabled"], bool):
        errors.append("'execution.flat_before_funding.enabled' must be true or false")
    if not (isinstance(fb["bars_before"], int) and not isinstance(fb["bars_before"], bool) and fb["bars_before"] >= 1):
        errors.append("'execution.flat_before_funding.bars_before' must be an integer >= 1")
    hrs = fb["funding_hours_utc"]
    if not (isinstance(hrs, list) and hrs and all(isinstance(h, int) and 0 <= h <= 23 for h in hrs)):
        errors.append("'execution.flat_before_funding.funding_hours_utc' must be a non-empty list of hours 0-23")

    one_of("risk.position_sizing", {"equity_fraction"})
    one_of("risk.margin_model", {"none", "fixed_mmr_candle_proxy", "fixed_mmr_mark_candle_proxy",
                                 "okx_isolated_tiered_mark_proxy"})
    if not isinstance(cfg["risk"]["margin_spec_dir"], str) or not cfg["risk"]["margin_spec_dir"].strip():
        errors.append("'risk.margin_spec_dir' must be a non-empty path string")
    num("risk.equity_fraction", 0, 1, lo_incl=False)
    num("risk.initial_equity", 0, lo_incl=False)
    num("risk.maintenance_margin_rate", 0, 1, lo_incl=False, hi_incl=False)
    if (isinstance(e["leverage"], (int, float)) and not isinstance(e["leverage"], bool)
            and e["leverage"] > 1 and cfg["risk"]["margin_model"] == "none"):
        errors.append("'risk.margin_model' must be a supported margin proxy when execution.leverage > 1")
    num("costs.fee_per_side", 0)
    num("costs.slippage_per_side", 0, 1, hi_incl=False)
    num("costs.liquidation_fee_rate", 0, 1)
    one_of("costs.funding.mode", {"none", "cached_when_available", "cached_with_fallback", "cached_required"})
    num("costs.funding.fallback_rate_per_8h")
    num("validation.out_of_sample_fraction", 0, 1, hi_incl=False)

    if errors:
        raise ConfigError("; ".join(errors))
    return cfg


def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        return validate_config(yaml.safe_load(f))


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# -------------------------------------------------------------------- data
def _ns_utc_index(idx):
    return idx.as_unit("ns") if hasattr(idx, "as_unit") else idx


def _read_candles(files, minutes):
    parts = []
    for f in files:
        x = pd.read_csv(f, compression="gzip")
        col = "timestamp_utc" if "timestamp_utc" in x.columns else "timestamp"
        x[col] = pd.to_datetime(x[col], utc=True)
        x = x.set_index(col)
        x.index.name = "timestamp"
        if "confirm" in x.columns:
            x = x[x["confirm"] == 1]          # never trade on a still-forming candle
        parts.append(x)
    df = pd.concat(parts).sort_index()
    df.index = _ns_utc_index(df.index)
    if df.index.has_duplicates:
        raise DataError(f"duplicate timestamps in {[Path(f).name for f in files]}")
    gaps = int((df.index.to_series().diff().dropna() != pd.Timedelta(minutes=minutes)).sum())
    if gaps:
        warnings.warn(f"{gaps} timestamp gap(s) in {[Path(f).name for f in files]}", stacklevel=3)
    return df


def _candle_files(data_dir, instrument, tf):
    files = sorted(Path(data_dir).glob(f"{instrument}_{tf}_*.csv.gz"))
    if not files:
        raise DataError(f"no candle file matching {instrument}_{tf}_*.csv.gz in {data_dir}")
    return files


def _mark_files(data_dir, instrument, tf):
    files = sorted(Path(data_dir).glob(f"{instrument}_mark_{tf}_*.csv.gz"))
    if not files:
        raise DataError(f"no mark-price file matching {instrument}_mark_{tf}_*.csv.gz in {data_dir}")
    return files


def load_mark_data(cfg, data_dir=DATA_DIR, expected_index=None):
    """Load confirmed mark-price OHLC and optionally require exact candle-index alignment."""
    d = cfg["data"]
    mark = _read_candles(_mark_files(data_dir, d["instrument"], d["timeframe"]),
                         TF_MINUTES[d["timeframe"]])
    required = {"open", "high", "low", "close", "confirm"}
    if not required.issubset(mark.columns):
        raise DataError(f"mark-price cache is missing columns: {sorted(required - set(mark.columns))}")
    values = mark[["open", "high", "low", "close"]].to_numpy(float)
    if not np.isfinite(values).all() or (values <= 0).any():
        raise DataError("mark-price cache contains non-finite or non-positive OHLC values")
    if (mark["high"] < mark[["open", "low", "close"]].max(axis=1)).any():
        raise DataError("mark-price cache contains inconsistent high prices")
    if (mark["low"] > mark[["open", "high", "close"]].min(axis=1)).any():
        raise DataError("mark-price cache contains inconsistent low prices")
    if expected_index is not None:
        expected = pd.DatetimeIndex(expected_index)
        mark = mark.reindex(expected)
        if mark[["open", "high", "low", "close"]].isna().any().any():
            raise DataError("mark-price cache does not exactly cover every traded candle in the execution plan")
        mark.index = expected
    return mark


def _margin_spec_path(cfg, data_dir=DATA_DIR):
    return Path(data_dir) / cfg["risk"]["margin_spec_dir"] / f'{cfg["data"]["instrument"]}_isolated_risk_spec.json'


def load_margin_spec(cfg, data_dir=DATA_DIR):
    """Load and revalidate the current isolated linear-USDT position-tier snapshot."""
    path = _margin_spec_path(cfg, data_dir)
    if not path.is_file():
        raise DataError(f"tiered margin model requires an OKX risk-spec snapshot: {path}")
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError(f"cannot read OKX risk-spec snapshot {path}: {exc}") from exc
    if not isinstance(spec, dict) or spec.get("schema_version") != 1 or spec.get("snapshot_type") != "current_public_risk_spec":
        raise DataError(f"unsupported OKX risk-spec schema in {path}")
    if spec.get("instId") != cfg["data"]["instrument"]:
        raise DataError("OKX risk-spec instrument does not match data.instrument")
    if spec.get("tdMode") != "isolated":
        raise DataError("okx_isolated_tiered_mark_proxy requires an isolated position-tier snapshot")
    instrument = spec.get("instrument")
    if not isinstance(instrument, dict):
        raise DataError(f"invalid instrument section in OKX risk-spec snapshot {path}")
    source = spec.get("source")
    if not isinstance(source, dict) or source.get("tier_schedule_is_historical") is not False:
        raise DataError("tiered margin snapshot must be explicitly marked as a current, non-historical schedule")
    if (instrument.get("instId") != cfg["data"]["instrument"] or instrument.get("instType") != "SWAP"
            or instrument.get("ctType") != "linear" or instrument.get("settleCcy") != "USDT"
            or instrument.get("state") != "live"):
        raise DataError("tiered margin snapshot must describe a live linear USDT-settled SWAP")
    if not instrument.get("instFamily") or not instrument.get("ctValCcy") or instrument.get("ctValCcy") != instrument.get("instFamily", "").split("-")[0]:
        raise DataError("tiered margin snapshot has inconsistent linear contract value currency")
    try:
        for field in ("ctVal", "ctMult", "lotSz", "minSz", "tickSz"):
            value = Decimal(str(instrument[field]))
            if not value.is_finite() or value <= 0:
                raise ValueError(field)
        tiers = spec["tiers"]
        if not isinstance(tiers, list) or not tiers:
            raise ValueError("tiers")
        previous = None
        previous_tier_no = None
        seen = set()
        for row in tiers:
            tier_no = int(row["tier"])
            if tier_no in seen:
                raise ValueError("duplicate tier")
            if previous_tier_no is not None and tier_no <= previous_tier_no:
                raise ValueError("tier numbers are not strictly increasing")
            seen.add(tier_no)
            previous_tier_no = tier_no
            minimum, maximum = Decimal(str(row["minSz"])), Decimal(str(row["maxSz"]))
            mmr, imr = Decimal(str(row["mmr"])), Decimal(str(row["imr"]))
            max_lever = Decimal(str(row["maxLever"]))
            if (not all(v.is_finite() for v in (minimum, maximum, mmr, imr, max_lever))
                    or minimum < 0 or maximum <= minimum or mmr <= 0 or imr < mmr
                    or mmr >= 1 or imr >= 1 or max_lever < 1):
                raise ValueError(f"tier {tier_no} values")
            if previous is not None:
                if (minimum < previous["minSz"] or maximum <= previous["maxSz"]
                        or mmr < previous["mmr"] or imr < previous["imr"]
                        or max_lever > previous["maxLever"]):
                    raise ValueError("non-monotonic tier schedule")
            previous = {"minSz": minimum, "maxSz": maximum, "mmr": mmr,
                        "imr": imr, "maxLever": max_lever}
        stamp = pd.Timestamp(spec["retrieved_at_utc"])
        if stamp.tzinfo is None or stamp.utcoffset() != pd.Timedelta(0):
            raise ValueError("snapshot timestamp must be UTC and timezone-aware")
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise DataError(f"invalid OKX risk-spec snapshot {path}: {exc}") from exc
    return spec


def load_data(cfg, data_dir=DATA_DIR):
    d = cfg["data"]
    df = _read_candles(_candle_files(data_dir, d["instrument"], d["timeframe"]), TF_MINUTES[d["timeframe"]])
    h = _read_candles(_candle_files(data_dir, d["instrument"], d["higher_timeframe"]),
                      TF_MINUTES[d["higher_timeframe"]])
    start, end = pd.Timestamp(d["start"]), pd.Timestamp(d["end"])
    df = df.loc[start:end].copy()
    if df.empty:
        raise DataError(f"no {d['timeframe']} candles between {start} and {end}")
    return df, h.loc[:end].copy()


def load_funding(cfg, data_dir=DATA_DIR):
    """Load realised rates per UTC settlement; cached_required fails closed when the cache is missing."""
    empty = pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    if cfg["costs"]["funding"]["mode"] == "none":
        return empty
    files = sorted(Path(data_dir).glob(f"{cfg['data']['instrument']}_funding_*.csv.gz"))
    if not files:
        if cfg["costs"]["funding"]["mode"] == "cached_required":
            raise DataError("funding mode cached_required needs a funding cache; missing history is not treated as zero")
        return empty
    x = pd.concat([pd.read_csv(f, compression="gzip") for f in files])
    if cfg["costs"]["funding"]["mode"] == "cached_required" and "realized_rate" not in x.columns:
        raise DataError("funding mode cached_required requires realised settlement rates, not estimated fundingRate")
    x["funding_time_utc"] = pd.to_datetime(x["funding_time_utc"], utc=True)
    col = "realized_rate" if "realized_rate" in x.columns else "funding_rate"
    s = x.set_index("funding_time_utc")[col].astype(float).sort_index()
    s.index = _ns_utc_index(s.index)
    if s.index.has_duplicates:
        for ts, group in s.groupby(level=0):
            if group.nunique(dropna=False) > 1:
                raise DataError(f"conflicting duplicate realised funding rates at {ts.isoformat()}")
        s = s[~s.index.duplicated(keep="last")]
    if not np.isfinite(s.to_numpy(float)).all():
        raise DataError("funding cache contains non-finite realised rates")
    return s


def data_fingerprint(cfg, data_dir=DATA_DIR):
    """sha256 of every data file this config reads (candles for both timeframes; funding when it is used)."""
    d = cfg["data"]
    files = list(_candle_files(data_dir, d["instrument"], d["timeframe"]))
    files += list(_candle_files(data_dir, d["instrument"], d["higher_timeframe"]))
    if cfg["costs"]["funding"]["mode"] != "none":
        files += sorted(Path(data_dir).glob(f"{d['instrument']}_funding_*.csv.gz"))
    if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"}:
        files += _mark_files(data_dir, d["instrument"], d["timeframe"])
    if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy":
        spec_path = _margin_spec_path(cfg, data_dir)
        if not spec_path.is_file():
            raise DataError(f"tiered margin model requires an OKX risk-spec snapshot: {spec_path}")
        files.append(spec_path)
    return {f.name: file_sha256(f) for f in sorted(set(files))}


def run_info(cfg, data_dir=DATA_DIR):
    """Provenance stored with every result: what data and which library versions produced it."""
    return {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
            "data_sha256": data_fingerprint(cfg, data_dir)}


# ----------------------------------------------------------------- signals
def build_signals(df, htf, cfg):
    """Bars -> raw target -> target after the shared optional exit layer."""
    s = cfg["signals"]
    if s["type"] == "ema50_bounce_trend":
        out = df.copy()
        h = htf[["close"]].copy()
        h["ema50"] = h["close"].ewm(span=50, adjust=False, min_periods=50).mean()
        h["long_regime"] = h["close"] > h["ema50"]
        h["short_regime"] = h["close"] < h["ema50"]
        h["long_bias"] = h["long_regime"] & (h["ema50"] > h["ema50"].shift(4))
        h["short_bias"] = h["short_regime"] & (h["ema50"] < h["ema50"].shift(4))
        h = h[["long_regime", "short_regime", "long_bias", "short_bias"]].shift(1)
        out = pd.merge_asof(out.sort_index(), h.sort_index(), left_index=True, right_index=True, direction="backward")
        long_entry_ok = out["long_bias"].fillna(False).to_numpy(bool)
        short_entry_ok = out["short_bias"].fillna(False).to_numpy(bool)
        long_regime = out["long_regime"].fillna(False).to_numpy(bool)
        short_regime = out["short_regime"].fillna(False).to_numpy(bool)
        close, op = out["close"], out["open"]
        ema = close.ewm(span=50, adjust=False, min_periods=50).mean()
        long_entry = ((out["low"] <= ema) & (close > ema) & (close > op) & long_entry_ok)
        short_entry = ((out["high"] >= ema) & (close < ema) & (close < op) & short_entry_ok)
        long_exit = ((close < ema) | ~out["long_regime"].fillna(False))
        short_exit = ((close > ema) | ~out["short_regime"].fillna(False))
        raw = sg.apply_state(long_entry.to_numpy(bool), short_entry.to_numpy(bool),
                             long_exit.to_numpy(bool), short_exit.to_numpy(bool),
                             long_regime, short_regime)
        out["raw_target"] = raw
        ex = cfg["exits"]
        av = sg.atr(out["high"], out["low"], close, ex["atr_period"]).to_numpy(float)
        out["target"] = sg.apply_exits(raw, close.to_numpy(float), av, stop_atr=ex["stop_atr"])
        return out

    if s["type"] == "mtf_ema_rsi_macd":
        from mtf_ema_rsi_macd import (MTFStrategyError, build_signals as build_mtf_signals,
                                      build_position_targets)
        higher_minutes = TF_MINUTES[cfg["data"]["higher_timeframe"]]
        entry_minutes = TF_MINUTES[cfg["data"]["timeframe"]]
        try:
            events = build_mtf_signals(htf, df, variant=s["variant"], overlay=s.get("overlay"),
                                       higher_minutes=higher_minutes, entry_minutes=entry_minutes)
        except MTFStrategyError as exc:
            raise DataError(str(exc)) from exc
        out = df.copy()
        # The MTF builder indexes decisions at candle-close timestamps. The engine indexes bars
        # by candle-open timestamps; preserve row order so target[i] remains a close decision
        # on bar i and build_positions fills it at bar i+1 open.
        out["higher_bias"] = events["higher_bias"].to_numpy(dtype="int8")
        out["higher_ema_bull"] = events["higher_ema_bull"].to_numpy(dtype=bool)
        out["higher_ema_bear"] = events["higher_ema_bear"].to_numpy(dtype=bool)
        out["long_entry"] = events["long_entry"].to_numpy(dtype=bool)
        out["short_entry"] = events["short_entry"].to_numpy(dtype=bool)
        out["long_exit"] = events["long_exit"].to_numpy(dtype=bool)
        out["short_exit"] = events["short_exit"].to_numpy(dtype=bool)
        out["mtf_ready"] = events["ready"].to_numpy(dtype=bool)
        raw = build_position_targets(events)
        out["raw_target"] = raw
        ex = cfg["exits"]
        if (ex["stop_atr"] is None and ex["trail_atr"] is None and ex["max_hold_bars"] is None
                and ex["giveback_atr"] is None):
            out["target"] = raw
        else:
            a = (sg.atr(out["high"], out["low"], out["close"], ex["atr_period"]).to_numpy(float)
                 if (ex["stop_atr"] is not None or ex["trail_atr"] is not None or ex["giveback_atr"] is not None)
                 else np.full(len(out), np.nan))
            out["target"] = sg.apply_exits(raw, out["close"].to_numpy(float), a, ex["stop_atr"], ex["trail_atr"],
                                           ex["max_hold_bars"], ex["giveback_atr"], ex["giveback_frac"])
        return out
    hs = s["higher_timeframe"]
    out = df.copy()
    h = htf[["close"]].copy()
    h["htf_fast"] = h["close"].ewm(span=hs["fast_ema"], adjust=False, min_periods=hs["fast_ema"]).mean()
    h["htf_slow"] = h["close"].ewm(span=hs["slow_ema"], adjust=False, min_periods=hs["slow_ema"]).mean()
    h["long_bias"] = h["htf_fast"] > h["htf_slow"]
    h["short_bias"] = h["htf_fast"] < h["htf_slow"]
    h["htf_gap"] = h["htf_fast"] / h["htf_slow"] - 1.0
    # A higher-timeframe candle labelled T closes at T+tf; shifting by one label means only completed
    # candles are visible to a lower-timeframe bar.
    h = h[["long_bias", "short_bias", "htf_gap"]].astype(float).shift(1)
    out = pd.merge_asof(out.sort_index(), h.sort_index(), left_index=True, right_index=True, direction="backward")
    out["long_bias"] = out["long_bias"].fillna(0.0).astype(bool)
    out["short_bias"] = out["short_bias"].fillna(0.0).astype(bool)
    long_ok, short_ok = sg.gates(out, hs)
    raw = sg.FAMILIES[s["type"]].raw_target(out, s, long_ok, short_ok)
    out["raw_target"] = raw
    ex = cfg["exits"]
    if (ex["stop_atr"] is None and ex["trail_atr"] is None and ex["max_hold_bars"] is None
            and ex["giveback_atr"] is None):
        out["target"] = raw
    else:
        a = (sg.atr(out["high"], out["low"], out["close"], ex["atr_period"]).to_numpy(float)
             if (ex["stop_atr"] is not None or ex["trail_atr"] is not None or ex["giveback_atr"] is not None)
             else np.full(len(out), np.nan))
        out["target"] = sg.apply_exits(raw, out["close"].to_numpy(float), a, ex["stop_atr"], ex["trail_atr"],
                                       ex["max_hold_bars"], ex["giveback_atr"], ex["giveback_frac"])
    return out


def build_positions(sig, cfg, funding=None):
    """Build the shared execution plan; when available, flat-before-funding uses actual cached settlement times."""
    out = sig.copy()
    t = out["target"].astype(int)
    mode = cfg["execution"]["position_mode"]
    if mode == "long_only":
        t = t.clip(lower=0)
    elif mode == "short_only":
        t = t.clip(upper=0)
    pos = t.shift(1).fillna(0).astype(int)
    flat = np.zeros(len(out), dtype=bool)
    fb = cfg["execution"]["flat_before_funding"]
    if fb["enabled"]:
        bar = pd.Timedelta(minutes=TF_MINUTES[cfg["data"]["timeframe"]])
        end = out.index.tz_convert("UTC") + bar
        if funding is not None and len(funding):
            settlement_times = pd.DatetimeIndex(funding.index)
            if cfg["costs"]["funding"]["mode"] == "cached_with_fallback":
                fallback_times = end[(end.hour.isin(fb["funding_hours_utc"])) & (end.minute == 0)]
                settlement_times = settlement_times.union(fallback_times)
            for m in range(fb["bars_before"]):
                ts = end + m * bar
                flat |= np.asarray(ts.isin(settlement_times))
        else:
            for m in range(fb["bars_before"]):
                ts = end + m * bar
                flat |= np.asarray(ts.hour.isin(fb["funding_hours_utc"]) & (ts.minute == 0))
    pos = pos.where(~flat, 0)
    out["exec_pos"] = pos.astype(int)
    out["flat_window"] = flat
    return out


def prepare(cfg, data_dir=DATA_DIR):
    """Single entry point: load funding first, then build the execution plan around actual settlement times."""
    df, htf = load_data(cfg, data_dir)
    funding = load_funding(cfg, data_dir)
    return build_positions(build_signals(df, htf, cfg), cfg, funding=funding), funding


# --------------------------------------------------------------- simulator
TRADE_COLS = ["entry_time", "exit_time", "side", "entry_price", "exit_price", "notional", "contracts", "tier",
              "maintenance_margin_rate", "fees", "funding", "pnl", "return", "bars_held", "exit_reason"]


MAX_FUNDING_INTERVAL = pd.Timedelta(hours=8)


def _validate_funding_coverage(bidx, funding):
    """Fail closed unless cached settlements bracket the run and have no >8h gaps."""
    if funding is None or not len(funding):
        raise DataError("funding mode cached_required needs a non-empty funding series")
    if funding.name != "realized_rate":
        raise DataError("funding mode cached_required requires a realized_rate series from the funding cache")
    index = pd.DatetimeIndex(funding.index)
    if index.tz is None or not index.is_monotonic_increasing or index.has_duplicates:
        raise DataError("strict funding history must have unique, ordered UTC settlement timestamps")
    values = funding.to_numpy(float)
    if not np.isfinite(values).all():
        raise DataError("strict funding history contains non-finite rates")

    start, end = bidx[0], bidx[-1]
    after = index[index >= start]
    before = index[index <= end]
    if not len(after) or after[0] > start + MAX_FUNDING_INTERVAL:
        raise DataError("strict funding history does not cover the start of the requested backtest window")
    if not len(before) or before[-1] < end - MAX_FUNDING_INTERVAL:
        raise DataError("strict funding history does not cover the end of the requested backtest window")

    left = max(0, index.searchsorted(start, side="left") - 1)
    right = min(len(index), index.searchsorted(end, side="right") + 1)
    relevant = index[left:right]
    if len(relevant) > 1 and (relevant[1:] - relevant[:-1] > MAX_FUNDING_INTERVAL).any():
        raise DataError("strict funding history contains a gap longer than eight hours")

    in_window = index[(index >= start) & (index <= end)]
    if len(in_window) and not in_window.isin(bidx).all():
        raise DataError("funding settlement timestamps must align exactly with execution bar boundaries")
    return True


def _funding_by_boundary(bidx, cfg, funding):
    """Apply actual cached settlement timestamps; 00/08/16 remains the fallback reference schedule."""
    mode = cfg["costs"]["funding"]["mode"]
    n = len(bidx)
    rates = np.zeros(n)
    if mode == "none":
        return rates, None

    have = funding if funding is not None and len(funding) else pd.Series(dtype=float, index=bidx[:0])
    if mode == "cached_required":
        _validate_funding_coverage(bidx, have)
        in_window = have.loc[(have.index >= bidx[0]) & (have.index <= bidx[-1])]
        if len(in_window):
            rates[bidx.get_indexer(in_window.index)] = in_window.to_numpy(float)
        return rates, 1.0

    # Apply every actual settlement timestamp, including instruments on 1/2/4/6-hour schedules.
    in_window = have.loc[(have.index >= bidx[0]) & (have.index <= bidx[-1])]
    if len(in_window):
        if not in_window.index.isin(bidx).all():
            raise DataError("funding settlement timestamps must align exactly with execution bar boundaries")
        rates[bidx.get_indexer(in_window.index)] = in_window.to_numpy(float)

    # Keep the historical coverage metric comparable: it measures the standard 8-hour reference schedule.
    standard = np.asarray(bidx.hour.isin(FUNDING_SETTLEMENT_HOURS_UTC) & (bidx.minute == 0))
    if not standard.any():
        return rates, None
    vals = have.reindex(bidx[standard])
    covered = vals.notna().to_numpy()
    if mode == "cached_with_fallback":
        fallback = cfg["costs"]["funding"]["fallback_rate_per_8h"]
        rates[standard] = np.where(covered, vals.fillna(0.0).to_numpy(), fallback)
    return rates, float(covered.mean())


def _r(x, nd=8):
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def _block(eq, P, a, b, ppy):
    seg = eq[a:b + 1]
    peak = np.maximum.accumulate(seg)
    prev = seg[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(prev > 0, seg[1:] / prev - 1, 0.0)
    sd = r.std(ddof=1) if len(r) > 2 else 0.0
    sharpe = float(r.mean() / sd * np.sqrt(ppy)) if np.isfinite(sd) and sd > 1e-12 else None
    dd_dev = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2))) if len(r) else 0.0     # downside deviation, all bars
    sortino = float(r.mean() / dd_dev * np.sqrt(ppy)) if dd_dev > 1e-12 else None
    with np.errstate(divide="ignore", invalid="ignore"):
        dd = np.where(peak > 0, seg / peak - 1, 0.0)
        net = seg[-1] / seg[0] - 1 if seg[0] > 0 else None     # undefined once equity is already zero
    return {"bars": int(b - a),
            "net_return": _r(net) if net is not None else None,
            "max_drawdown": _r(dd.min()),
            "sharpe": _r(sharpe), "sortino": _r(sortino),
            "buy_and_hold_return": _r(P[b] / P[a] - 1)}


def summarize(cfg, bidx, P, eq, pos, tdf, coverage=None):
    """Metrics from a marked-to-market equity path. Shared by every engine so definitions cannot diverge.

    bidx/P/eq have n+1 entries (one per bar open plus the final close); pos has n+1 (last is 0)."""
    n = len(bidx) - 1
    minutes = TF_MINUTES[cfg["data"]["timeframe"]]
    E0 = float(cfg["risk"]["initial_equity"])
    pnl = tdf["pnl"].astype(float)
    wins, losses = pnl[pnl > 0], pnl[pnl < 0]
    ppy = 525600.0 / minutes
    whole = _block(eq, P, 0, n, ppy)
    oos = cfg["validation"]["out_of_sample_fraction"]
    split = int(round(n * (1 - oos)))
    has_split = oos > 0 and 1 <= split < n
    return {
        "strategy_id": cfg["strategy_id"],
        "start": bidx[0].isoformat(), "end": bidx[-1].isoformat(), "bars": n,
        "initial_equity": E0,
        "final_equity": _r(eq[-1], 6),
        "net_return": whole["net_return"], "max_drawdown": whole["max_drawdown"], "sharpe": whole["sharpe"],
        "sortino": whole["sortino"],
        "buy_and_hold_return": whole["buy_and_hold_return"],
        "trades": int(len(tdf)),
        "win_rate": _r((pnl > 0).mean()) if len(tdf) else None,
        "profit_factor": _r(wins.sum() / abs(losses.sum())) if len(losses) and len(wins) else None,
        "avg_trade_return": _r(tdf["return"].astype(float).mean()) if len(tdf) else None,
        "avg_bars_held": _r(tdf["bars_held"].astype(float).mean(), 2) if len(tdf) else None,
        "exposure": _r((pos[:n] != 0).mean()),
        "turnover_x": _r(((tdf["notional"].astype(float) * (1 + tdf["exit_price"].astype(float)
                                                             / tdf["entry_price"].astype(float))).sum() / E0)
                         if len(tdf) else 0.0, 4),
        "total_fees": _r(tdf["fees"].sum(), 6) if len(tdf) else 0.0,
        "total_funding": _r(tdf["funding"].sum(), 6) if len(tdf) else 0.0,
        "funding_mode": cfg["costs"]["funding"]["mode"],
        "funding_coverage": _r(coverage),
        "margin_model": cfg["risk"]["margin_model"],
        "maintenance_margin_rate": (None if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy"
                                    else cfg["risk"]["maintenance_margin_rate"]),
        "liquidation_fee_rate": cfg["costs"]["liquidation_fee_rate"],
        "in_sample": _block(eq, P, 0, split, ppy) if has_split else None,
        "out_of_sample": _block(eq, P, split, n, ppy) if has_split else None,
        "engine_assumptions": (
            "next-bar-open fills; fee+slippage per side on fill notional; marked-to-market equity; "
            "fixed notional per trade; open position closed at last close; "
            + ("current isolated OKX tier snapshot; contract size rounded to lotSz; tier MMR; isolated margin balance; mark-price OHLC trigger with traded-candle OHLC fill proxy; current tier table is not historical and fills are not order-book replay"
               if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy"
               else "fixed MMR trigger from mark-price candle low/high with traded-candle OHLC fill proxy; not tiered or account-aware OKX liquidation"
               if cfg["risk"]["margin_model"] == "fixed_mmr_mark_candle_proxy"
               else "fixed MMR liquidation proxy triggered by traded candle low/high, not exchange mark price or tiered margin"
               if cfg["risk"]["margin_model"] == "fixed_mmr_candle_proxy"
               else "no maintenance-margin model; zero-equity wipeout floor only")
        ),
    }


def _tier_for_contracts(contracts, tiers):
    """Choose the highest matching tier at shared boundaries (conservative MMR)."""
    matches = []
    for tier in tiers:
        if Decimal(str(tier["minSz"])) <= contracts <= Decimal(str(tier["maxSz"])):
            matches.append(tier)
    if not matches:
        raise DataError(f"contract count {contracts} is outside the supplied OKX position tiers")
    return matches[-1]


def simulate(plan, cfg, funding=None, mark=None, margin_spec=None):
    n = len(plan)
    idx = plan.index
    minutes = TF_MINUTES[cfg["data"]["timeframe"]]
    bar = pd.Timedelta(minutes=minutes)
    op = plan["open"].to_numpy(float)
    hi = plan["high"].to_numpy(float)
    lo = plan["low"].to_numpy(float)
    cl = plan["close"].to_numpy(float)
    P = np.append(op, cl[-1])                              # boundary prices; last boundary = final close
    bidx = idx.append(pd.DatetimeIndex([idx[-1] + bar]))
    pos = np.append(plan["exec_pos"].to_numpy(int), 0)     # final boundary: no position
    flat = np.append(plan["flat_window"].to_numpy(bool), False)
    fee = cfg["costs"]["fee_per_side"]
    slip = cfg["costs"]["slippage_per_side"]
    liq_fee_rate = cfg["costs"]["liquidation_fee_rate"]
    margin_model = cfg["risk"]["margin_model"]
    mmr = cfg["risk"]["maintenance_margin_rate"]
    mark_models = {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"}
    if margin_model in mark_models:
        if mark is None:
            raise DataError(f"{margin_model} requires a matching historical mark-price cache")
        if not mark.index.equals(idx):
            raise DataError("mark-price timestamps must exactly match the traded execution plan")
        if not {"open", "high", "low", "close"}.issubset(mark.columns):
            raise DataError("mark-price data must contain open, high, low and close columns")
        mark_ohlc = mark[["open", "high", "low", "close"]].to_numpy(float)
        if not np.isfinite(mark_ohlc).all() or (mark_ohlc <= 0).any():
            raise DataError("mark-price OHLC values must be finite and positive")
        if (mark["high"] < mark[["open", "low", "close"]].max(axis=1)).any():
            raise DataError("mark-price data contains inconsistent high prices")
        if (mark["low"] > mark[["open", "high", "close"]].min(axis=1)).any():
            raise DataError("mark-price data contains inconsistent low prices")
        mark_hi = mark["high"].to_numpy(float)
        mark_lo = mark["low"].to_numpy(float)
        mark_boundary = np.append(mark["open"].to_numpy(float), mark["close"].iloc[-1])
    else:
        mark_hi = mark_lo = mark_boundary = None
    if margin_model == "okx_isolated_tiered_mark_proxy":
        if margin_spec is None:
            margin_spec = load_margin_spec(cfg)
        if margin_spec.get("instId") != cfg["data"]["instrument"] or margin_spec.get("tdMode") != "isolated":
            raise DataError("isolated tiered margin spec does not match instrument or isolated margin mode")
        spec_instrument = margin_spec["instrument"]
        ct_val = Decimal(str(spec_instrument["ctVal"]))
        ct_mult = Decimal(str(spec_instrument["ctMult"]))
        lot_size = Decimal(str(spec_instrument["lotSz"]))
        min_size = Decimal(str(spec_instrument["minSz"]))
        tiers = margin_spec["tiers"]
    else:
        ct_val = ct_mult = lot_size = min_size = None
        tiers = None
    E0 = float(cfg["risk"]["initial_equity"])
    expo = cfg["risk"]["equity_fraction"] * cfg["execution"]["leverage"]
    f_rate, coverage = _funding_by_boundary(bidx, cfg, funding)

    cash, cur, N0, epx = E0, 0, 0.0, 0.0
    isolated_margin = 0.0
    contract_count = Decimal("0")
    position_tier = None
    position_mmr = mmr
    eq = np.empty(n + 1)
    held = np.zeros(n + 1, dtype=int)
    trades: list[dict] = []
    tr = None
    dead = False

    def close_trade(j, xpx, reason):
        nonlocal tr
        tr.update(exit_time=bidx[j].isoformat(), exit_price=xpx, exit_reason=reason, bars_held=j - tr.pop("_j0"))
        tr["pnl"] = cash - tr["_eq0"]
        tr["return"] = tr["pnl"] / tr.pop("_eq0")
        trades.append(tr)
        tr = None

    for j in range(n + 1):
        px = P[j]
        if cur != 0 and f_rate[j] != 0.0:
            funding_px = mark_boundary[j] if margin_model == "okx_isolated_tiered_mark_proxy" else px
            pay = cur * N0 * (funding_px / epx) * f_rate[j]
            cash -= pay
            tr["funding"] -= pay
            if margin_model == "okx_isolated_tiered_mark_proxy":
                isolated_margin -= pay
        new = int(pos[j])
        if new != cur:
            if cur != 0:
                xpx = px * (1 - slip * cur)
                nx = N0 * xpx / epx
                cash += cur * N0 * (xpx / epx - 1) - fee * nx
                tr["fees"] += fee * nx
                close_trade(j, xpx, "end_of_data" if j == n else ("flat_window" if (new == 0 and flat[j]) else "signal"))
                cur = 0
                isolated_margin = 0.0
                contract_count = Decimal("0")
                position_tier = None
                position_mmr = mmr
            if new != 0:
                eq0 = cash
                epx = px * (1 + slip * new)
                target_notional = expo * cash
                if margin_model == "okx_isolated_tiered_mark_proxy":
                    raw_contracts = Decimal(str(target_notional)) / (ct_val * ct_mult * Decimal(str(epx)))
                    contract_count = (raw_contracts / lot_size).to_integral_value(rounding=ROUND_FLOOR) * lot_size
                    if contract_count < min_size:
                        raise DataError(f"target size for {cfg['data']['instrument']} is below OKX minSz")
                    position_tier = _tier_for_contracts(contract_count, tiers)
                    leverage = Decimal(str(cfg["execution"]["leverage"]))
                    max_leverage = Decimal(str(position_tier["maxLever"]))
                    tier_imr = Decimal(str(position_tier["imr"]))
                    if leverage > max_leverage:
                        raise DataError(
                            f"configured leverage {leverage} exceeds OKX tier {position_tier['tier']} maxLever {max_leverage}"
                        )
                    if Decimal("1") / leverage < tier_imr:
                        raise DataError(
                            f"configured leverage {leverage} does not meet OKX tier {position_tier['tier']} IMR {tier_imr}"
                        )
                    position_mmr = float(Decimal(str(position_tier["mmr"])))
                    N0 = float(contract_count * ct_val * ct_mult * Decimal(str(epx)))
                    isolated_margin = N0 / float(leverage)
                else:
                    N0 = target_notional
                    contract_count = Decimal("0")
                    position_tier = None
                    position_mmr = mmr
                    isolated_margin = 0.0
                entry_fee = fee * N0
                cash -= entry_fee
                if margin_model == "okx_isolated_tiered_mark_proxy":
                    isolated_margin -= entry_fee
                cur = new
                tr = {"entry_time": bidx[j].isoformat(), "side": "long" if new > 0 else "short",
                      "entry_price": epx, "notional": N0,
                      "contracts": str(contract_count) if position_tier is not None else None,
                      "tier": int(position_tier["tier"]) if position_tier is not None else None,
                      "maintenance_margin_rate": position_mmr if margin_model != "none" else None,
                      "fees": entry_fee, "funding": 0.0, "_eq0": eq0, "_j0": j}
        valuation_px = mark_boundary[j] if margin_model == "okx_isolated_tiered_mark_proxy" else px
        unreal = cur * N0 * (valuation_px / epx - 1) if cur else 0.0
        if cur and margin_model in {"fixed_mmr_candle_proxy", "fixed_mmr_mark_candle_proxy",
                                    "okx_isolated_tiered_mark_proxy"} and j < n:
            if margin_model in mark_models:
                trigger_px = mark_lo[j] if cur > 0 else mark_hi[j]
                # The trigger uses mark-price OHLC; the exit fill remains a traded-price OHLC proxy.
                fill_px = lo[j] if cur > 0 else hi[j]
            else:
                trigger_px = lo[j] if cur > 0 else hi[j]
                fill_px = trigger_px
            if (not np.isfinite(trigger_px) or trigger_px <= 0
                    or not np.isfinite(fill_px) or fill_px <= 0):
                raise DataError(f"invalid adverse liquidation price at {bidx[j].isoformat()}")
            unreal_at_trigger = cur * N0 * (trigger_px / epx - 1)
            if margin_model == "okx_isolated_tiered_mark_proxy":
                trigger_equity = isolated_margin + unreal_at_trigger
                maintenance = N0 * (trigger_px / epx) * (position_mmr + fee + liq_fee_rate)
            else:
                trigger_equity = cash + unreal_at_trigger
                maintenance = N0 * (trigger_px / epx) * mmr
            if trigger_equity <= maintenance:
                side_at_open = cur
                open_equity = cash + unreal
                xpx = fill_px * (1 - slip * cur)
                nx = N0 * xpx / epx
                exit_fee = fee * nx
                liquidation_fee = liq_fee_rate * nx
                cash = max(0.0, cash + cur * N0 * (xpx / epx - 1) - exit_fee - liquidation_fee)
                tr["fees"] += exit_fee + liquidation_fee
                close_trade(j + 1, xpx, "liquidated")
                eq[j] = max(0.0, open_equity)
                held[j] = side_at_open
                eq[j + 1:] = cash
                held[j + 1:] = 0
                cur = 0
                isolated_margin = 0.0
                contract_count = Decimal("0")
                position_tier = None
                break
        if cur and margin_model == "none" and cash + unreal <= 0:  # legacy unlevered wipeout floor
            cash = 0.0
            close_trade(j, px, "liquidated")
            cur, unreal, dead = 0, 0.0, True
        eq[j] = cash + unreal
        held[j] = cur
        if dead:
            eq[j + 1:] = 0.0
            held[j + 1:] = 0
            break

    tdf = pd.DataFrame(trades, columns=TRADE_COLS)
    metrics = summarize(cfg, bidx, P, eq, held, tdf, coverage)
    if margin_model == "okx_isolated_tiered_mark_proxy":
        metrics["margin_spec_retrieved_at_utc"] = margin_spec["retrieved_at_utc"]
        metrics["margin_spec_historical"] = False
    equity = pd.DataFrame({"timestamp": [t.isoformat() for t in bidx], "equity": eq, "position": held})
    return metrics, tdf, equity


def save_outputs(out_dir, metrics, trades, equity):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, allow_nan=False), encoding="utf-8")
    trades.to_csv(out_dir / "trades.csv", index=False)
    equity.to_csv(out_dir / "equity_curve.csv", index=False)
