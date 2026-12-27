"""Synthetic missing-data impact receipts; no source writes or provider."""
import copy
import unittest

from app.data.descriptor import DatasetDescriptor
from app.data.missing_data_impact import missing_data_impact
from app.data.profiler import fast_profile
from app.data.profiler_deep import deep_profile


class MissingImpactTest(unittest.TestCase):
    def test_row_and_cell_denominators_differ(self):
        columns = ["id", "due", "cost"]
        rows = [
            {"id":1,"due":None,"cost":""},
            {"id":2,"due":"today","cost":0},
            {"id":3,"due":"","cost":"NaN"},
            {"id":4,"due":" ","cost":False},
            {"id":5},
        ]
        original=copy.deepcopy(rows)
        r=missing_data_impact(columns,rows,include_patterns=True)
        self.assertEqual(r["rows_observed"],5)
        self.assertEqual(r["rows_complete"],2)
        self.assertEqual(r["rows_with_missing"],3)
        self.assertEqual(r["total_missing_cells"],5)
        self.assertAlmostEqual(r["complete_case_retained_pct"],40)
        self.assertEqual(r["severity"],{"no_missing":2,"one_missing":1,
                                       "two_to_three_missing":2,"four_or_more_missing":0})
        self.assertEqual(r["pattern_analysis"]["patterns"][0],{"missing_columns":["due","cost"],"rows":2})
        self.assertEqual(r["pattern_analysis"]["other_pattern_rows"],0)
        self.assertEqual(rows,original)

    def test_all_missing_and_empty(self):
        r=missing_data_impact(["a","b"],[{},{"a":"","b":None}],include_patterns=True)
        self.assertEqual(r["rows_all_missing"],2)
        self.assertEqual(r["rows_complete"],0)
        self.assertEqual(r["pattern_analysis"]["patterns"],[{"missing_columns":["a","b"],"rows":2}])
        empty=missing_data_impact(["a"],[],include_patterns=True)
        self.assertIsNone(empty["complete_case_retained_pct"])
        self.assertEqual(empty["rows_all_missing"],0)
        self.assertEqual(empty["pattern_analysis"]["patterns"],[])

    def test_complete_no_patterns(self):
        r=missing_data_impact(["a"],[{"a":0},{"a":False},{"a":" "}],include_patterns=True)
        self.assertEqual(r["rows_complete"],3)
        self.assertEqual(r["pattern_analysis"]["columns_considered"],[])
        self.assertEqual(r["pattern_analysis"]["rows_without_selected_missing"],3)

    def test_wide_projection_is_disclosed_and_pattern_totals_reconcile(self):
        columns=[f"c{i}" for i in range(20)]
        rows=[{c:None if c==cols else 1 for c in columns} for cols in columns]
        r=missing_data_impact(columns,rows,include_patterns=True)
        p=r["pattern_analysis"]
        self.assertEqual(r["rows_with_missing"],20)
        self.assertEqual(p["columns_omitted"],4)
        self.assertEqual(p["rows_with_selected_missing"],16)
        self.assertEqual(p["rows_without_selected_missing"],4)
        self.assertEqual(len(p["patterns"]),10)
        self.assertEqual(sum(x["rows"] for x in p["patterns"])+p["other_pattern_rows"],16)
        self.assertEqual(p["scope"],"selected missing-bearing columns only")

    def test_fast_and_deep_profiles_surface_the_same_complete_case_counts(self):
        rows=[{"x":None,"y":2},{"x":1,"y":""},{"x":0,"y":4}]
        columns=["x","y"]
        descriptor=fast_profile(columns,rows,descriptor_id="test",name="test",source="file:csv",table_name="fixture")
        fast=descriptor.quality_report["missing_data_impact"]
        self.assertIsNone(fast["pattern_analysis"])
        self.assertEqual(fast["total_missing_cells"],descriptor.quality_report["total_missing"])
        deep=deep_profile(columns,rows,descriptor).quality_report["missing_data_impact"]
        self.assertEqual(fast["rows_complete"],deep["rows_complete"])
        self.assertEqual(deep["pattern_analysis"]["distinct_nonempty_patterns"],2)
        self.assertEqual(deep["rows_with_missing"],2)
        self.assertFalse(deep["source_modified"])

    def test_no_row_values_are_disclosed(self):
        rows=[{"key":"SENSITIVE_FIXTURE_VALUE","missing":None}]
        r=missing_data_impact(["key","missing"],rows,include_patterns=True)
        self.assertNotIn("SENSITIVE_FIXTURE_VALUE",repr(r))
