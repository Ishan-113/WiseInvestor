import unittest
from unittest.mock import patch
from .hybrid_v55.forward_decisions import inspect_prefix
from .hybrid_v55 import engine as hybrid
from .weighted_risky import engine as weighted

DAY="2026-12-24"

def fixture(symbol="TEST"):
    bars={i:[109.9,110.1,109.8,110,1000] for i in range(15,361)}
    for i in range(15,20):bars[i]=[109.5,109.8,108.5,109,1000]
    for i in range(20,25):bars[i]=[109,110,108.9,109.9,1200]
    bars[40]=[110,119,109.7,118,1500]
    return dict(s=symbol,d=DAY,h=110,l=100,m=105,c=109,gain=.065,vol=10000000,
        body=.8,wick=.1,strength=True,base=1,repeat=True,ma=True,
        major=[[118,118,3,3],[118,118,3,3]],pivot=116,
        hist=[100.]*20,ema9=100.,bars=bars)


def compression(symbol="COMPRESSION"):
    x=fixture(symbol)
    for j in range(15,30):x["bars"][j]=[109.2,109.5,109,109.3,1000]
    for j in range(30,35):x["bars"][j]=[109.4,110.6,109.2,110.5,1000]
    x["bars"][35]=[110.5,110.6,110.2,110.4,1000]
    x["strength"]=False
    return x


def original(symbol="ORIGINAL"):
    x=fixture(symbol); x["t"]=118
    x["bars"][24]=[109.7,110.2,109.6,110.1,1200]
    return x


def inspect(last, orig, fallback, **kw):
    with patch("socket.socket",side_effect=AssertionError("Network prohibited")), patch("socket.getaddrinfo",side_effect=AssertionError("DNS prohibited")):
        return inspect_prefix(DAY,last,list(orig),orig,fallback,**kw)


