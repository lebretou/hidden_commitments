import collections
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hc2.commitments import IllegalOp, replay
from hc2 import qa_hypo as H


def U(n):
    return [{'turn': i, 'speaker': 'S1', 'text': f'utterance {i}'} for i in range(n)]


def C(i, turn, ante, q, op='COMMIT', debtor='S1'):
    return {'op': op, 'id': f'c{i}', 'turn': turn, 'debtor': debtor, 'creditor': 'team', 'antecedent': ante,
            'consequent': q, 'evidence': ['x']}


class FSMAssumptions(unittest.TestCase):
    """The behaviour of hc2/commitments.py that the generator relies on (D-042)."""

    def test_detach_expire_on_conditional(self):
        ops = [C(1, 0, 'the grant comes through', 'order supplies')]
        self.assertEqual(H.hypothetical_state(ops, 0, 'c1', 'c1', 'holds'), ('conditional', 'active', True))
        self.assertEqual(H.hypothetical_state(ops, 0, 'c1', 'c1', 'fails'), ('conditional', 'expired', True))

    def test_premise_on_request_creates_no_commitment(self):
        ops = [C(1, 0, 'the grant comes through', 'order supplies', op='REQUEST')]
        with self.assertRaises(IllegalOp):  # DETACH is not defined on `requested`
            replay(ops + [{'op': 'DETACH', 'id': 'c1', 'turn': 0, 'evidence': ['x']}])
        self.assertEqual(H.hypothetical_state(ops, 0, 'c1', 'c1', 'holds'), ('requested', 'requested', False))
        self.assertEqual(H.option_for('requested', 'requested'), H.NO_ONE)
        # EXPIRE is not defined on `requested` either
        self.assertEqual(H.hypothetical_state(ops, 0, 'c1', 'c1', 'fails'), ('requested', 'requested', False))

    def test_premise_on_offer(self):
        ops = [C(1, 0, 'the grant comes through', 'order supplies', op='OFFER')]
        self.assertEqual(H.hypothetical_state(ops, 0, 'c1', 'c1', 'holds'), ('offered', 'offered', False))
        # EXPIRE IS defined on `offered` and yields `expired`; this is why offers/requests only get 'holds' (D-042)
        self.assertEqual(H.hypothetical_state(ops, 0, 'c1', 'c1', 'fails'), ('offered', 'expired', True))

    def test_control_leaves_target_unchanged(self):
        ops = [C(1, 0, 'the grant comes through', 'order supplies'), C(2, 1, 'QA passes the regression suite', 'ship the fix')]
        for kind in ('holds', 'fails'):
            before, after, legal = H.hypothetical_state(ops, 1, 'c1', 'c2', kind)
            self.assertTrue(legal)
            self.assertEqual(H.option_for(before, after), H.NOTHING)

    def test_hypothetical_op_ignores_future_ops(self):
        ops = [C(1, 0, 'the grant comes through', 'order supplies'),
               {'op': 'EXPIRE', 'id': 'c1', 'turn': 5, 'evidence': ['x']}]
        self.assertEqual(H.hypothetical_state(ops, 2, 'c1', 'c1', 'holds'), ('conditional', 'active', True))

    def test_option_mapping(self):
        self.assertEqual(H.option_for('conditional', 'active'), H.YES)
        self.assertEqual(H.option_for('conditional', 'expired'), H.NO)
        self.assertEqual(H.option_for('conditional', 'conditional'), H.NOTHING)
        self.assertEqual(H.option_for('offered', 'offered'), H.NO_ONE)
        with self.assertRaises(ValueError):
            H.option_for('active', 'active')


class Wording(unittest.TestCase):
    def test_premise_text(self):
        self.assertEqual(H.premise_text('if council approves the lease'), 'council approves the lease')
        self.assertEqual(H.premise_text('once entitlements are received'), 'entitlements are received')
        self.assertEqual(H.premise_text('the grant comes through'), 'the grant comes through')
        self.assertIsNone(H.premise_text('unless it rains'))
        self.assertIsNone(H.premise_text('depending on delivery'))
        self.assertIsNone(H.premise_text(None))
        self.assertIsNone(H.premise_text('if I feel strongly'))
        self.assertIsNone(H.premise_text('if we get the grant'))
        self.assertEqual(H.premise_text('if Iowa approves'), 'Iowa approves')

    def test_related(self):
        self.assertTrue(H.related('if council approves the item', 'the motion passes', 0.2))
        self.assertFalse(H.related('if council approves the item', 'the motion passes', 0.2, approval_rule=False))
        self.assertTrue(H.related('the grant comes through', 'once the grant comes through', 0.2, False))
        self.assertFalse(H.related('the grant comes through', 'QA passes the regression suite', 0.2, False))


