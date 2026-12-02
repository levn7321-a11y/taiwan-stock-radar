"""Refresh institutional net flows for the latest official trading dates.

Reuses the validated TWSE/TPEx parsers from repair_v265. Never fabricates
missing data; incomplete or stale latest-day records fail the workflow.
"""
import argparse
import datetime as dt
import sqlite3
import time
from zoneinfo import ZoneInfo

from storage import DB
from repair_v265 import prepare_database, existing_counts, fetch_twse, fetch_tpex, save_rows


def refresh(lookback=12):
    today = dt.datetime.now(ZoneInfo("Asia/Taipei")).date()
    summary = {}
    with sqlite3.connect(DB) as con:
        prepare_database(con)
        for market, fetcher in (("上市", fetch_twse), ("上櫃", fetch_tpex)):
            dates = [x[0] for x in con.execute(
                "SELECT DISTINCT date FROM daily WHERE market=? AND date<=? "
                "ORDER BY date DESC LIMIT ?", (market, today.isoformat(), lookback))]
            if not dates:
                raise RuntimeError(f"{market}: no price dates to verify")
            summary[market] = {"price_latest": dates[0], "refreshed": 0}
            for day in dates:
                d = dt.date.fromisoformat(day)
                total, complete = existing_counts(con, d, market)
                minimum = 500 if market == "上市" else 300
                if complete >= minimum and complete == total:
                    continue
                try:
                    rows = fetcher(d)
                    if len(rows) < minimum:
                        print(f"WARNING {market} {day}: only {len(rows)} verified rows; keeping prior data")
                        continue
                    # The parser writes the requested date, not an inferred date.
                    if any(row["date"] != day or row["market"] != market for row in rows):
                        raise ValueError("source date or market mismatch")
                    count = save_rows(con, rows)
                    print(f"REFRESHED {market} {day}: received={len(rows)} newly_saved={count}")
                    summary[market]["refreshed"] += count
                except Exception as exc:
                    print(f"ERROR {market} {day}: {type(exc).__name__}: {exc}")
                time.sleep(0.6)
            latest_inst = con.execute(
                "SELECT MAX(date) FROM institutional WHERE market=? "
                "AND foreign_net IS NOT NULL AND trust_net IS NOT NULL "
                "AND dealer_net IS NOT NULL", (market,)).fetchone()[0]
            latest_count = con.execute(
                "SELECT COUNT(*) FROM institutional WHERE market=? AND date=? "
                "AND foreign_net IS NOT NULL AND trust_net IS NOT NULL AND dealer_net IS NOT NULL",
                (market, dates[0])).fetchone()[0]
            summary[market].update(institutional_latest=latest_inst, latest_rows=latest_count)
            print("VERIFY", market, summary[market])
            if latest_inst != dates[0] or latest_count < minimum:
                raise RuntimeError(
                    f"{market} latest institution data stale/incomplete: "
                    f"price={dates[0]}, institution={latest_inst}, count={latest_count}. "
                    "Check upstream schema, publication timing or action logs.")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lookback", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.lookback <= 40:
        parser.error("lookback must be 1..40")
    print(refresh(args.lookback))
