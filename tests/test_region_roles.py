import json
from pathlib import Path
import unittest

from ysudoku.chaos import check_chaos_solution
from ysudoku.chaos_regions import RegionFragments
from ysudoku.pipeline import analyze
from ysudoku.region_roles import RegionRoles, RolePropagation
from ysudoku.state import State


class RegionRolesTest(unittest.TestCase):
    def test_marked_adjacency_and_signed_neighbor_sum_use_generic_roles(self):
        board = RegionFragments(State(3, []))
        rule = RegionRoles.from_spec({
            "anchors": {"A": [0, 1], "B": [3, 4], "C": [6, 7]},
            "roles": [
                {"name": "entry", "region": "A", "degree": 1, "cells": [0, 1]},
                {"name": "exit", "region": "B", "degree": 1, "cells": [3, 4]},
            ],
            "links": [["entry", "exit"]],
            "marked": [[0, 3]],
            "terms": [
                {"role": "entry", "at": "neighbor", "weight": -1},
                {"role": "exit", "at": "cell", "weight": 1},
            ],
            "total": 1,
        }, {}, 3)
        propagation = RolePropagation(rule, board)
        propagation.establish()
        self.assertTrue(board.blocked(board.owner[0], board.owner[3]))
        board.state.elim(1, 2)
        options, bindings, sums = propagation.propagate()
        self.assertEqual(bindings, [[("entry", "exit", 0, 3)]])
        self.assertEqual(options["entry"][0].inside, (1,))
        self.assertEqual(sums[rule.terms[0]][0], 0b001)
        self.assertEqual(sums[rule.terms[1]][0], 0b010)

    def test_back_nine_solves_from_original_rules_without_answer(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures/back-nine.json"
        raw = json.loads(fixture.read_text())
        self.assertNotIn("solution", raw["metadata"])
        # Opening an older saved entry can reuse this heuristic spec.
        old_spec = {"notes": "heuristic", "rules": [
            {"kind": "kropki", "elements": ["dot:0"], "variant": "white"},
            {"kind": "between", "elements": ["line:3"]},
        ]}
        a = analyze(str(fixture), use_llm=False, spec_override=old_spec, load_puzzle=lambda _: raw)
        self.assertEqual(a.status, "solved")
        self.assertEqual(len(a.chaos_regions), 9)
        self.assertEqual("".join(map(str, a.result.values)),
                         "217634598548279631985741326461593287734958162653827419192365874829416753376182945")
        self.assertNotIn("between", {constraint.kind for constraint in a.rules.constraints})
        self.assertIn({"kind": "kropki", "a": 10, "b": 19, "variant": "black"},
                      [constraint.to_dict() for constraint in a.rules.constraints])
        edge = a.result.steps[1]
        self.assertEqual(edge.visual["focus"], [10, 19])
        self.assertIn("只有 2 格", edge.detail)
        self.assertIn("cutting it off at two cells", edge.to_dict(9, "en")["detail"])
        self.assertTrue(any(ev.reason.kind == "region_role_sum" for step in a.result.steps for ev in step.events))
        self.assertFalse(any(step.branch for step in a.result.steps))

        rule = next(c for c in a.rules.constraints if isinstance(c, RegionRoles))
        region_of = {c: i for i, group in enumerate(a.chaos_regions) for c in group}
        self.assertTrue(rule.check_regions(a.result.values, region_of))
        rule.total = -1
        self.assertEqual(check_chaos_solution(a.puzzle, a.rules.constraints, a.result.values, a.chaos_regions),
                         ["无法验证：区域锚点与端点"])
