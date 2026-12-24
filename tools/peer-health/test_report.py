import unittest
from report import attached, scan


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

    def results(self):
        return dict(done=True, skipped=['left-out'], drives={
            'good': dict(state='passed', now=dict(health=True, temp=35)),
            'bad': dict(state='self-test did not start', now=dict(health=True, temp=51)),
            'worn': dict(state='FAILED: read failure', now=dict(health=False, temp=40, pending=8))})

    def test_a_drive_that_has_gone_is_not_counted(self):
        data = self.results()
        everything = {'good', 'bad', 'worn', 'left-out'}
        self.assertEqual(scan(data, False, everything), dict(skipped=1, test_errors=2, warnings=1))
        # The failed drive was pulled: one fewer error, and the rest stands.
        self.assertEqual(scan(data, False, everything - {'bad'}), dict(skipped=1, test_errors=1, warnings=1))
        # The drive left out of the scan was pulled too.
        self.assertEqual(scan(data, False, {'good', 'worn'}), dict(skipped=0, test_errors=1, warnings=1))
        # Nothing left that the scan complained of.
        self.assertEqual(scan(data, False, {'good', 'new-drive'}), dict(skipped=0, test_errors=0, warnings=0))

    def test_a_gone_drive_gives_no_temperature_and_is_not_being_tested(self):
        data = self.results()
        data['done'] = False
        data['drives']['bad']['state'] = 'running'
        self.assertEqual(scan(data, True, {'good', 'bad', 'worn', 'left-out'}),
                         dict(skipped=1, test_errors=1, warnings=1, drive_c=51, testing=1))
        self.assertEqual(scan(data, True, {'good', 'worn', 'left-out'}),
                         dict(skipped=1, test_errors=1, warnings=1, drive_c=40, testing=0))

    def test_not_knowing_what_is_attached_counts_everything(self):
        data = self.results()
        self.assertEqual(scan(data, False, None), dict(skipped=1, test_errors=2, warnings=1))
        self.assertEqual(scan(data, False), dict(skipped=1, test_errors=2, warnings=1))

    def test_attached(self):
        disks = [dict(name='sda', type='disk', serial='A1'), dict(name='sr0', type='rom', serial='R'),
                 dict(name='sdb', type='disk', serial='B2')]
        self.assertEqual(attached(disks), {'A1', 'B2'})
        # One disk that will not say its serial: nothing can be ruled out as gone.
        self.assertIsNone(attached(disks + [dict(name='sdc', type='disk', serial=None)]))
        self.assertIsNone(attached(disks + [dict(name='sdd', type='disk')]))
        self.assertEqual(attached([]), set())


if __name__ == '__main__':
    unittest.main()
