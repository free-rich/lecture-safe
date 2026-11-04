import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spill


class SpillPaths(unittest.TestCase):
    def test_alternates_mirror_structure_and_skip_own_drive(self):
        got = [str(p) for p in spill.alternates('F:\\강의보관\\부동산\\강의')]
        self.assertEqual([g.replace('/', '\\') for g in got], ['H:\\강의보관\\부동산\\강의', 'J:\\강의보관\\부동산\\강의'])
        self.assertEqual(len(spill.alternates('H:\\강의보관\\X')), 1)
        self.assertEqual(spill.alternates('/tmp/out'), [])

    def test_most_free_space_first_and_missing_drive_dropped(self):
        free = {'H': 10, 'J': 50, 'K': None}
        with patch('spill.free_bytes', side_effect=lambda p: free[str(p)[0]]):
            got = spill.by_free_space([Path('H:/a'), Path('J:/a'), Path('K:/a')])
        self.assertEqual([str(p)[0] for p in got], ['J', 'H'])


if __name__ == '__main__':
    unittest.main()