class Generator(unittest.TestCase):
    def conv(self):
        ops = [C(1, 0, 'the grant comes through', 'order the science-fair supplies', debtor='S1'),
               C(2, 1, 'the PTA vote passes', 'contact the bus company', debtor='S2'),
               C(3, 2, 'the fundraiser hits its goal', 'update the newsletter', op='REQUEST', debtor='S3'),
               C(4, 3, 'the district confirms the date', 'prepare the welcome packets', debtor='S1'),
               {'op': 'DETACH', 'id': 'c4', 'turn': 6, 'evidence': ['x']},
               C(5, 7, 'the district confirms the date', 'fix the spreadsheet', debtor='S2'),
               C(6, 8, 'enough parents volunteer', 'set up the website', debtor='S1')]
        parts = [{'speaker': 'S1', 'name_or_role': 'Ana'}, {'speaker': 'S2', 'name_or_role': 'Ben'}]
        return {'id': 'synT', 'domain': 'synthetic', 'utterances': U(10)}, ops, parts

    def test_items(self):
        conv, ops, parts = self.conv()
        qs, skips = H.generate(conv, ops, parts, [3, 9])
        self.assertTrue(qs)
        for q in qs:
            self.assertEqual(q['type'], 'hypothetical')
            self.assertEqual(set(q['options'].values()), set(H.OPTIONS))
            # gold is recomputed from the ops, independently of what the generator stored
            before, after, _ = H.hypothetical_state(ops, q['checkpoint'], q['record_id'], q['premise_record_id'], q['premise_polarity'])
            self.assertEqual(q['options'][q['answer']], H.option_for(before, after))
            if q['premise_kind'] == 'control':
                self.assertNotEqual(q['premise_record_id'], q['record_id'])
                self.assertEqual(q['options'][q['answer']], H.NOTHING)
            else:
                self.assertEqual(q['premise_record_id'], q['record_id'])
                self.assertEqual(q['premise_kind'], q['premise_polarity'])
            st = replay(ops, q['checkpoint'])
            self.assertIn(st[q['record_id']].state, H.UNRESOLVED)
            self.assertIn(st[q['premise_record_id']].state, H.UNRESOLVED)
            self.assertIn(H.premise_text(q['premise_antecedent']), q['text'])
        # every conditional main has exactly one control with the same polarity at the same checkpoint
        mains = [(q['checkpoint'], q['record_id'], q['premise_polarity']) for q in qs if q['premise_kind'] != 'control'
                 and q['state_before'] == 'conditional']
        ctrls = [(q['checkpoint'], q['record_id'], q['premise_polarity']) for q in qs if q['premise_kind'] == 'control']
        self.assertEqual(collections.Counter(mains), collections.Counter(ctrls))
        # the request gets a 'holds' item answered "no one has committed", and no control
        req = [q for q in qs if q['record_id'] == 'c3']
        self.assertTrue(req and all(q['premise_kind'] == 'holds' and q['options'][q['answer']] == H.NO_ONE for q in req))
        # c5's condition was already met for c4 at turn 6: no premise about it at t=9
        self.assertFalse([q for q in qs if q['checkpoint'] == 9 and 'district confirms' in q['text']])
        self.assertGreater(skips['premise_may_contradict_settled'], 0)
        self.assertEqual(len({q['id'] for q in qs}), len(qs))

    def test_deterministic(self):
        conv, ops, parts = self.conv()
        self.assertEqual(H.generate(conv, ops, parts, [3, 9]), H.generate(conv, ops, parts, [3, 9]))

    def test_positions_and_polarity_balanced(self):
        qs = []
        for i in range(30):
            conv, ops, parts = self.conv(); conv = dict(conv, id=f'synT{i}')
            qs += H.generate(conv, ops, parts, [3, 9])[0]
        pos = collections.Counter(q['answer'] for q in qs)
        self.assertLessEqual(max(pos.values()) - min(pos.values()), len(qs) * 0.1 + 2)
        pol = collections.Counter(q['premise_polarity'] for q in qs if q['premise_kind'] == 'control')
        self.assertLessEqual(abs(pol['holds'] - pol['fails']), len(qs) * 0.1 + 2)


class FrozenFiles(unittest.TestCase):
    """The committed question files must be exactly what the generator produces (if they exist)."""

    def test_files_match_generator(self):
        import json, os
        os.environ['HC2_OFFLINE'] = '1'   # real-tier controls replay the cached judge calls; a cache miss fails the test
        for tier in H.TIERS:
            f = H.REPO / 'data_v2' / 'qa_hypo' / f'{tier}.json'
            if not f.exists():
                continue
            self.assertEqual(json.loads(f.read_text()), H.build(tier)[0], tier)


if __name__ == '__main__':
    unittest.main()
