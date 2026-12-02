"""Regression: 12/2 TWSE must not remain 12/1 when TPEx already has 12/2."""
import datetime as dt
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import repair_recent_prices as mod


def rows_for(day, market, count=120):
    return pd.DataFrame([
        (day, market, str(1000+i), f"Test {i}", 20., 21., 19., 20., 1000.)
        for i in range(count)
    ], columns=["date","market","code","name","open","high","low","close","volume"])


class RecentQuoteRepairTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=Path(self.temp.name)/"stocks.sqlite3"
        with sqlite3.connect(self.db) as con:
            con.execute("""CREATE TABLE daily (
                date TEXT, market TEXT, code TEXT, name TEXT,
                open REAL, high REAL, low REAL, close REAL, volume REAL,
                PRIMARY KEY(date,market,code)
            )""")
            for date,market in (
                ("2026-12-01","上市"), ("2026-12-01","上櫃"),
                ("2026-12-02","上櫃")
            ):
                con.executemany(
                    "INSERT INTO daily VALUES (?,?,?,?,?,?,?,?,?)",
                    rows_for(date,market).itertuples(index=False,name=None)
                )

    def test_fixes_twse_dec_2_without_fabricating_tpex(self):
        def save(df):
            with sqlite3.connect(self.db) as con:
                con.executemany(
                    "INSERT OR REPLACE INTO daily VALUES (?,?,?,?,?,?,?,?,?)",
                    df.itertuples(index=False,name=None)
                )
        def fetch(day,market):
            if day == dt.date(2026,12,2) and market=="上市":
                return rows_for("2026-12-02","上市")
            return pd.DataFrame()
        with patch.object(mod,"DB",self.db), patch.object(mod,"save",side_effect=save), patch.object(mod,"fetch_day",side_effect=fetch) as mock:
            latest,repaired=mod.repair_recent(days=2,today=dt.date(2026,12,2))
        self.assertEqual(latest,{"上市":"2026-12-02","上櫃":"2026-12-02"})
        self.assertEqual(repaired,[("上市","2026-12-02",120)])
        mock.assert_called_once_with(dt.date(2026,12,2),"上市")

    def test_unavailable_official_day_is_not_marked_success(self):
        with patch.object(mod,"DB",self.db),patch.object(mod,"fetch_day",return_value=pd.DataFrame()):
            with self.assertRaisesRegex(RuntimeError,"Market data date mismatch"):
                mod.repair_recent(days=2,today=dt.date(2026,12,2))


if __name__=="__main__":
    unittest.main()
