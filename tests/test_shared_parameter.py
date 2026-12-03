import unittest

from ysudoku.constraints import PairRule
from ysudoku.model import parse_puzzle
from ysudoku.rules import Element, compile_spec
from ysudoku.shared_parameter import SharedParameter
from ysudoku.state import State


class SharedParameterTest(unittest.TestCase):
    def test_scopes_share_one_sum(self):
        spec = {"kind": "shared_parameter", "parameter": "S", "range": [3, 7],
                "groups": [{"cells": [0, 1], "cases": [{"relation": "eq"}]},
                           {"cells": [4, 5], "cases": [{"relation": "eq"}]}]}
        rule, _ = SharedParameter.from_spec(spec, {}, 4)
        st = State(4, [])
        st.place(0, 1)
        st.place(1, 2)
        self.assertTrue(rule.prune(st))
        self.assertEqual(st.dom[4:6], [0b11, 0b11])
        self.assertFalse(rule.check([1, 2, 0, 0, 1, 3] + [0] * 10))

    def test_marker_controls_order_and_named_case_is_required(self):
        raw = {"kind": "shared_parameter", "range": [3, 7], "required_case": "other",
               "groups": [{"elements": ["line:0", "line:1"], "origin": "marker", "distinct": True,
                           "cases": [{"name": "ordered", "when": ["ordered"], "relation": "ne"},
                                     {"name": "other", "when": ["not", ["ordered"]], "relation": "eq"}]}]}
        puzzle = parse_puzzle({"cells": [[{} for _ in range(4)] for _ in range(4)]})
        elements = [Element("line:0", "line", [0, 1]), Element("marker:0", "marker", [1]),
                    Element("line:1", "line", [2, 3]), Element("marker:1", "marker", [2])]
        rules = compile_spec(puzzle, elements, {"rules": [raw]})
        self.assertEqual(rules.errors, [])
        self.assertEqual(rules.resolved[0]["elements"], ["line:0", "line:1", "marker:0", "marker:1"])
        relation = rules.constraints[0]
        self.assertTrue(relation.check([3, 1, 4, 2] + [0] * 12))
        self.assertFalse(relation.check([3, 1, 2, 4] + [0] * 12))
        self.assertFalse(relation.check([1, 3, 4, 1] + [0] * 12))

    def test_parameter_probe_prunes_via_another_rule_and_isolated_state(self):
        raw = {"range": [3, 4], "groups": [
            {"cells": [0, 1], "distinct": True, "cases": [{"relation": "eq"}]},
            {"cells": [4, 5], "distinct": True, "cases": [{"relation": "eq"}]},
        ]}
        rule, _ = SharedParameter.from_spec(raw, {}, 4)
        dot = PairRule(0, 1, "kropki", lambda a, b: abs(a-b) == 1, "white dot")
        st = State(4, [])
        fork = st.copy()
        st.begin()
        result = rule.probe(st, [rule, dot])
        self.assertEqual(result.data["remaining"], [3])
        self.assertEqual(st.dom[4:6], [0b11, 0b11])
        self.assertEqual(fork.parameter_domains, {})
        st.rollback()
        self.assertEqual(st.parameter_domains, {})
