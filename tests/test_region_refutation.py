import json
from pathlib import Path
import unittest

from ysudoku.chaos_regions import RegionFragments, colours_are_close
from ysudoku.constraints import RegionCount
from ysudoku.pipeline import analyze
from ysudoku.region_refutation import refute_count
from ysudoku.state import State


class RegionRefutationTest(unittest.TestCase):
    def test_two_possible_region_counts_are_retained(self):
        board = RegionFragments(State(2, []))
        rule = RegionCount([0, 1], [1, 2])
        self.assertIsNone(refute_count(board, [rule]))
        self.assertEqual(rule.counts, [1, 2])
        self.assertEqual(board.snapshot()["colours"], [])

    def test_refutes_one_region_when_it_would_repeat_a_digit(self):
        state = State(3, [])
        state.place(0, 1)
        state.place(4, 1)
        rule = RegionCount([0, 4], [1, 2])
        board = RegionFragments(state)
        proof = refute_count(board, [rule])
        self.assertEqual((proof.index, proof.count), (0, 1))
        self.assertEqual(board.owner, list(range(9)))
        self.assertEqual(rule.counts, [1, 2])

    def test_tringle_reduces_only_proven_count_and_keeps_trial_colours_private(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures/tringle.json"
        raw = json.loads(fixture.read_text())
        expected = list(map(int, raw["metadata"].pop("solution")))
        published = []
        analysis = analyze(str(fixture), use_llm=False, chaos_time_limit=0.01,
                           load_puzzle=lambda _: raw, on_step=published.append)
        steps = analysis.result.steps
        self.assertEqual(published, steps)
        self.assertEqual(analysis.status, "solved")
        self.assertEqual(analysis.result.values, expected)
        self.assertEqual(len(analysis.chaos_regions), 9)
        cells = [27, 28, 36, 37]
        proof, = [s for s in steps if s.technique == "constraint_simplify"
                  and s.visual["focus"] == cells]
        self.assertEqual(proof.visual["focus"], cells)
        self.assertEqual(proof.visual["colours"], steps[proof.index-1].visual["colours"])
        self.assertIn("R3C3", proof.detail)
        self.assertIn("达不到 9 格", proof.detail)
        self.assertIn("只剩 1 区", proof.detail)
        self.assertFalse(proof.events)
        self.assertTrue(any(g["cells"] == cells for g in steps[proof.index+1].visual["colours"]))
        original = next(c for c in analysis.rules.constraints
                        if c.kind == "region_count" and c.cells() == cells)
        self.assertEqual(original.counts, [1, 4])
        growth = next(s for s in steps[proof.index+2:] if s.title == "区域边界反证")
        self.assertLessEqual(len(growth.detail.splitlines()), 7)
        self.assertIn("达不到 9 格", growth.detail)
        self.assertFalse(growth.events)
        english = analysis.to_json(lang="en")["steps"][growth.index]
        self.assertEqual(english["title"], "Region border refutation")
        self.assertIn("can reach at most", english["detail"])
        self.assertIn("needs 9", english["detail"])
        self.assertTrue(any({1, 2, 3, 4, 5, 10} <= set(g["cells"])
                            for s in steps[growth.index:] for g in s.visual["colours"]))
        self.assertFalse(any("shape_comparisons" in s.narration
                             and "shared_region_cases" not in s.narration for s in steps))

        lock = next(s for s in steps if any(e.reason.kind == "peer_locked" and
                                           e.cell == 19 and e.value == 9 for e in s.events))
        self.assertEqual(lock.visual["premise"], [27, 36])
        self.assertEqual(lock.visual["focus"], [19])
        self.assertIn("可用落点为 R4C1、R5C1", lock.detail)
        self.assertIn("R3C2 看得到所有落点", lock.detail)
        self.assertIn("possible positions at R4C1, R5C1", lock.to_dict(9, "en")["detail"])

        mixed_lock = next(s for s in steps if s.technique == "peer_locked" and s.visual["focus"] == [21]
                          and {e.value for e in s.events} == {1, 2})
        self.assertEqual(mixed_lock.visual["region_progress"]["complete"], 0)
        self.assertIn("R2C3（同区）、R3C2（同行）", mixed_lock.detail)
        self.assertTrue(any(
            0 < s.visual["region_progress"]["complete"] < 9
            and e.reason.kind == "hidden_single" and e.reason.data["unit_kind"] == "region"
            for s in steps for e in s.events
        ))

        white = next(s for s in steps if s.narration.get("cells") == [32, 33, 41, 42]
                     and s.narration.get("excluded_count") == 1)
        self.assertEqual(white.narration["remaining"], [4])
        self.assertEqual(white.visual["premise"], [7, 8])
        self.assertEqual(white.visual["conflicts"], [{"scope": list(range(9, 18)), "cells": [9]}])
        self.assertIn("R1C9 所在片区", white.detail)
        self.assertIn("R2C1 这 1 格可用，放不下 2 个数字", white.detail)
        self.assertFalse(white.events)
        english = white.to_dict(9, "en")["detail"]
        self.assertIn("Row 2", english)
        self.assertIn("Only R2C1", english)

        border = next(s for s in steps if s.narration.get("border_refutation") == [19, 45])
        self.assertTrue(any(27 in group["cells"] and 45 in group["cells"]
                            for group in border.visual["colours"]))
        self.assertIn("1 格空地（R6C1）", border.detail)
        self.assertIn("R3C3 所在区域最多能连到 4 格", border.detail)
        self.assertIn("one cell (R6C1)", border.to_dict(9, "en")["detail"])

        corner = next(s for s in steps if s.narration.get("ownership") == [72, 19])
        self.assertEqual(corner.visual["focus"], [54, 63, 72])
        self.assertEqual(len(corner.visual["premise"]), 9)
        self.assertTrue({32, 33, 41, 42} <= set(corner.visual["premise"]))
        yellow = next(group["cells"] for group in corner.visual["colours"] if 72 in group["cells"])
        self.assertEqual(yellow, [19, 27, 28, 36, 37, 45, 54, 63, 72])
        self.assertIn("至多复用另外 3 个已有片区", corner.detail)
        self.assertIn("新开的区只能从 R5C6、R5C7 起", corner.detail)
        self.assertIn("11 格空地", corner.to_dict(9)["proof_detail"])
        self.assertIn("region slots are accounted for", corner.to_dict(9, "en")["detail"])

        next_corner = next(s for s in steps[corner.index + 1:]
                           if s.narration.get("ownership") == [73, 20])
        self.assertEqual(next_corner.visual["focus"], [73])
        self.assertIn("R9C2 若归 R5C6", next_corner.detail)
        self.assertIn("剩下 5 条路线", next_corner.detail)
        self.assertIn("若路线经过 R8C2", next_corner.to_dict(9)["proof_detail"])
        self.assertIn("Every route through", next_corner.to_dict(9, "en")["detail"])
        self.assertTrue(any({20, 73, 74} <= set(g["cells"]) for g in steps[-1].visual["colours"]))

        bridge = next(s for s in steps if s.narration.get("bridge") == [46, 55, 64])
        self.assertEqual(bridge.visual["focus"], [46, 55, 64])
        self.assertIn("这条路线占了 3 格", bridge.detail)
        self.assertIn("R7C2 所在区域最多能连到 2 格", bridge.detail)
        self.assertIn("Every remaining route uses R6C2, R7C2, R8C2", bridge.to_dict(9, "en")["detail"])
        purple = next(g["cells"] for g in bridge.visual["colours"] if 20 in g["cells"])
        self.assertEqual(len(purple), 9)
        self.assertTrue({46, 55, 64, 73, 74} <= set(purple))

        colours = {cell: group["colour"] for group in white.visual["colours"] if group.get("region")
                   for cell in group["cells"]}
        for cell, colour in colours.items():
            neighbours = [cell + 9]
            if cell % 9 < 8:
                neighbours.append(cell + 1)
            for peer in neighbours:
                if peer in colours and colours[peer] != colour:
                    self.assertFalse(colours_are_close(colour, colours[peer]), (cell, peer))

        step = next(s for s in steps if s.visual["region_progress"]["complete"] == 9)
        fills = {cell: group["colour"] for group in step.visual["colours"] if group.get("region")
                 for cell in group["cells"]}
        for a, b in ((64, 65), (69, 70)):  # R8C2/C3 and R8C7/C8
            self.assertFalse(colours_are_close(fills[a], fills[b]), (a, b))
