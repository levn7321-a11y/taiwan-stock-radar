"""Scheduled daily refresh, plus optional backfill. Run in repository root."""
import argparse
import datetime as dt
from zoneinfo import ZoneInfo
from history import backfill
from storage import init_db, save, fetch_latest, DB
from history import fetch_day
import sqlite3

p=argparse.ArgumentParser()
p.add_argument('--backfill-days',type=int,default=0)
p.add_argument('--market',choices=['both','上市','上櫃'],default='both')
a=p.parse_args()
init_db()
today=dt.datetime.now(ZoneInfo('Asia/Taipei')).date()
if a.backfill_days:
    result=backfill(save,today-dt.timedelta(days=a.backfill_days),today,market=a.market)
    print(result)
    if result['errors']:raise SystemExit(f'{len(result["errors"])} requests failed; rerun for recovery')
else:
    results=fetch_latest()
    print(results)
    if results['errors']:
        raise SystemExit('Daily snapshot incomplete')
    dates={market: item['date'] for market,item in results['markets'].items()}
    if set(dates) != {'上市','上櫃'}:
        raise SystemExit(f'Missing market snapshot: {dates}')
    target=max(dates.values())
    for market, latest in dates.items():
        if latest >= target:
            continue
        # The "latest" TWSE snapshot API can still serve yesterday's close
        # even after TPEx already publishes today's close. Backfill the
        # specific date from the official daily historical endpoint.
        prices=fetch_day(dt.date.fromisoformat(target), market)
        if len(prices) < 100:
            raise SystemExit(
                f'{market} official {target} prices unavailable or incomplete; '
                f'no stale-success: only {len(prices)} records'
            )
        save(prices)
        print(f'REPAIRED_LAGGING_MARKET {market} {target} rows={len(prices)}')
    with sqlite3.connect(DB) as conn:
        verified=dict(conn.execute(
            "SELECT market, MAX(date) FROM daily "
            "WHERE market IN ('上市', '上櫃') GROUP BY market"
        ).fetchall())
    if verified.get('上市') != verified.get('上櫃'):
        raise SystemExit(f'Market date mismatch after update: {verified}')
    print(f'VERIFIED_LATEST_MARKET_DATES {verified}')
