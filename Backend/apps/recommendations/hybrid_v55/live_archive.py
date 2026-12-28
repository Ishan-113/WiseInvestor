"""Read-only sealed stock history and causal official-session extension.

No orders or credentials; the caller supplies scoped GET functions. Preserve
the frozen archive's prior-close seed and session-aligned five-minute bars.
Only the explicitly pinned archive is accepted, never an arbitrary local cache.
"""
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from ..v55 import rules
from ..v55.scheduler import VERIFIED_YEARS, trading_day
from ..weighted_risky.engine import finite

IST=dt.timezone(dt.timedelta(hours=5,minutes=30))
_SHA=re.compile(r"[a-fA-F0-9]{64}")


def _sealed(path, expected):
    if not isinstance(expected,str) or not _SHA.fullmatch(expected):
        raise ValueError("Archive seal not configured")
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected.lower():
        raise ValueError("Archive seal mismatch")
    return raw


def _positive(value):
    try:
        result=Decimal(str(value))
    except (InvalidOperation,ValueError):
        raise ValueError("Invalid official close") from None
    if not result.is_finite() or result<=0:
        raise ValueError("Invalid official close")
    return result


def _stamp(raw):
    try:
        t=dt.datetime.fromisoformat(raw)
    except (TypeError,ValueError):
        raise ValueError("Invalid historical candle timestamp") from None
    if t.utcoffset()!=IST.utcoffset(None) or t.second or t.microsecond:
        raise ValueError("Historical candle not aligned to IST minutes")
    return t, t.hour*60+t.minute-555


def _bar_values(values):
    if len(values)!=5 or not all(finite(v) for v in values):
        return False
    o,h,l,c,v=values
    return 0<l<=min(o,c)<=max(o,c)<=h and v>=0


def _symbol_safe(symbol):
    return (isinstance(symbol,str) and 1<=len(symbol)<=50 and symbol not in (".","..")
            and not any(c in symbol for c in "/\\:\x00") and not any(ord(c)<32 for c in symbol))


