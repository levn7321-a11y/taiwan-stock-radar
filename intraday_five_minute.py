"""台股上市／上櫃 5 分 K。只採用 Yahoo Finance 回傳的真實分鐘 OHLCV。

本資料來源非證交所官方盤中行情，可能延遲、受限流或短暫無法使用。
不從每日收盤價推測分鐘 K，也不以補零價格冒充交易。
"""
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

from price_periods import add_indicators

FIVE_MINUTE_PERIODS = {"當日": "1d", "近5日": "5d", "近1個月": "1mo"}
INTRADAY_PERIOD_OPTIONS = list(FIVE_MINUTE_PERIODS)
TAIPEI = ZoneInfo("Asia/Taipei")


def yahoo_symbol(market, code):
    if market not in ("上市", "上櫃"):
        raise ValueError("5 分 K 目前支援上市／上櫃普通股票及 Yahoo 收錄的其他證券")
    symbol = str(code).strip().upper()
    if not symbol or not all(c.isalnum() or c in "-_" for c in symbol):
        raise ValueError("股票代號格式不正確")
    return symbol + (".TW" if market == "上市" else ".TWO")


def parse_yahoo_5m(payload):
    chart = payload.get("chart") or {}
    error = chart.get("error")
    if error:
        raise ValueError("Yahoo Finance 暫時無法提供該股票的 5 分 K")
    results = chart.get("result") or []
    if not results:
        return pd.DataFrame()
    result = results[0]
    stamps = result.get("timestamp") or []
    quotes = (result.get("indicators") or {}).get("quote") or []
    if not stamps or not quotes:
        return pd.DataFrame()
    quote = quotes[0]
    length = len(stamps)
    fields = {}
    for name in ("open", "high", "low", "close", "volume"):
        arr = quote.get(name) or []
        if len(arr) != length:
            raise ValueError(f"5 分 K 欄位 {name} 缺漏，不顯示不完整數據")
        fields[name] = arr
    timestamps = pd.to_datetime(stamps, unit="s", utc=True, errors="coerce").tz_convert(TAIPEI)
    data = pd.DataFrame({"date": timestamps.tz_localize(None), **fields})
    for name in fields:
        data[name] = pd.to_numeric(data[name], errors="coerce")
    # 集中市場正常交易日內 09:00–13:30；避免混入盤後零股或非一般盤次。
    clock_minutes = data["date"].dt.hour*60 + data["date"].dt.minute
    mask = (
        data["date"].dt.dayofweek.lt(5)
        & clock_minutes.ge(540) & clock_minutes.lt(810)
        & data[["open", "high", "low", "close"]].notna().all(axis=1)
        & data[["open", "high", "low", "close"]].gt(0).all(axis=1)
        & data["volume"].notna() & data["volume"].ge(0)
    )
    data = data.loc[mask].drop_duplicates("date", keep="last").sort_values("date")
    if data.empty:
        return data.set_index("date")
    # 排除不合理高低價的資料列，不填補 OHLC。
    data = data.loc[
        data["high"].ge(data[["open","close","low"]].max(axis=1))
        & data["low"].le(data[["open","close","high"]].min(axis=1))
    ]
    return data.set_index("date")


@st.cache_data(ttl=120, show_spinner=False)
def fetch_five_minute_bars(market, code, period="近5日"):
    """最多快取 120 秒；不宣稱逐秒即時。"""
    if period not in FIVE_MINUTE_PERIODS:
        raise ValueError("不支援的 5 分 K 觀察期間")
    symbol = yahoo_symbol(market, code)
    errors = []
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            resp = requests.get(
                f"https://{host}/v8/finance/chart/{symbol}",
                params={
                    "interval": "5m", "range": FIVE_MINUTE_PERIODS[period],
                    "includePrePost": "false", "events": "false"
                },
                headers={"User-Agent": "Mozilla/5.0 TaiwanStockRadar/1.0",
                         "Accept": "application/json"},
                timeout=12,
            )
            resp.raise_for_status()
            data = parse_yahoo_5m(resp.json())
            if data.empty:
                errors.append(f"{host}: 沒有正常盤 5 分 K")
                continue
            return add_indicators(data), datetime.now(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{host}: {type(exc).__name__}")
    raise RuntimeError(
        "5 分 K 來源暫時沒有可用行情（可能是休市、個股未收錄、供應商限流或連線問題）。"
        "請稍後重新整理，或改選日線。來源檢查：" + "；".join(errors)
    )


def five_minute_caption():
    return (
        "5 分 K｜Yahoo Finance 非官方盤中資料，可能延遲；"
        "每次載入快取 120 秒。顯示的是最近可取得的交易日，休市不會新增 K 棒。"
        "MA、KD、BIAS 都以每根 5 分 K 計算；法人買賣超只有日資料，不提供分鐘值。"
    )