class PrefixResearchTests(unittest.TestCase):
    def test_no_fallback_before_original_window_complete(self):
        x=fixture()
        for end in range(15,25):
            result=inspect(end,{"TEST":None},{"TEST":x})
            self.assertEqual(result["entries"],[])
            self.assertEqual(result["status"],"awaiting_original_window")
        result=inspect(25,{"TEST":None},{"TEST":x})
        self.assertEqual(result["entries"][0]["minute"],25)

    def test_prefix_matches_frozen_fallback_replay(self):
        x=fixture()
        groups,_=weighted.prepare([x],DAY,DAY)
        compression_groups,_=hybrid.prepare_compression([x],DAY,DAY)
        for capital in (20000,100000):
            for slip in (.0005,.001):
                _,full=hybrid.replay(hybrid.route({},groups,compression_groups),capital,slip)
                result=inspect(25,{"TEST":None},{"TEST":x},capital=capital,slippage=slip)
                self.assertEqual(result["entries"],[{k:t[k] for k in result["entries"][0]} for t in full])
                self.assertNotIn("net",result["entries"][0]);self.assertNotIn("reason",result["entries"][0])
                self.assertEqual(result["entries"],inspect(360,{"TEST":None},{"TEST":x},capital=capital,slippage=slip)["entries"])

    def test_original_qualifies_on_final_minute_blocks_risky(self):
        x=fixture("RISKY");o=original()
        args=({"RISKY":None,"ORIGINAL":o},{"RISKY":x,"ORIGINAL":None})
        self.assertFalse(inspect(23,*args)["original_qualified"])
        for end in (24,25,35,360):
            result=inspect(end,*args)
            self.assertTrue(result["original_qualified"])
            self.assertEqual([t["ticker"] for t in result["entries"]],["ORIGINAL"])

    def test_original_priority_even_below_minimum_share(self):
        o=original();x=fixture("RISKY")
        for k in ("h","m","t"):o[k]*=100000
        o["hist"]=[v*100000 for v in o["hist"]]
        o["bars"]={i:[*(p*100000 for p in bar[:4]),bar[4]] for i,bar in o["bars"].items()}
        result=inspect(25,{"ORIGINAL":o,"RISKY":None},{"ORIGINAL":None,"RISKY":x},capital=20000)
        self.assertTrue(result["original_qualified"])
        self.assertEqual(result["entries"],[])

    def test_incomplete_universe_or_bar_blocks_all(self):
        x=fixture();o=original();del o["bars"][24]
        result=inspect(25,{"ORIGINAL":o,"TEST":None},{"ORIGINAL":None,"TEST":x})
        self.assertEqual(result["status"],"blocked");self.assertEqual(result["entries"],[])
        result=inspect(25,{"OTHER":None,"TEST":None},{"TEST":x})
        self.assertEqual(result["status"],"blocked")
        del x["bars"][25]
        self.assertEqual(inspect(25,{"TEST":None},{"TEST":x})["status"],"blocked")

    def test_future_invalid_bar_value_not_observed(self):
        x=fixture(); a=inspect(25,{"TEST":None},{"TEST":x})
        x["bars"][26]=None
        self.assertEqual(a,inspect(25,{"TEST":None},{"TEST":x}))
        self.assertEqual(inspect(26,{"TEST":None},{"TEST":x})["status"],"blocked")

    def test_compression_only_causal_prefix(self):
        x=compression();args=({"COMPRESSION":None},{"COMPRESSION":x})
        self.assertEqual(inspect(34,*args)["entries"],[])
        first=inspect(35,*args)["entries"]
        self.assertEqual(first[0]["arm"],"new compression")
        self.assertEqual(first[0]["minute"],35)
        self.assertEqual(first,inspect(360,*args)["entries"])

    def test_weighted_first_priority_over_later_compression(self):
        x=fixture("RISKY");c=compression();args=({"RISKY":None,"COMPRESSION":None},{"RISKY":x,"COMPRESSION":c})
        first=inspect(25,*args)["entries"]
        self.assertEqual([t["ticker"] for t in first],["RISKY"])
        self.assertEqual(first,inspect(360,*args)["entries"])

    def test_early_compression_then_later_weighted_remains_chronological(self):
        c=compression();x=fixture("RISKY")
        for j in range(20,35):x["bars"][j]=[109.5,109.8,108.9,109,1000]
        for j in range(35,40):x["bars"][j]=[109,110.1,108.9,110.05,1200]
        args=({"RISKY":None,"COMPRESSION":None},{"RISKY":x,"COMPRESSION":c})
        a=inspect(35,*args)["entries"]
        self.assertEqual([t["ticker"] for t in a],["COMPRESSION"])
        b=inspect(40,*args)["entries"]
        self.assertEqual([t["ticker"] for t in b],["COMPRESSION","RISKY"])
        self.assertEqual(a,b[:1]);self.assertEqual(b,inspect(360,*args)["entries"])

    def test_earlier_compression_deduplicates_later_weighted_same_symbol(self):
        x=compression("BOTH");x["strength"]=True
        for j in range(35,40):x["bars"][j]=[109.5,109.8,108.5,109,1000]
        x["bars"][35]=[110.5,110.6,108.5,109,1000]
        for j in range(40,45):x["bars"][j]=[109,111,108.9,110.9,1200]
        x["bars"][45]=[110.9,111.1,110.7,111,1000]
        weighted_groups,_=weighted.prepare([x],DAY,DAY)
        self.assertEqual(weighted_groups[DAY][0]["i"],45)
        args=({"BOTH":None},{"BOTH":x})
        a=inspect(35,*args)["entries"]
        self.assertEqual(a[0]["arm"],"new compression")
        self.assertEqual(a,inspect(45,*args)["entries"])
        self.assertEqual(a,inspect(360,*args)["entries"])

    def test_pending_or_closed_prior_exit_never_sizes_later_entry(self):
        c=compression();x=fixture("RISKY")
        for j in range(20,35):x["bars"][j]=[109.5,109.8,108.9,109,1000]
        for j in range(35,40):x["bars"][j]=[109,110.1,108.9,110.05,1200]
        stopped=dict(c,bars=dict(c["bars"]));stopped["bars"][36]=[110,110,107,107,1000]
        target=dict(c,bars=dict(c["bars"]));target["bars"][36]=[115,120,115,119,1000]
        orig={"RISKY":None,"COMPRESSION":None}
        args=lambda row: {"RISKY":x,"COMPRESSION":row}
        for capital in (20000,100000):
            a=inspect(40,orig,args(c),capital=capital)["entries"]
            b=inspect(40,orig,args(stopped),capital=capital)["entries"]
            z=inspect(40,orig,args(target),capital=capital)["entries"]
            self.assertEqual([t["ticker"] for t in a],["COMPRESSION","RISKY"])
            self.assertEqual(a,b);self.assertEqual(a,z)

    def test_allocator_caps_and_whole_shares(self):
        rows={s:fixture(s) for s in ("A","B","C","D","E")}
        for cap in (20000,100000):
            for slip in (.0005,.001):
                result=inspect(25,dict.fromkeys(rows),rows,capital=cap,slippage=slip)
                self.assertEqual(result["status"],"theoretical_prefix")
                entries=result["entries"]
                self.assertTrue(entries);self.assertLessEqual(len(entries),3)
                self.assertLessEqual(sum(t["entry"]*t["shares"] for t in entries),100000)
                cash=0
                for t in entries:
                    n=t["shares"];self.assertIsInstance(n,int);self.assertGreater(n,0)
                    fee=weighted.fees(t["entry"],n,[(n,t["stop"])])
                    self.assertLessEqual(n*(t["entry"]-t["stop"])+fee,cap*.005)
                    cash+=n*t["entry"]+fee
                self.assertLessEqual(cash,cap)

if __name__=="__main__":unittest.main()
