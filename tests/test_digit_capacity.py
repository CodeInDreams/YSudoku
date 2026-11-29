import unittest

from ysudoku.constraints import Cage, IRSupport, Quadruple
from ysudoku.constraints_ir import AllDifferent
from ysudoku.digit_capacity import digit_capacity_conflict, digit_distinct_scopes
from ysudoku.state import State, Unit


class DigitCapacityTest(unittest.TestCase):
    def test_combines_new_distinctness_clue_distinctness_and_candidate_domains(self):
        unit = Unit("row", 1, [4, 5, 6, 7])
        state = State(4, [unit])
        for cell in (0, 1, 4, 5, 7):
            state.dom[cell] = 0b1100
        state.dom[6] = 0b0011
        before = [(0, 1)]
        after = [(0, 1, 4)]
        scopes = [(0, 1, 5)]
        proof = digit_capacity_conflict(state, scopes, before, after)
        self.assertEqual((proof.sources, proof.hosts), ((0, 1), (7,)))
        self.assertEqual(proof.seen, (4, 5))
        self.assertEqual(proof.outside_domains, (6,))
        self.assertIsNone(digit_capacity_conflict(state, scopes, before, before))

    def test_symbolic_groups_of_one_to_four(self):
        for count in range(1, 5):
            with self.subTest(count=count):
                n = 5
                unit = Unit("row", 1, list(range(n, 2 * n)))
                state = State(n, [unit])
                sources = tuple(range(count))
                old_slots = unit.cells[:count]
                for i in (*sources, *old_slots):
                    state.dom[i] = 0b01111
                for cell in unit.cells[count:]:
                    state.dom[cell] = 0b10000
                before = [sources]
                after = [(*sources, old_slots[0])]
                proof = digit_capacity_conflict(state, [], before, after)
                self.assertEqual(proof.sources, sources)
                self.assertEqual(proof.hosts, tuple(old_slots[1:]))

    def test_only_complete_distinct_demands_create_scope(self):
        cells = [0, 1, 4, 5]
        self.assertEqual(digit_distinct_scopes([
            Quadruple(cells, [1, 2, 3, 4]),
            Quadruple(cells, [1, 2, 2, 4]),
            Quadruple(cells, [1, 2]),
        ]), [tuple(cells)])

    def test_supports_existing_distinct_cages_and_ir_scopes(self):
        cells = [0, 1, 5]
        self.assertEqual(digit_distinct_scopes([
            Cage(cells, 8), Cage(cells, 8, unique=False), IRSupport([AllDifferent(cells)]),
        ]), [cells, tuple(cells)])
