from django.test import SimpleTestCase
from unittest.mock import patch
from .v55 import rules, portal
from .v55.engine import signal


class ResistanceEvidenceTests(SimpleTestCase):
    def test_opening_reject_preserves_numbers_and_original_decision(self):
        opening = [[302, 310, 301.85, 309, 40000], [309, 321, 308, 320, 50000],
                   [320, 327.95, 319, 327, 50516]]
        hours = [[300, 320, 298, 302, 1000]] * 140
        decisions, details = {}, {}
        with patch.object(rules, "piv", return_value=[328.5, 337.15]):
            result = rules.screen("KIOCL", 1, opening, hours, [], [302]*199, 301.7,
                                  decisions=decisions, resistance_details=details)
        self.assertIsNone(result)
        self.assertEqual(decisions["KIOCL"], ("Opening range", "Less than 0.5% room above breakout"))
        self.assertAlmostEqual(details["KIOCL"]["reference"], 327.96)
        self.assertAlmostEqual(details["KIOCL"]["resistance"], 328.5)
        self.assertAlmostEqual(details["KIOCL"]["room_pct"], .1647, places=4)
        state = {"scanner":{"groups":[["Opening range", decisions["KIOCL"][1],["KIOCL"]]],
                            "counts":{"Scanned":1}, "resistance_details":details}}
        report = portal.scanner_report(state, {"stock":"KIOCL"})
        reason = report["page"][0][2]
        self.assertIn("328.50", reason)
        self.assertIn("0.16%", reason)
        self.assertIn("min 0.5%", reason)

    def test_entry_room_remains_blocked(self):
        row={"s":"FIXTURE","h":100,"m":98,"t":100.8,"bars":{15:[100,101,99,100.5]}}
        decisions, details = {}, {}
        self.assertIsNone(signal(row,decisions=decisions,resistance_details=details))
        self.assertEqual(details["FIXTURE"]["required_pct"], 1.0)
        self.assertEqual(decisions["FIXTURE"], ("Breakout", "Less than 1% room to target at entry"))

    def test_retrospective_note_does_not_replace_original_evidence(self):
        import datetime as dt
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        day = dt.date(2026,12,24)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            journal = folder / f"{day}.json"
            original = {"trades":[], "complete":True, "scanner":{"counts":{"Scanned":1},
                "groups":[["Opening range","Less than 0.5% room above breakout",["KIOCL"]]],
                "resistance_details":{"FIXTURE":{"reference":100}}}}
            journal.write_text(json.dumps(original))
            sidecar = journal.with_suffix(".resistance_audit.json")
            sidecar.write_text(json.dumps({"day":str(day),"details":{"KIOCL":{"reference":327.96},"FIXTURE":{"reference":200}}}))
            result = portal.snapshot(folder,day)
            self.assertEqual(result["scanner"]["resistance_details"]["KIOCL"]["reference"],327.96)
            self.assertEqual(result["scanner"]["resistance_details"]["FIXTURE"]["reference"],100)
            self.assertEqual(json.loads(journal.read_text()),original)
