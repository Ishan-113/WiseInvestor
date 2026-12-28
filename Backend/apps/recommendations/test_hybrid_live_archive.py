"""Synthetic archive, official CSV and read-only provider boundary tests."""
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from .hybrid_v55.live_archive import LiveArchive, IST


DAY=dt.date(2026,12,28)
END=dt.date(2026,12,21)
EXT=[dt.date(2026,12,d) for d in (22,23,24)]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stamp(d,k):
    return (dt.datetime.combine(d,dt.time(9,15),IST)+dt.timedelta(minutes=k)).isoformat()


def candle(day,k,p=100):
    return [stamp(day,k),p,p+1,p-1,p,10]


class LiveArchiveTests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.block=self.root/"minute"/"2025-12-01"
        self.block.mkdir(parents=True)
        (self.block/"complete.txt").write_text(str(END),encoding="ascii")
        self.db=self.root/"calendar.db"
        with sqlite3.connect(self.db) as db:
            db.execute("create table eq (d text,s text,prev real,primary key(d,s))")
            db.executemany("insert into eq values (?,?,?)",[(str(END),"TEST",99),("2026-12-18","TEST",98)])
        db.close()
        self.sealed=[candle(d,k,103 if k==4 else 100) for d in (dt.date(2026,12,18),END,dt.date(2026,2,1)) for k in range(375)]
        self.chunk=self.block/"TEST.gz"
        self.manifest=self.root/"progress.csv"
        self.write_seals()
        self.responses={f"{END:%d%m%Y}":self.csv(END,99,100)}
        for i,day in enumerate(EXT):
            self.responses[f"{day:%d%m%Y}"]=self.csv(day,100+i,101+i)
        self.get=Mock(side_effect=self.get_fake)
        self.read=Mock(return_value={"candles":[candle(day,k) for day in EXT for k in range(0,375,5)]})
        self.guard=Mock()
        self.calendar_patch=patch(
             "apps.recommendations.hybrid_v55.live_archive.trading_day",
             side_effect=lambda day,automatic=False:day.weekday()<5 and day!=dt.date(2026,12,25))
        self.calendar_patch.start()
        self.addCleanup(self.calendar_patch.stop)

    def csv(self,day,previous,close):
        return (f"SYMBOL, SERIES, DATE1, PREV_CLOSE, CLOSE_PRICE\n"
                f"TEST, EQ, {day:%d-%b-%Y}, {previous}, {close}\n"
                f"OTHER, EQ, {day:%d-%b-%Y}, invalid, invalid\n").encode()

    def get_fake(self,url,*,timeout,allow_redirects):
        suffix=url.rsplit("_",1)[1].split(".")[0]
        return SimpleNamespace(status_code=200,content=self.responses[suffix])

    def write_seals(self):
        self.chunk.write_bytes(gzip.compress(json.dumps({"status":"success","data":{"candles":self.sealed}}).encode()))
        self.manifest.write_text(f"2025-12-01/TEST,{sha(self.chunk)},1,2\n",encoding="ascii")

    def archive(self):
        a=LiveArchive(self.root,sha(self.db),sha(self.manifest),DAY,self.get,self.guard)
        self.addCleanup(a.close)
        return a

    def test_verified_archive_and_official_extension(self):
        a=self.archive(); hist,refs=a.history("TEST",7,103,self.read)
        self.assertEqual(refs,{dt.date(2026,12,18):98,END:99,EXT[0]:100,EXT[1]:101,EXT[2]:102,DAY:103})
        self.assertEqual(hist[dt.date(2026,12,18)][0],[100,104,99,103,50])
        self.assertIn(dt.date(2026,2,1),hist)
        self.assertEqual(set(hist[EXT[-1]]),set(range(75)))
        self.assertNotIn(DAY,hist)
        self.assertEqual(self.get.call_count,4)
        self.read.assert_called_once_with("instruments/historical/7/5minute",**{"from":"2026-12-22 09:15:00","to":"2026-12-24 15:29:59"})
        self.assertGreaterEqual(self.guard.call_count,10)

    def test_calendar_manifest_seal_mismatch_blocks_before_http(self):
        for db_hash,manifest_hash in (("0"*64,sha(self.manifest)),(sha(self.db),"0"*64)):
            with self.assertRaisesRegex(ValueError,"seal mismatch"):
                LiveArchive(self.root,db_hash,manifest_hash,DAY,self.get,self.guard)
        self.get.assert_not_called()

    def test_partial_five_minute_bucket_is_never_silently_aggregated(self):
        self.sealed.pop(1)
        self.write_seals()
        with self.assertRaisesRegex(ValueError,"Incomplete sealed minute"):
            self.archive().history("TEST",7,103,self.read)
        self.read.assert_not_called()

    def test_chunk_tamper_does_not_call_kite(self):
        a=self.archive(); self.chunk.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"seal mismatch"):
            a.history("TEST",7,103,self.read)
        self.read.assert_not_called()

    def test_wrong_official_date_fails(self):
        self.responses["22122026"]=self.csv(EXT[1],100,101)
        with self.assertRaisesRegex(ValueError,"date mismatch"):
            self.archive()
        self.read.assert_not_called()

    def test_intervening_adjustment_and_current_prev_mismatch_fail(self):
        a=self.archive()
        with self.assertRaisesRegex(ValueError,"Current previous close"):
            a.history("TEST",7,104,self.read)
        self.responses["23122026"]=self.csv(EXT[1],104,102)
        a=self.archive()
        with self.assertRaisesRegex(ValueError,"adjustment"):
            a.history("TEST",7,103,self.read)
        self.read.assert_not_called()

    def test_official_archive_boundary_previous_close_and_chain_mismatch(self):
        self.responses["21122026"]=self.csv(END,98,100)
        a=self.archive()
        with self.assertRaisesRegex(ValueError,"boundary previous close"):
            a.history("TEST",7,103,self.read)
        self.responses["21122026"]=self.csv(END,99,101)
        a=self.archive()
        with self.assertRaisesRegex(ValueError,"adjustment"):
            a.history("TEST",7,103,self.read)
        self.read.assert_not_called()

    def test_missing_stock_and_expected_archive_session_fail(self):
        a=self.archive()
        with self.assertRaisesRegex(ValueError,"Stock-specific"):
            a.history("UNKNOWN",7,103,self.read)
        self.sealed=[x for x in self.sealed if not x[0].startswith(str(END))]
        self.write_seals(); a=self.archive()
        with self.assertRaisesRegex(ValueError,"stock-session history incomplete"):
            a.history("TEST",7,103,self.read)
        self.read.assert_not_called()

    def test_missing_intervening_bar_and_future_candle_fail(self):
        a=self.archive()
        self.read.return_value["candles"].pop()
        with self.assertRaisesRegex(ValueError,"candles incomplete"):
            a.history("TEST",7,103,self.read)
        self.read.return_value["candles"].append(candle(DAY,0))
        with self.assertRaisesRegex(ValueError,"Invalid intervening"):
            a.history("TEST",7,103,self.read)

    def test_invalid_timestamp_and_conflicting_duplicate_fail(self):
        a=self.archive()
        self.read.return_value["candles"].append(candle(EXT[0],0,101))
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            a.history("TEST",7,103,self.read)
        self.read.return_value["candles"][-1][0]="2026-12-22T09:15:00"
        with self.assertRaisesRegex(ValueError,"aligned to IST"):
            a.history("TEST",7,103,self.read)

    def test_marker_mismatch_blocks_before_http(self):
        (self.block/"complete.txt").write_text("2026-12-20",encoding="ascii")
        with self.assertRaisesRegex(ValueError,"block coverage mismatch"):
            self.archive()
        self.get.assert_not_called()
