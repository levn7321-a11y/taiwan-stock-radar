"""Backfill missing recent complete OHLC dates using official dated TWSE/TPEx endpoints.

Run after restoring twstock_full.sqlite3.gz, *before* compressing/publishing it.
Never invent prices, and never mark a market/day fresh only because its GitHub
workflow ran successfully.
"""
import argparse
import datetime as dt
import sqlite3
from zoneinfo import ZoneInfo

import pandas as pd
from history import fetch_day
from storage import DB, save

MARKETS = ("上市", "上櫃")


def recent_dates(today=None, days=5):
    today = today or dt.datetime.now(ZoneInfo("Asia/Taipei")).date()
    return [stamp.date() for stamp in pd.bdate_range(end=today, periods=days)]


def repair_recent(days=5, today=None):
    days = max(1, min(int(days), 10))
    calendar = recent_dates(today=today, days=days)
    repaired = []
    failures = []
    with sqlite3.connect(DB) as conn:
        rows = conn.execute(
            "SELECT market, date, COUNT(*) FROM daily "
            "WHERE date >= ? GROUP BY market, date", (calendar[0].isoformat(),)
        ).fetchall()
    counts = {(market, date): count for market, date, count in rows}
    for date in calendar:
        for market in MARKETS:
            # Existence of a full-market snapshot matters; a handful of
            # incomplete records must not be considered a complete daily feed.
            if counts.get((market, date.isoformat()), 0) >= 100:
                continue
            try:
                df = fetch_day(date, market)
                if df.empty:
                    print(f"NO_OFFICIAL_DATA {date} {market}", flush=True)
                    continue  # Trading holiday / data not published yet.
                if len(df) < 100:
                    raise ValueError(f"Too few valid prices: {len(df)}")
                save(df)
                repaired.append((market, date.isoformat(), len(df)))
                print(f"REPAIRED {date} {market} {len(df)}", flush=True)
            except Exception as exc:
                failures.append((market, date.isoformat(), str(exc)))
                print(f"REPAIR_FAILED {date} {market} {exc}", flush=True)
    with sqlite3.connect(DB) as conn:
        dates = conn.execute(
            "SELECT market, MAX(date) FROM daily "
            "WHERE market IN ('上市','上櫃') GROUP BY market"
        ).fetchall()
    latest = dict(dates)
    print(f"LATEST_MARKET_DATES {latest}", flush=True)
    # If one market is behind the other on a weekday, never silently publish
    # it as a fully current dataset; the scheduled job must report failure.
    if latest.get("上市") != latest.get("上櫃"):
        raise RuntimeError(
            f"Market data date mismatch: 上市={latest.get('上市')}, "
            f"上櫃={latest.get('上櫃')}; failed requests={failures}"
        )
    if failures:
        print(f"REPAIR_WARNINGS {failures}", flush=True)
    return latest, repaired


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=5)
    args = parser.parse_args()
    repair_recent(days=args.days)
