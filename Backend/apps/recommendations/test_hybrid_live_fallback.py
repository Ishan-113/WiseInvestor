"""Synthetic no-network verification of full original priority and live prefixes."""
import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
from django.test import SimpleTestCase
from .hybrid_v55 import live_fallback, forward
from .v55 import paper
from .test_weighted_risky import fixture

START=dt.datetime(2026,12,28,9,15,tzinfo=paper.IST)
CLOCK=START+dt.timedelta(minutes=26,seconds=5)


class LiveFallbackTests(SimpleTestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.folder=Path(t.name)
        self.journal=self.folder/f"{START.date()}.json"
        (self.folder/f"{START.date()}.started").touch()
        self.state=dict(asof=(START+dt.timedelta(minutes=25)).isoformat(),complete=True,trades=[],missing_quotes=0,
            scanner=dict(counts={"Scanned":2,"Shortlisted":1},quote_diagnostics={"completed_opening_cutoff":(START+dt.timedelta(minutes=15)).isoformat()},shortlisted_symbols=["A"],groups=[["Breakout","No breakout",["A"]],["Price","Below min",["B"]]]))
    def save(self):self.journal.write_text(json.dumps(self.state))
    def gate(self):
        self.save()
        return live_fallback.original_gate(self.folder,["A","B"],START,CLOCK)
    def test_complete_current_original_no_signal_is_the_only_fallback_permission(self):
        self.assertIs(self.gate(),False)
        self.state["complete"]=False;self.assertIsNone(self.gate())
        self.state["complete"]=True;self.state["asof"]=(START+dt.timedelta(minutes=24)).isoformat();self.assertIsNone(self.gate())
    def test_unallocated_original_qualification_still_suppresses_fallback(self):
        self.state["scanner"]["groups"][0]=["Capacity","Cash or risk budget below one share",["A"]]
        self.assertIs(self.gate(),True)
        self.state["scanner"]["groups"][0]=["Setup","Additional criteria for entry 2 not met",["A"]]
        self.assertIs(self.gate(),True)
    def test_gap_or_universe_mismatch_blocks(self):
        self.state["missing_quotes"]=1
        with self.assertRaises(forward.Blocked):self.gate()
        self.state["missing_quotes"]=0;self.state["scanner"]["groups"][0][2]=["B"]
        with self.assertRaises(forward.Blocked):self.gate()
    def test_missing_shortlist_or_completion_counts_block(self):
        self.state["scanner"].pop("shortlisted_symbols")
        with self.assertRaises(forward.Blocked):self.gate()
        self.state["scanner"]["shortlisted_symbols"]=["A"]
        self.state["scanner"]["counts"]["Shortlisted"]=0
        with self.assertRaises(forward.Blocked):self.gate()
    def test_synthetic_or_error_never_unlocks(self):
        self.state["synthetic"]=True
        with self.assertRaises(forward.Blocked):self.gate()
        self.state.pop("synthetic");(self.folder/f"{START.date()}.error").touch()
        with self.assertRaises(forward.Blocked):self.gate()
    def test_causal_fallback_observation_uses_complete_prefix_and_full_universe(self):
        base=fixture("A");base["d"]=str(START.date());base["bars"]={}
        bars={i:[110,111,109,110,1000] for i in range(26)}
        arch=Mock();arch.history.return_value=({}, {})
        with patch.dict("os.environ",{"WISEINVESTOR_HYBRID_ARCHIVE_ROOT":"fixture"}), patch("apps.recommendations.v55.portal.journal_root",return_value=self.folder), patch.object(live_fallback,"original_gate",return_value=False), patch.object(paper,"now",return_value=CLOCK), patch("apps.recommendations.hybrid_v55.live_archive.LiveArchive",return_value=arch),patch.object(live_fallback,"build_snapshot",return_value=base),patch.object(paper,"candles",return_value={START.date():bars}):
            src=live_fallback.observe(1,START,["A","B"],{"A":(1,100,{})},Mock(),Mock(),lambda:None)
            first=next(src);src.close()
        self.assertEqual(first["last"],25);self.assertEqual(first["verified_source"],live_fallback.SOURCE)
        self.assertEqual(first["original"],{"A":None,"B":None})
        self.assertEqual(list(first["fallback"]["A"]["bars"]),list(range(15,26)))
        self.assertIsNone(first["fallback"]["B"])
    def test_provider_recovers_original_without_long_and_never_routes_on_a_gap(self):
        from .test_original_reconstruction import candidate
        source,_=candidate()
        history=dict.fromkeys(paper.history_sessions(START.date()),next(iter(source["history"].values())))
        originals={"A":(1,99,source["opening"])}
        bars=source["minutes"]
        def observe():
            with patch.object(paper,"now",return_value=CLOCK+dt.timedelta(minutes=60)), patch.object(
                paper,"candles",side_effect=[history,{START.date():bars}]),patch.object(
                live_fallback,"original_gate",side_effect=AssertionError("Long unavailable")):
                return next(live_fallback.observe(1,START,["A"],{},Mock(),Mock(),lambda:None,originals=originals))
        self.assertEqual(observe()["last"],85)
        bars[15]=[105,106.03,104.8,106.01,1000]
        with self.assertRaises(forward.OriginalQualified):observe()
        del bars[15]
        with self.assertRaisesMessage(forward.Blocked,"Incomplete original"):observe()

    def test_missed_first_observation_blocks_instead_of_backfilling(self):
        with patch.object(live_fallback,"original_gate",return_value=False),patch.object(paper,"now",return_value=CLOCK+dt.timedelta(minutes=1)):
            with self.assertRaisesMessage(forward.Blocked,"before the fallback start window"):
                next(live_fallback.observe(1,START,["A"],{},Mock(),Mock(),lambda:None))


    def test_hybrid_gap_requires_exact_common_exclusion(self):
        self.save()
        with self.assertRaises(forward.Blocked):
            live_fallback.original_gate(self.folder,["A","B"],START,CLOCK,required_exclusions={"B"})
        reason="Opening close at or below INR 100"
        self.state["scanner"]["groups"][1]=["Opening range",reason,["B"]]
        self.state["scanner"]["quote_diagnostics"]["candle_exclusions"]={"B":reason}
        self.save()
        self.assertIs(live_fallback.original_gate(self.folder,["A","B"],START,CLOCK,required_exclusions={"B"}),False)
