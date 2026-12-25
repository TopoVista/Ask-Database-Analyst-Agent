import unittest
from decimal import Decimal, localcontext
from segment_contributions import explain_segments as _explain_segments

def explain_segments(total, segments):
    return _explain_segments(total, segments, metric_kind="additive")

TOTAL = ("2400000", "2100000", "2220000", "1800000")
SEGMENTS = {"direct": ("2100000", "2100000", "1800000", "1800000"),
            "marketplace": ("300000", "0", "420000", "0")}

class SegmentTest(unittest.TestCase):
    def test_fixture(self):
        r = explain_segments(TOTAL, SEGMENTS)
        self.assertTrue(r["reconciles"])
        self.assertEqual(r["overall"]["total_change"], "-600000")
        self.assertEqual([row["segment"] for row in r["segments"]], ["direct", "marketplace"])
        self.assertEqual([row["total_change"] for row in r["segments"]], ["-300000", "-300000"])
        self.assertEqual(r["segments"][1]["interaction_effect"], "-120000")
    def test_cell_mismatch(self):
        with self.assertRaisesRegex(ValueError, "all four"):
            explain_segments(TOTAL, {"direct": SEGMENTS["direct"]})
    def test_partial(self):
        with self.assertRaisesRegex(ValueError, "Exactly four"):
            explain_segments(TOTAL, {"one": ("1", "2", "3")})
    def test_decimal_precision(self):
        with localcontext() as ctx:
            ctx.prec = 2
            r = explain_segments(("1.1111", "1.1111", "1.1112", "1.1112"),
                {"x":("0.1111", "0.1111", "0.1112", "0.1112"), "y":("1", "1", "1", "1")})
        self.assertEqual(Decimal(r["overall"]["total_change"]), Decimal("0.0001"))
    def test_net_zero_cancelling_segments(self):
        r = explain_segments(("10","10","10","10"), {"up":("0","0","0","5"), "down":("10","10","10","5")})
        self.assertEqual(r["overall"]["total_change"], "0")
        self.assertEqual([row["segment"] for row in r["segments"]], ["down","up"])
    def test_bad_amount(self):
        for bad in ["NaN", "Infinity", "1e-20", "abc", 1.5]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                explain_segments(("1","1","1","1"), {"x":(bad,"1","1","1")})
    def test_stable_order(self):
        self.assertEqual(explain_segments(TOTAL, SEGMENTS), explain_segments(TOTAL,dict(reversed(list(SEGMENTS.items())))))
    def test_unsupported_metric(self):
        with self.assertRaisesRegex(ValueError, "Only explicitly additive"):
            _explain_segments(TOTAL, SEGMENTS, metric_kind="ratio")
    def test_string_is_not_cells(self):
        with self.assertRaisesRegex(ValueError, "Exactly four"):
            explain_segments("1234", SEGMENTS)
    def test_limits(self):
        with self.assertRaises(ValueError):
            explain_segments(TOTAL, {})
        with self.assertRaises(ValueError):
            explain_segments(TOTAL, {str(i):("0","0","0","0") for i in range(1001)})

if __name__ == "__main__":
    unittest.main()

