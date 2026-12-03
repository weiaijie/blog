from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

from observation_source_versions import version_series


class ObservationSourceVersionTests(unittest.TestCase):
    def test_archive_order_and_numeric_identity_preserve_each_response(self):
        key = ('2026-12-02','unitNavCny','510300')
        examples = [
            ('2026-12-03T08:25:04+08:00','4.1529','a'),
            ('2026-12-03T08:34:04+08:00','4.15290','b'),
            ('2026-12-03T19:40:04+08:00','4.15290','b'),
            ('2026-12-04T08:25:04+08:00','4.1528','c'),
        ]
        source = [(key,dict(archivedAt=clock,receivedAt=clock,value=value,responseSha256=digest,attempt=digest))
                  for clock,value,digest in reversed(examples)]
        prior, = version_series(source[1:])
        self.assertEqual(prior['valueChanges'],0)
        full, = version_series(source)
        self.assertEqual(full['valueChanges'],1)
        self.assertEqual([row['state'] for row in full['observations']],[
            'first_verified_value','same_value_different_response','same_response','value_changed'])
        self.assertEqual([row['value'] for row in full['observations']],[value for _,value,_ in examples])
        self.assertEqual([row['responseSha256'] for row in full['observations']],['a','b','b','c'])
