"""Offline clock-driven Hybrid recovery through the last frozen entry minute."""
import datetime as dt
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .hybrid_v55 import forward
from .test_hybrid_forward import InlineThread, OPEN, DAY
from .test_hybrid_forward_decisions import compression, fixture
from .test_hybrid_live_features import inputs
from .v55 import paper


@override_settings(DEBUG=True)
class HybridSessionTests(SimpleTestCase):
    def test_interrupted_provider_replays_allocations_and_only_emits_new_open_plan(self):
        org=SimpleNamespace(pk=314)
        clock=OPEN-dt.timedelta(minutes=4)
        symbols=["EARLY","LATE"]+[f"OTHER{i}" for i in range(2468)]
        master="tradingsymbol,instrument_token,segment,instrument_type\n"+"".join(
            f"{s},{i+1},NSE,EQ\n" for i,s in enumerate(symbols))
        nse=("SYMBOL,SERIES\n"+"".join(f"{s},EQ\n" for s in symbols)).encode()
        bars={1:compression()["bars"],2:fixture()["bars"]}
        for k in range(20,35):bars[2][k]=[109.5,109.8,108.9,109,1000]
        for k in range(35,40):bars[2][k]=[109,110.1,108.9,110.05,1200]
        bars[2][40]=[110,110.1,109.9,110,1000]
        bars[2][42]=[110,121,109.7,118,1500]
        _,history,prior,_=inputs()
        emitted=[]
        failed=False

        def sleep(seconds):
            nonlocal clock
            clock+=dt.timedelta(seconds=seconds)

        def read(path,**params):
            nonlocal failed
            if path=="instruments/NSE":return master
            if path=="quote":
                return {name:dict(timestamp=clock.isoformat(),ohlc=dict(close=100,high=110 if name[4:] in symbols[:2] else 102),
                                  volume=12000000) for name in params["i"]}
            _,_,token,interval=path.split("/")
            token=int(token)
            end=dt.datetime.fromisoformat(params["to"]).replace(tzinfo=paper.IST)
            self.assertLess(end,clock)
            def candle(d,k,row):
                return [(OPEN.replace(year=d.year,month=d.month,day=d.day)+dt.timedelta(minutes=k)).isoformat(),*row]
            if interval=="5minute":
                if end.date()==DAY and paper.offset(end)==14:
                    return {"candles":[candle(DAY,k,[101,110,100,109,2500000 if token==1 else 3500000]) for k in (0,5,10)]}
                return {"candles":[candle(d,k*5,row) for d in paper.history_sessions(DAY) for k,row in history[d].items()]}
            if paper.offset(end)==29 and not failed:
                failed=True
                raise TimeoutError("synthetic outage")
            return {"candles":[candle(DAY,k,row) for k,row in bars[token].items() if k<=paper.offset(end)]}

        def capture(org,user,now):
            state=forward.read_state(org.pk,DAY)
            emitted.extend((r["ticker"],r["minute"],state["last_completed"]) for r in state["entries"]
                           if r["kind"]=="market-derived entry observation")

        with (TemporaryDirectory() as tmp,
              patch.dict(os.environ,{"WISEINVESTOR_HYBRID_ARCHIVE_ROOT":"synthetic"}),
              patch.object(forward,"root",return_value=Path(tmp)),
              patch.object(forward,"_guard",lambda *a:None),
              patch.object(forward,"active_local_kite_session",lambda:("fixture","test",org.pk)),
              patch.object(forward.threading,"Thread",InlineThread),
              patch.object(forward.time,"sleep",sleep),patch.object(paper,"now",lambda:clock),
              patch.object(paper,"connect",return_value=read),
              patch.object(forward.requests,"get",return_value=SimpleNamespace(status_code=200,content=nse,raise_for_status=lambda:None)),
              patch("apps.recommendations.hybrid_v55.live_archive.LiveArchive") as archive,
              patch("apps.recommendations.hybrid_v55.publication.auto_publish",capture)):
            archive.return_value.history.return_value=(history,prior)
            self.assertIsNone(forward.start_scan(org,None,100000))
            state=forward.read_state(org.pk,DAY)
            self.assertTrue(failed,state)
            self.assertTrue(state["retryable"])
            self.assertEqual(state["last_completed"],28)
            self.assertEqual(emitted,[])
            clock=OPEN+dt.timedelta(minutes=38,seconds=10)
            self.assertIsNone(forward.start_scan(org,None,100000))
            state=forward.read_state(org.pk,DAY)
            self.assertEqual(state["status"],"complete",state)
            self.assertEqual(state["counts"]["mapped"],2470)
            self.assertEqual(state["last_completed"],280)
            self.assertEqual(state["counts"]["observations"],280-37+1)
            self.assertEqual(emitted,[("LATE",40,40)])
            self.assertEqual([(r["ticker"],r["minute"],r["kind"]) for r in state["entries"]],
                             [("EARLY",35,"historical only"),("LATE",40,"closed observation")])
            self.assertEqual(clock,OPEN+dt.timedelta(minutes=282))
