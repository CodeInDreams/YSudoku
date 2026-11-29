import unittest

from ysudoku.chaos_regions import RegionFragments
from ysudoku.region_ownership import region_ownership
from ysudoku.state import State


class RegionOwnershipTest(unittest.TestCase):
    def test_only_a_full_region_quota_excludes_a_new_region(self):
        board = RegionFragments(State(3, []))
        board.merge(0, 1)
        board.merge(0, 2)
        board.merge(3, 4)
        self.assertIsNone(region_ownership(board, []))

        board.merge(5, 8)
        board.apart(3, 5)
        proof = region_ownership(board, [])
        self.assertEqual((proof.target, proof.owner), (6, 3))
        self.assertEqual(proof.anchors, (0, 3, 5))
        self.assertEqual(board.groups[3], {3, 4})
