import unittest
from report import scan


class ScanTest(unittest.TestCase):
    def test_coverage_and_expiry(self):
        data = dict(done=False, skipped=['excluded'], drives={
            'a': dict(state='running', now=dict(health=True, temp=42, pending=2)),
            'b': dict(state='self-test did not start', now=dict(health=True, temp=39))})
        self.assertEqual(scan(data, True), dict(testing=1, warnings=1, skipped=1, test_errors=1, drive_c=42))
        self.assertEqual(scan(data, False), dict(skipped=1))
        data['done'] = True
        data['drives']['a']['state'] = 'FAILED'
        self.assertEqual(scan(data, False), dict(warnings=1, skipped=1, test_errors=2))