class LiveArchive:
    def __init__(self,root,calendar_sha256,manifest_sha256,day,official_get,guard):
        if type(day) is not dt.date:
            raise ValueError("Invalid Hybrid session date")
        self.root=Path(root)
        self.day=day
        self.guard=guard
        guard()
        if not trading_day(day,automatic=True):
            raise ValueError("Hybrid date is not a verified trading session")
        calendar=_sealed(self.root/"calendar.db",calendar_sha256)
        raw=_sealed(self.root/"progress.csv",manifest_sha256)
        self.hashes={}
        for row in csv.reader(io.StringIO(raw.decode("utf-8-sig"))):
            if len(row)<4 or not _SHA.fullmatch(row[1]):
                raise ValueError("Invalid archive manifest")
            block,sep,symbol=row[0].partition("/")
            if not sep or not _symbol_safe(symbol) or dt.date.fromisoformat(block).isoformat()!=block or row[0] in self.hashes:
                raise ValueError("Invalid archive manifest key")
            self.hashes[row[0]]=row[1]
        if not self.hashes:
            raise ValueError("Empty archive manifest")
        self.calendar=sqlite3.connect(":memory:")
        try:
            # Use exactly the verified database bytes, never a mutable on-disk
            # connection (and never create a WAL or alter the source database).
            self.calendar.deserialize(calendar)
            self.calendar.execute("pragma query_only=on")
            self.end=dt.date.fromisoformat(self.calendar.execute("select max(d) from eq").fetchone()[0])
            if self.end>=day:
                raise ValueError("Archive does not precede live session")
            starts=sorted({dt.date.fromisoformat(key.partition("/")[0]) for key in self.hashes})
            self.blocks=[]
            for i,start in enumerate(starts):
                end=starts[i+1]-dt.timedelta(days=1) if i+1<len(starts) else self.end
                marker=self.root/"minute"/str(start)/"complete.txt"
                if end<start or dt.date.fromisoformat(marker.read_text(encoding="ascii").strip())!=end:
                    raise ValueError("Archive block coverage mismatch")
                self.blocks.append((start,end))
            if starts[0]>day-dt.timedelta(days=365):
                raise ValueError("Archive does not cover required structural history")
            self.boundary=self._load_official(self.end,official_get)
            self.official={}
            date=self.end+dt.timedelta(days=1)
            while date<day:
                if trading_day(date,automatic=True):
                    self.official[date]=self._load_official(date,official_get)
                elif date.year not in VERIFIED_YEARS:
                    raise ValueError("Intervening trading calendar unverified")
                date+=dt.timedelta(days=1)
            if not self.official:
                raise ValueError("No official extension to validate current previous close")
        except BaseException:
            self.calendar.close()
            raise

    def _load_official(self,day,official_get):
        self.guard()
        url=f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv"
        response=official_get(url,timeout=15,allow_redirects=False)
        self.guard()
        if response.status_code!=200:
            raise ValueError("Official completed-session data unavailable")
        return self._official_rows(response.content,day)

    @staticmethod
    def _official_rows(content,day):
        rows=csv.DictReader(io.StringIO(content.decode("utf-8-sig")),skipinitialspace=True)
        required={"SYMBOL","SERIES","DATE1","PREV_CLOSE","CLOSE_PRICE"}
        if not rows.fieldnames or not required.issubset(x.strip() for x in rows.fieldnames):
            raise ValueError("Official completed-session header invalid")
        result={}
        for raw in rows:
            row={k.strip():v.strip() for k,v in raw.items() if k is not None and isinstance(v,str)}
            try:
                stamped=dt.datetime.strptime(row["DATE1"],"%d-%b-%Y").date()
            except (KeyError,ValueError):
                raise ValueError("Official session date invalid") from None
            if stamped!=day:
                raise ValueError("Official session date mismatch")
            if row.get("SERIES")!="EQ":continue
            symbol=row.get("SYMBOL")
            if not _symbol_safe(symbol) or symbol in result:
                raise ValueError("Official duplicate or invalid EQ symbol")
            result[symbol]=(row.get("PREV_CLOSE"),row.get("CLOSE_PRICE"))
        if not result:
            raise ValueError("Official EQ data empty")
        return result

    def _sealed_history(self,symbol,refs):
        first=self.day-dt.timedelta(days=365)
        if first>self.end:
            raise ValueError("Sealed history too old")
        raw_days=defaultdict(dict)
        for begin,end in self.blocks:
            if end<first or begin>self.end:continue
            self.guard()
            key=f"{begin}/{symbol}"
            if key not in self.hashes:
                raise ValueError("Required stock archive chunk missing")
            path=self.root/"minute"/str(begin)/(symbol+".gz")
            payload=json.loads(gzip.decompress(_sealed(path,self.hashes[key])))
            if payload.get("status")!="success":
                raise ValueError("Historical archive response invalid")
            for stamp,*values in payload["data"]["candles"]:
                t,k=_stamp(stamp); d=t.date()
                if not begin<=d<=end:
                    raise ValueError("Candle outside sealed archive block")
                if not first<=d<=self.end or not 0<=k<375:
                    continue
                if not _bar_values(values):
                    raise ValueError("Invalid sealed minute candle")
                if k in raw_days[d] and raw_days[d][k]!=values:
                    raise ValueError("Conflicting sealed minute candle")
                raw_days[d][k]=values
        if any(set(bars)!=set(range(375)) for bars in raw_days.values()):
            raise ValueError("Incomplete sealed minute candles")
        history={d:{k//5:list(rules.bar([bars[j] for j in range(k,k+5)]))
                    for k in range(0,375,5)}
                 for d,bars in raw_days.items()}
        expected={d for d in refs if first<=d<=self.end}
        if not expected.issubset(history):
            raise ValueError("Sealed stock-session history incomplete")
        return history

    def _extended_history(self,token,read):
        first,last=min(self.official),max(self.official)
        self.guard()
        payload=read(f"instruments/historical/{token}/5minute",
                     **{"from":f"{first} 09:15:00","to":f"{last} 15:29:59"})
        self.guard()
        history=defaultdict(dict)
        for stamp,*values in payload["candles"]:
            t,k=_stamp(stamp); d=t.date()
            if d not in self.official or not 0<=k<375 or k%5 or not _bar_values(values):
                raise ValueError("Invalid intervening five-minute candle")
            index=k//5
            if index in history[d] and history[d][index]!=values:
                raise ValueError("Conflicting intervening candle")
            history[d][index]=values
        if set(history)!=set(self.official) or any(set(b)!=set(range(75)) for b in history.values()):
            raise ValueError("Intervening completed-session candles incomplete")
        return dict(history)

    def history(self,symbol,token,prev,read):
        if not _symbol_safe(symbol) or type(token) is not int or token<=0:
            raise ValueError("Invalid requested stock identity")
        self.guard()
        refs={dt.date.fromisoformat(d):float(p) for d,p in self.calendar.execute(
            "select d,prev from eq where s=?",(symbol,)) if p}
        if not refs or max(refs)!=self.end:
            raise ValueError("Stock-specific official archive coverage unavailable")
        if symbol not in self.boundary:
            raise ValueError("Stock missing in official archive boundary session")
        boundary_prev,last_close=map(_positive,self.boundary[symbol])
        if boundary_prev!=_positive(refs[self.end]):
            raise ValueError("Official archive boundary previous close differs from sealed calendar")
        for d,rows in self.official.items():
            if symbol not in rows:
                raise ValueError("Stock missing in official completed session")
            previous,close=map(_positive,rows[symbol])
            if previous!=last_close:
                raise ValueError("Intervening official previous-close adjustment")
            refs[d]=float(previous)
            last_close=close
        if _positive(prev)!=last_close:
            raise ValueError("Current previous close differs from last official close")
        refs[self.day]=float(last_close)
        historical=self._sealed_history(symbol,refs)
        historical.update(self._extended_history(token,read))
        self.guard()
        return historical,refs

    def close(self):
        self.calendar.close()
