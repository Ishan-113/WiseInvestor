from datetime import date,timedelta
from django.test import SimpleTestCase
from unittest.mock import patch
from .hybrid_v55 import original_reconstruction as reconstruction
from .v55 import paper

DAY=date(2026,12,28)


def rejected():
    return {"opening":{i:[105,107,103,104,50000] for i in range(3)}}


def candidate():
    dates=[DAY-timedelta(days=i) for i in range(1,7)]
    history={d:{k:[99,112 if k==35 else 101,97,99,10000] for k in range(75)} for d in dates}
    opening={0:[102.5,104,102,103,200000],1:[103,105,102.5,104,200000],2:[104,106,103,105,200000]}
    bars={k:[105,105.5,104.8,105,1000] for k in range(15,25)}
    return {"opening":opening,"previous_close":99,"history":history,"minutes":bars},dates


class OriginalReconstructionTests(SimpleTestCase):
    def test_complete_opening_rejection_and_waiting_before_window(self):
        for last,status in [(14,"awaiting_original_window"),(24,"no_original_qualification"),(120,"no_original_qualification")]:
            result=reconstruction.reconstruct_original(DAY,["A"],{"A":rejected()},{},last_completed=last)
            self.assertEqual(result["status"],status)
            self.assertTrue(result["historical_only"])
            self.assertFalse(result["actionable"])

    def test_missing_symbol_or_opening_cannot_prove_absence(self):
        result=reconstruction.reconstruct_original(DAY,["A","B"],{"A":rejected()},{},last_completed=50)
        self.assertEqual(result["status"],"blocked")
        result=reconstruction.reconstruct_original(DAY,["A"],{"A":{"opening":{}}},{},last_completed=50)
        self.assertEqual(result["status"],"blocked")

    def test_exact_frozen_model_qualification_from_independent_complete_data(self):
        supplied,dates=candidate()
        supplied["minutes"][15]=[105,106.03,104.8,106.01,1000]
        result=reconstruction.reconstruct_original(DAY,["DEMO"],{"DEMO":supplied},{"DEMO":dates},last_completed=15)
        self.assertEqual(result["status"],"original_qualified")
        self.assertEqual(result["qualified"],[{"symbol":"DEMO","minute":15,"pattern":27}])
        self.assertFalse(result["actionable"])

    def test_future_bars_never_affect_earlier_prefix_and_gaps_block(self):
        supplied,dates=candidate()
        supplied["minutes"][24]=[105,107,104.8,106.5,1000]
        before=reconstruction.reconstruct_original(DAY,["A"],{"A":supplied},{"A":dates},last_completed=23)
        self.assertEqual(before["status"],"awaiting_original_window")
        supplied["minutes"].pop(17)
        missing=reconstruction.reconstruct_original(DAY,["A"],{"A":supplied},{"A":dates},last_completed=24)
        self.assertEqual(missing["status"],"blocked")

    def test_missing_prior_session_or_bar_never_negative_evidence(self):
        supplied,dates=candidate()
        supplied["history"].pop(dates[0])
        result=reconstruction.reconstruct_original(DAY,["A"],{"A":supplied},{"A":dates},last_completed=50)
        self.assertEqual(result["status"],"blocked")
        supplied,dates=candidate()
        supplied["history"][dates[0]].pop(5)
        result=reconstruction.reconstruct_original(DAY,["A"],{"A":supplied},{"A":dates},last_completed=50)
        self.assertEqual(result["status"],"blocked")
