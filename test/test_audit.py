import unittest
from audit import measure


class AuditTest(unittest.TestCase):
    def test_one_request_with_two_denials_and_mixed_request(self):
        msg = dict(tokens=dict(input=5, output=1, reasoning=0, cache=dict(read=90, write=5)),
                   time=dict(created=10, completed=100))
        denied = dict(type="tool", state=dict(status="error", error="specified a rule",
                                              time=dict(start=50, end=60)))
        ok = dict(type="tool", state=dict(status="completed", time=dict(start=30, end=40)))
        self.assertEqual(measure(msg, [denied, denied]), (True, 100, 90, 40))
        self.assertEqual(measure(msg, [denied, ok]), (False, 100, 90, 20))
        self.assertEqual(measure(msg, []), (False, 100, 90, 90))
