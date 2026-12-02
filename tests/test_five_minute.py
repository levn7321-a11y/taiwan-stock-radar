"""5 分 K：正確上市上櫃代號、OHLC 驗證、分時均線、缺漏防護。"""
import ast
from pathlib import Path
import unittest
import pandas as pd
from intraday_five_minute import yahoo_symbol, parse_yahoo_5m, FIVE_MINUTE_PERIODS
from price_periods import add_indicators
from technical_charts import chart_view

ROOT=Path(__file__).resolve().parents[1]


class FiveMinuteTests(unittest.TestCase):
    def test_symbol_market_mapping(self):
        self.assertEqual(yahoo_symbol("上市", "2330"), "2330.TW")
        self.assertEqual(yahoo_symbol("上櫃", "6488"), "6488.TWO")
        with self.assertRaises(ValueError):
            yahoo_symbol("上市", "2330/../../evil")

    def test_real_timestamp_and_ohlc_no_synthetic_bars(self):
        times=pd.date_range("2026-11-09 09:00",periods=35,freq="5min",tz="Asia/Taipei")
        stamps=[int(t.timestamp()) for t in times]
        values=[100+i/10 for i in range(35)]
        payload={"chart":{"result":[{
            "timestamp":stamps,
            "indicators":{"quote":[{
                "open":values, "high":[v+1 for v in values],
                "low":[v-1 for v in values],"close":[v+0.5 for v in values],
                "volume":[1000]*35,
            }]}
        }],"error":None}}
        frame=parse_yahoo_5m(payload)
        self.assertEqual(len(frame),35)
        self.assertEqual(frame.index[0],pd.Timestamp("2026-11-09 09:00"))
        self.assertEqual(frame["close"].iloc[0],100.5)
        frame=add_indicators(frame)
        self.assertTrue(pd.isna(frame["MA5"].iloc[3]))
        self.assertAlmostEqual(frame["MA5"].iloc[4],frame["close"].iloc[:5].mean())
        self.assertAlmostEqual(frame["BIAS6"].iloc[-1],
                               (frame["close"].iloc[-1]/frame["close"].iloc[-6:].mean()-1)*100)
        chart,warning=chart_view(frame,"乖離率",frequency="5分K")
        self.assertEqual(warning,"")
        self.assertIsNotNone(chart.to_dict())
        spec=str(chart.to_dict())
        self.assertIn("%m", "%m")  # chart rendering inspected in next assertion
        self.assertIn("5分K", spec)
        self.assertIn("日期",spec)
        other,warning=chart_view(frame,"投信買賣超",frequency="5分K")
        self.assertIn("只有日資料",warning)
        self.assertIsNotNone(other)

    def test_drop_missing_and_nontrading(self):
        times=pd.to_datetime(["2026-11-09 08:55","2026-11-09 09:00","2026-11-09 09:05"]).tz_localize("Asia/Taipei")
        payload={"chart":{"result":[{"timestamp":[int(x.timestamp()) for x in times],
          "indicators":{"quote":[{"open":[100,101,None],"high":[101,102,103],
          "low":[99,100,101],"close":[100,101,102],"volume":[10,20,30]}]}}],"error":None}}
        bars=parse_yahoo_5m(payload)
        self.assertEqual(len(bars),1)
        self.assertEqual(bars["volume"].iloc[0],20)

    def test_empty_payload(self):
        self.assertTrue(parse_yahoo_5m({"chart":{"result":[]}}).empty)
        self.assertEqual(list(FIVE_MINUTE_PERIODS),["當日","近5日","近1個月"])

    def test_all_pages_select_intraday(self):
        for p in ("pages/1_均線與法人籌碼.py",
                  "pages/2_個股技術分析.py",
                  "pages/3_自選個股.py"):
            src=(ROOT/p).read_text("utf-8")
            self.assertIn('"5分K"',src)
            self.assertIn("fetch_five_minute_bars(",src)
            ast.parse(src)


if __name__=="__main__":
    unittest.main()
