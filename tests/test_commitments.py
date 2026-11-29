import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hc2.commitments import (ALLOWED, LIVE, OPS, STATES, TERMINAL, IllegalOp, apply, replay,
                             validate_log, state_as_json)


def U(*texts):
    return [{'turn': i, 'speaker': None, 'text': t} for i, t in enumerate(texts)]


class FSMTests(unittest.TestCase):
    def test_conditional_detach_discharge(self):
        ops = [
            {'op': 'COMMIT', 'id': 'c1', 'turn': 0, 'debtor': 'Ana', 'creditor': 'team',
             'antecedent': 'dataset arrives', 'consequent': 'run experiment', 'deadline': 'Friday',
             'evidence': ['run the experiment']},
            {'op': 'REVISE', 'id': 'c1', 'turn': 1, 'field': 'deadline', 'value': 'Monday', 'evidence': ['Monday']},
            {'op': 'DETACH', 'id': 'c1', 'turn': 2, 'evidence': ['arrived']},
            {'op': 'DISCHARGE', 'id': 'c1', 'turn': 3, 'evidence': ['done']},
        ]
        self.assertEqual(replay(ops, 0)['c1'].state, 'conditional')
        s1 = replay(ops, 1)['c1']
        self.assertEqual((s1.state, s1.deadline, s1.history[0]['old']), ('conditional', 'Monday', 'Friday'))
        self.assertEqual(replay(ops, 2)['c1'].state, 'active')
        self.assertEqual(replay(ops)['c1'].state, 'discharged')

    def test_request_is_not_commitment_until_accept(self):
        ops = [{'op': 'REQUEST', 'id': 'c1', 'turn': 0, 'debtor': 'city manager', 'creditor': 'council',
                'consequent': 'execute documents', 'evidence': ['authorize']}]
        self.assertEqual(replay(ops)['c1'].state, 'requested')
        ops.append({'op': 'ACCEPT', 'id': 'c1', 'turn': 1, 'evidence': ['yes']})
        self.assertEqual(replay(ops)['c1'].state, 'active')

    def test_delegation_requires_acceptance(self):
        ops = [
            {'op': 'COMMIT', 'id': 'c1', 'turn': 0, 'debtor': 'Aisha', 'consequent': 'prepare slides', 'evidence': ['x']},
            {'op': 'DELEGATE', 'id': 'c2', 'replaces': 'c1', 'turn': 1, 'debtor': 'Ben', 'evidence': ['x']},
        ]
        st = replay(ops)
        self.assertEqual((st['c1'].state, st['c2'].state), ('active', 'requested'))
        ops.append({'op': 'ACCEPT', 'id': 'c2', 'turn': 2, 'evidence': ['x']})
        st = replay(ops)
        self.assertEqual((st['c1'].state, st['c2'].state, st['c2'].debtor), ('delegated', 'active', 'Ben'))

    def test_illegal_transitions_rejected(self):
        base = [{'op': 'COMMIT', 'id': 'c1', 'turn': 0, 'debtor': 'A', 'consequent': 'q', 'evidence': ['x']},
                {'op': 'CANCEL', 'id': 'c1', 'turn': 1, 'evidence': ['x']}]
        for bad in ('DISCHARGE', 'DETACH', 'ACCEPT', 'REVISE', 'CANCEL'):
            with self.assertRaises(IllegalOp):
                replay(base + [{'op': bad, 'id': 'c1', 'turn': 2, 'field': 'deadline', 'value': 'x', 'evidence': ['x']}])
        with self.assertRaises(IllegalOp):
            replay([{'op': 'DETACH', 'id': 'c9', 'turn': 0, 'evidence': ['x']}])
        with self.assertRaises(IllegalOp):
            replay(base[:1] + base[:1])  # duplicate id

    def test_lenient_mode_forces(self):
        ops = [{'op': 'COMMIT', 'id': 'c1', 'turn': 0, 'debtor': 'A', 'consequent': 'q', 'evidence': ['x']},
               {'op': 'CANCEL', 'id': 'c1', 'turn': 1, 'evidence': ['x']},
               {'op': 'DISCHARGE', 'id': 'c1', 'turn': 2, 'evidence': ['x']},
               {'op': 'BOGUS', 'id': 'c1', 'turn': 3}]
        self.assertEqual(replay(ops, strict=False)['c1'].state, 'discharged')

    def test_validate_log_quotes_and_order(self):
        utts = U('I will run the experiment if the data arrives.', 'The data arrived.')
        ops = [{'op': 'COMMIT', 'id': 'c1', 'turn': 0, 'debtor': 'S0', 'antecedent': 'data arrives',
                'consequent': 'run experiment', 'evidence': ['I will run the experiment']},
               {'op': 'DETACH', 'id': 'c1', 'turn': 1, 'evidence': ['not in text']},
               {'op': 'DETACH', 'id': 'c1', 'turn': 1, 'evidence': ['The data   arrived']}]
        store, errors = validate_log(ops, utts)
        self.assertEqual([e['index'] for e in errors], [1])
        self.assertEqual(store['c1'].state, 'active')

    def test_random_legal_logs_keep_invariants(self):
        """Property: random op streams, applied strictly with rejection, never leave S, terminals absorb."""
        rng = random.Random(848)
        for _ in range(300):
            store = {}
            for t in range(25):
                kind = rng.choice(OPS)
                ids = list(store) or ['c1']
                cid = rng.choice(ids + [f'c{len(store) + 1}'])
                op = {'op': kind, 'id': cid, 'turn': t, 'debtor': rng.choice(['A', 'B']), 'consequent': 'q',
                      'antecedent': rng.choice([None, 'p']), 'replaces': rng.choice(ids),
                      'field': rng.choice(['deadline', 'antecedent', 'debtor']), 'value': rng.choice(['x', 'y', None]),
                      'evidence': ['e']}
                before = {k: v.state for k, v in store.items()}
                try:
                    apply(store, op)
                except IllegalOp:
                    continue
                for k, st in before.items():
                    if st in TERMINAL:
                        self.assertEqual(store[k].state, st, 'terminal state must absorb')
            for rec in store.values():
                self.assertIn(rec.state, STATES)
            state_as_json(store)

    def test_transition_table_consistent(self):
        for op, states in ALLOWED.items():
            self.assertIn(op, OPS)
            self.assertTrue(states <= LIVE)


if __name__ == '__main__':
    unittest.main()
