import unittest
import lab


class DisclosureTests(unittest.TestCase):
    def test_singleton(self):
        # 15 - 9 - 4 = 2
        raw, primary, extra = lab.compare([[2, 9, 4]], 4, 'Rows')
        self.assertEqual(primary['states'][0][0], 'inferred')
        self.assertEqual(extra['states'][0], ['primary', 'visible', 'extra'])
        self.assertEqual([r['risk'] for r in (raw, primary, extra)], [1, 1, 0])
        self.assertEqual(extra['utility'], 33.3)

    def test_cascade(self):
        # Resolving the second row unlocks the first column, then row one.
        primary = lab.compare([[1, 2], [3, 9]], 4, 'Both')[1]
        self.assertEqual(primary['inferred'], 3)

    def test_boundaries(self):
        results = lab.compare([[0, 1, 4, 5]], 5, 'None')
        self.assertEqual(results[0]['risk'], 2)
        self.assertEqual(results[1]['risk'], 0)
        self.assertEqual(results[2]['hidden'], 2)

    def test_default(self):
        result = lab.simulate('')
        self.assertEqual(result, lab.simulate('seed=42&scenario=Balanced&mode=Both&threshold=5'))
        self.assertEqual([(r['risk'], r['hidden']) for r in result['results']],
                         [(10, 0), (2, 10), (0, 13)])

    def test_scenarios(self):
        for name, limit in lab.SCENARIOS.items():
            for seed in range(30):
                table = lab.generate(name, seed)
                self.assertTrue(all(0 <= n <= limit for row in table for n in row))
                for mode in ('Rows', 'Columns', 'Both', 'None'):
                    raw, primary, extra = lab.compare(table, 5, mode)
                    self.assertLessEqual(primary['risk'], raw['risk'])
                    self.assertEqual(extra['risk'], 0)
                    self.assertLessEqual(extra['utility'], primary['utility'])

    def test_invalid_settings(self):
        for q in ['records=1', 'threshold=11', 'seed=-1', 'mode=unknown', 'scenario=x']:
            with self.assertRaises(ValueError):
                lab.simulate(q)
