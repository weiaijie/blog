from datetime import datetime
from pathlib import Path
from subprocess import TimeoutExpired
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))

from readback_clock import check_readback_clock, readback_time


class ReadbackClockTests(unittest.TestCase):
    def test_uses_synchronized_ubuntu_sample_despite_local_skew(self):
        sample = '2026-12-09T17:57:47.208430+00:00'
        local = datetime.fromisoformat('2026-12-09T17:57:05.000000+00:00')
        with (patch('readback_clock.check_output',return_value='yes\n'+sample+'\n') as ssh,
              patch('readback_clock.datetime') as clock,
              patch('readback_clock.monotonic_ns',side_effect=[1_000_000_000,1_200_000_000])):
            clock.now.return_value = local
            proof = readback_time('ubuntu-server')
        self.assertEqual(proof['verifiedAt'],sample)
        self.assertEqual(proof['verificationClock']['requestStartedAt'],local.isoformat())
        self.assertEqual(proof['verificationClock']['roundTripMs'],200)
        self.assertIn('BatchMode=yes',ssh.call_args.args[0])
        self.assertEqual(ssh.call_args.kwargs['timeout'],12)
        check_readback_clock({'verifiedAt':sample})
        with self.assertRaisesRegex(ValueError,'does not match'):
            check_readback_clock(dict(proof,verifiedAt=local.isoformat()))

    def test_does_not_emit_a_fallback_on_invalid_or_unreachable_remote_clock(self):
        outputs = (
            'no\n2026-12-09T17:57:47.208430+00:00\n',
            'yes\n2026-12-09T17:57:47.208430\n',
            'yes\n2026-12-09T17:57:47,208430+00:00\n',
        )
        for output in outputs:
            with self.subTest(output=output), patch('readback_clock.check_output',return_value=output):
                with self.assertRaisesRegex(ValueError,'NTP-synchronized UTC sample'):
                    readback_time('ubuntu-server')
        with patch('readback_clock.check_output',side_effect=TimeoutExpired(['ssh'],12)):
            with self.assertRaisesRegex(ValueError,'Unable to read'):
                readback_time('ubuntu-server')
        with self.assertRaisesRegex(ValueError,'SSH alias'):
            readback_time('-ProxyCommand')


if __name__ == '__main__':
    unittest.main()
