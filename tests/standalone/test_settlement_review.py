"""Standalone standard-library tests; fixtures are entirely invented."""
import importlib.util
import json
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[2] / 'backend/app/specialists/settlement_review.py'
spec = importlib.util.spec_from_file_location('standalone_settlement_review', MODULE)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)

START, END, THROUGH = '2025-01-01T00:00:00Z', '2025-02-01T00:00:00Z', '2025-02-10T00:00:00Z'
P = lambda key='a', amount='12.30', at='2025-01-03T00:00:00Z', currency='INR': dict(payment_id=key,amount=amount,currency=currency,captured_at=at)
S = lambda id='s', key='a', amount='12.30', at='2025-01-04T00:00:00Z', currency='INR': dict(payout_id=id,payment_id=key,amount=amount,currency=currency,settled_at=at)


def run(pay=None, payouts=None, **options):
    return review.settlement_review(pay if pay is not None else [P()], payouts if payouts is not None else [S()],
        **(dict(window_start=START,window_end=END,observed_through=THROUGH,confirm_selected_feeds=True)|options))


class SettlementReviewTests(unittest.TestCase):
    def test_decimal_exact(self):
        r=run([P(amount='0.3')],[S('x', amount='0.1'),S('y',amount='0.2')]); c=r['cases'][0]
        self.assertEqual((c['classification'],c['observed_delta'],c['observed_payout_amount']),('observed_split_exact','0.0','0.3'))
        self.assertFalse(r['certified']); self.assertEqual(c['payout_rows'],[1,2])

    def test_single_and_sla_boundary(self):
        for time,expected in [('2025-01-06T00:00:00Z','observed_within_sla'),('2025-01-06T00:00:00.000001Z','observed_late')]:
            with self.subTest(time=time):
                c=run(payouts=[S(at=time)])['cases'][0]
                self.assertEqual(c['classification'],'observed_exact'); self.assertEqual(c['timing'],expected)

    def test_mismatch_is_not_complete(self):
        c=run(payouts=[S(amount='12.29')])['cases'][0]
        self.assertEqual((c['classification'],c['observed_delta'],c['timing']),('observed_amount_mismatch','-0.01','incomplete_or_mismatched'))

    def test_duplicate_payment_never_counts_amount(self):
        c=run([P(),P()], [S()])['cases'][0]
        self.assertEqual(c['classification'],'ambiguous_duplicate_payment'); self.assertIsNone(c['payment_amount']); self.assertEqual(c['payment_rows'],[1,2])

    def test_duplicate_global_payout_id(self):
        r=run([P(),P('b')],[S(),S(key='b')]); self.assertEqual(r['coverage']['duplicate_payout_rows'],2)
        self.assertTrue(all(c['classification']=='ambiguous_duplicate_payout' for c in r['cases']))

    def test_currency_and_invalid_temporal_order(self):
        for s,expected in [(S(currency='USD'),'currency_mismatch'),(S(at='2025-01-02T00:00:00Z'),'inconsistent_timestamps')]:
            with self.subTest(expected=expected):
                c=run(payouts=[s])['cases'][0]; self.assertEqual(c['classification'],expected); self.assertIsNone(c['observed_delta'])

    def test_empty_payout_observation_vs_assumed_complete(self):
        for assertion,expected in [(False,'coverage_unknown'),(True,'overdue_under_caller_coverage_assumption')]:
            with self.subTest(assertion=assertion):
                r=run(payouts=[],assert_complete_observation=assertion); c=r['cases'][0]
                self.assertEqual(c['classification'],'no_observed_payout'); self.assertIsNone(c['observed_payout_amount']); self.assertEqual(c['timing'],expected); self.assertFalse(r['certified'])

    def test_right_censored_and_exact_cutoff(self):
        c=run([P(at='2025-01-31T00:00:00Z')],[],observed_through='2025-02-03T00:00:00Z', assert_complete_observation=True)['cases'][0]
        self.assertEqual(c['timing'],'right_censored')

    def test_unmatched_is_observed_not_definitive_orphan(self):
        r=run([], [S()]); self.assertEqual(r['unmatched_payout_rows'],[1]); self.assertEqual(r['coverage']['unmatched_payout_count'],1)
        self.assertEqual(run([],[])['status'],'no_observed_rows')

    def test_input_cap(self):
        r=run([P(str(i)) for i in range(500)], []); self.assertEqual(r['coverage']['payment_rows'],500)
        with self.assertRaisesRegex(ValueError,'500 rows'): run([P(str(i)) for i in range(500)], [S()])

    def test_bad_amounts_refused(self):
        for amount in (1,1.1,True,None,'NaN','Infinity','1e3','-0.1','1,000','0.0000001','1000000000000.01',' 1'):
            with self.subTest(amount=amount):
                with self.assertRaises(ValueError): run([P(amount=amount)],[])

    def test_bad_window_and_times_refused(self):
        for options in [dict(window_end=START),dict(observed_through='2099-01-01T00:00:00Z'),dict(window_start='2025-01-01'),dict(window_start='2025-02-30T00:00:00Z')]:
            with self.subTest(options=options):
                with self.assertRaises(ValueError): run(**options)
        for timestamp in [END,'2024-12-30T00:00:00Z','2025-01-01T00:00:00+00:00','Infinity']:
            with self.subTest(timestamp=timestamp):
                with self.assertRaises(ValueError): run([P(at=timestamp)],[])
        with self.assertRaises(ValueError): run(payouts=[S(at=THROUGH)])

    def test_schema_and_confirmation_closed(self):
        for rows in [[P()|{'extra':'secret'}],[P(key=' forbidden ')],[P(currency='inr')],[P()|{'amount':None}]]:
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError): run(rows,[])
        for options in [dict(confirm_selected_feeds=False),dict(confirm_selected_feeds='true'),dict(assert_complete_observation=1)]:
            with self.subTest(options=options):
                with self.assertRaises(ValueError): run(**options)

    def test_no_raw_identifiers_or_nonfinite_results(self):
        result=run([P('PRIVATE-EXAMPLE')],[S('SENSITIVE-EXAMPLE','PRIVATE-EXAMPLE')]); output=json.dumps(result,allow_nan=False)
        self.assertNotIn('PRIVATE-EXAMPLE',output); self.assertNotIn('SENSITIVE-EXAMPLE',output)

    def test_input_permutation_preserves_amounts_and_decisions(self):
        p=[P('a','0.3'),P('b','10')]; s=[S('x','a','0.1'),S('y','a','0.2'),S('z','b','10')]
        left=run(p,s); right=run(p[::-1],s[::-1]); self.assertEqual(left['coverage']['classification_counts'],right['coverage']['classification_counts'])
        self.assertEqual(sorted(c['observed_delta'] for c in left['cases']),sorted(c['observed_delta'] for c in right['cases']))


if __name__ == '__main__': unittest.main()
