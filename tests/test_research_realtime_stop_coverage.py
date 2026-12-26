import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from research_realtime_stop_coverage import select_stops

class CoverageTests(unittest.TestCase):
    def test_select_multicover(self):
        plan,unmet=select_stops({"a":{"1","2"},"b":{"1"},"c":{"2"}},{"1","2"},2)
        self.assertEqual(plan,["a","b","c"])
        self.assertEqual(unmet,{})
    def test_unmet(self):
        self.assertEqual(select_stops({"a":{"1"}},{"1","2"},2),(["a"],{"1":1,"2":2}))
    def test_invalid_target(self):
        with self.assertRaises(ValueError):
            select_stops({},set(),0)
