import unittest

from ysudoku.constraints import Quadruple, RegionCount
from ysudoku.narrate import build_step
from ysudoku.state import State, Unit
from ysudoku.techniques import peer_locked


class DigitDemandTest(unittest.TestCase):
    def test_quadruple_exposes_multiset(self):
        con = Quadruple([0, 1, 2, 3], [1, 9, 2, 9])
        self.assertEqual(con.digit_demands(), {1: 1, 9: 2, 2: 1})

    def test_lock_uses_only_hosts_and_works_with_another_provider(self):
        class RequiredDigit:
            def cells(self):
                return [0, 1, 4, 5]

            def digit_demands(self):
                return {3: 1}

        state = State(4, [])
        state.set_topology([], [(0, 1, 2)])
        rule = RequiredDigit()
        state.elim(4, 3)
        self.assertIsNone(peer_locked(state, [rule]))
        self.assertTrue(state.has(2, 3))

        state.elim(5, 3)
        step = build_step(0, peer_locked(state, [rule]), 4)
        self.assertEqual(step.visual["premise"], [0, 1])
        self.assertEqual(step.visual["focus"], [2])
        self.assertEqual(step.visual["groups"], [{"cells": [0, 1, 4, 5], "kind": "unit"}])
        self.assertEqual([(e.cell, e.value) for e in step.events], [(2, 3)])
        self.assertFalse(state.has(2, 3))
        self.assertTrue(state.has(3, 3))

    def test_lock_can_see_clue_hosts_by_row_and_partial_region(self):
        state = State(4, [Unit("row", 1, [4, 5, 6, 7])])
        rule = Quadruple([0, 1, 4, 5], [1])
        state.elim(0, 1)
        state.elim(5, 1)
        original = state.copy()
        state.set_topology(state.units, [(1, 6)])
        self.assertIsNone(peer_locked(original, [rule]))
        self.assertEqual(len(state.units), 1)
        step = build_step(0, peer_locked(state, [rule]), 4)
        self.assertEqual([(e.cell, e.value) for e in step.events], [(6, 1)])
        self.assertIn("R1C2（同区）、R2C1（同行）", step.detail)
        self.assertIn("R1C2 (same region), R2C1 (same row)", step.to_dict(4, "en")["detail"])

    def test_required_clue_with_one_host_can_still_lock_a_peer(self):
        state = State(4, [])
        state.set_topology([], [(0, 5)])
        state.elim(1, 3)
        events = peer_locked(state, [Quadruple([0, 1], [3])])
        self.assertEqual([(e.cell, e.value) for e in events], [(5, 3)])

    def test_repeat_demands_simplify_region_counts_within_scope(self):
        rule = RegionCount([0, 1, 4, 5], [1, 4])
        rule.simplify_with_digit_demands([0, 6], {3: 2})
        self.assertEqual(rule.region_counts(), [1, 4])
        rule.simplify_with_digit_demands([0, 5], {3: 2})
        self.assertEqual(rule.region_counts(), [4])
        self.assertEqual(rule.repeat_witness, (3, 2))


if __name__ == "__main__":
    unittest.main()
