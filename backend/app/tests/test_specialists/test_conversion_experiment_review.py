"""Synthetic independent-binomial fixtures; no database, API, or provider."""
import json
import math
import unittest

from app.specialists.conversion_experiment import conversion_experiment_review as review


CONFIRMED = dict(randomized_assignment=True, independent_unique_units=True,
                 fixed_horizon_single_outcome=True, complete_comparable_measurement=True)


class TestConversionExperiment(unittest.TestCase):
    def test_positive_practical_improvement(self):
        r = review(1000, 100, 1000, 180, 2.0, **CONFIRMED)
        self.assertAlmostEqual(r["effect_pp"], 8.0)
        ci = r["confidence_interval_pp"]
        self.assertGreater(ci["lower"], 2.0)
        self.assertGreater(ci["upper"], ci["lower"])
        self.assertTrue(r["significance_test"]["reject_equal_rates"])
        self.assertEqual(r["decision"], "practical_improvement_supported")

    def test_arm_swap_reverses_effect_interval_and_keeps_p(self):
        a = review(1000,100,2000,360,2.0,**CONFIRMED)
        b = review(2000,360,1000,100,2.0,**CONFIRMED)
        self.assertAlmostEqual(a["effect_pp"],-b["effect_pp"])
        self.assertAlmostEqual(a["confidence_interval_pp"]["lower"],-b["confidence_interval_pp"]["upper"])
        self.assertAlmostEqual(a["confidence_interval_pp"]["upper"],-b["confidence_interval_pp"]["lower"])
        self.assertAlmostEqual(a["significance_test"]["p_value"],b["significance_test"]["p_value"])
        self.assertEqual(b["decision"],"practical_decline_supported")

    def test_reference_fixture_and_equal_rates(self):
        r=review(1000,100,1000,100,3.0,**CONFIRMED)
        self.assertEqual(r["effect_pp"],0)
        self.assertAlmostEqual(r["significance_test"]["p_value"],1)
        self.assertFalse(r["significance_test"]["reject_equal_rates"])
        self.assertLess(r["confidence_interval_pp"]["lower"],0)
        self.assertGreater(r["confidence_interval_pp"]["upper"],0)
        self.assertNotEqual(r["decision"],"practical_improvement_supported")

    def test_confirmations_are_all_required(self):
        for field in CONFIRMED:
            with self.subTest(field=field):
                r=review(1000,100,1000,180,2,**{**CONFIRMED,field:False})
                self.assertEqual(r["decision"],"descriptive_only")
                self.assertIn(field,r["missing_confirmations"])
                self.assertIsNone(r["confidence_interval_pp"])
                self.assertIsNone(r["significance_test"])
        self.assertEqual(review(1000,100,1000,180,2)["decision"],"descriptive_only")

    def test_small_zero_all_success_and_unbalanced_withhold_z(self):
        for counts in [(3,0,7,7),(100,0,100,0),(100,100,100,100),(100,0,10_000,200)]:
            with self.subTest(counts=counts):
                r=review(*counts,2,**CONFIRMED)
                self.assertIsNone(r["significance_test"])
                self.assertEqual(r["decision"],"insufficient_for_z_test")
                ci=r["confidence_interval_pp"]
                self.assertLessEqual(-100,ci["lower"])
                self.assertLessEqual(ci["lower"],r["effect_pp"]+1e-10)
                self.assertLessEqual(r["effect_pp"],ci["upper"]+1e-10)
                self.assertLessEqual(ci["upper"],100)

    def test_invalid_values_are_rejected(self):
        for counts in [(0,0,1,1),(-1,0,1,1),(1,-1,1,1),(1,2,1,1),(1,0,0,0),
                       (True,1,2,1),(1.0,1,2,1),("2",1,2,1),(1,0,1_000_000_001,0),
                       (10,1.1,20,1),(10,2,20,21)]:
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                review(*counts,2,**CONFIRMED)
        for threshold in (0,-1,101,float("nan"),float("inf"),True,"2",None):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                review(100,20,100,30,threshold,**CONFIRMED)
        with self.assertRaises(ValueError):
            review(100,20,100,30,2,**{**CONFIRMED,"randomized_assignment":"true"})

    def test_practical_threshold_distinct_from_significance(self):
        r=review(100_000,10_000,100_000,10_500,2.0,**CONFIRMED)
        self.assertTrue(r["significance_test"]["reject_equal_rates"])
        self.assertEqual(r["decision"],"interval_within_practical_range")
        r=review(1000,100,1000,180,8,**CONFIRMED)
        self.assertEqual(r["decision"],"inconclusive_practical_effect")

    def test_extreme_denominators_json_and_underflow(self):
        r=review(10**9,10,10**9,10**9-10,1,**CONFIRMED)
        self.assertEqual(r["decision"],"practical_improvement_supported")
        self.assertIsNone(r["significance_test"]["p_value"])
        self.assertEqual(r["significance_test"]["p_value_upper_bound"],1e-300)
        json.dumps(r,allow_nan=False)

    def test_every_small_table_interval_contains_point_and_is_bounded(self):
        for cn in range(1,11):
            for vn in range(1,11):
                for cx in range(cn+1):
                    for vx in range(vn+1):
                        r=review(cn,cx,vn,vx,1,**CONFIRMED)
                        ci=r["confidence_interval_pp"]
                        assert -100<=ci["lower"]<=r["effect_pp"]+1e-10
                        assert r["effect_pp"]<=ci["upper"]+1e-10<=100+1e-10
                        assert math.isfinite(ci["lower"]) and math.isfinite(ci["upper"])
