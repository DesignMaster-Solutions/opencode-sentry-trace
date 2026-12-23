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

    def test_exact_denials_are_per_turn_and_stop_on_any_intervening_step(self):
        from trace import denial_streaks

        def step(command, **overrides):
            state = dict(status="error", error="specified a rule", input=dict(command=command),
                         time=dict(start=3, end=5))
            state.update(overrides)
            return {}, [dict(type="tool", tool="bash", state=state)]

        a = step("x" * 601 + "a")
        b = step("x" * 601 + "b")
        mixed = ({}, a[1] + step("ok", status="completed")[1])
        steps = [a, a, b, mixed, a, ({}, []), a, step("ls", error="timeout"),
                 a, step("ls", time=dict(start=1)), a, a, a]
        self.assertEqual(list(denial_streaks(steps)), [1, 2, 1, 0, 1, 0, 1, 0, 1, 0, 1, 2, 3])
        self.assertEqual(list(denial_streaks([a])), [1])

    def test_trace_marks_one_sequence_and_resets_for_other_commands(self):
        from unittest.mock import MagicMock
        from trace import send
        sdk = MagicMock()
        msg = dict(modelID="fixture", providerID="fixture", time=dict(created=1, completed=5),
                   tokens=dict(input=1, output=0, reasoning=0, cache=dict(read=0, write=0)))
        steps = [(msg, [dict(type="tool", tool="bash", state=dict(
            status="error", error="specified a rule", input=dict(command=cmd),
            time=dict(start=3, end=5)))]) for cmd in ["a", "a", "a", "b"]]
        send(sdk, dict(steps=steps, agent="Builder", prompt=""), "test", "")
        tx = sdk.start_transaction.return_value
        self.assertEqual([v for (k, v), _ in tx.start_child.return_value.set_data.call_args_list
                          if k == "factory.denial_streak"], [1, 2, 3, 1])
        tx.set_data.assert_any_call("factory.max_denial_streak", 3)

    def test_published_streaks_keep_the_gap_in_turn_ten(self):
        import csv
        from pathlib import Path
        from audit import sequences
        with (Path(__file__).resolve().parents[1] / "data" / "streaks.csv").open() as f:
            rows = list(csv.DictReader(f))
        calls = [r for r in rows if r["run"] == "run5" and r["command_id"] == "4"]
        self.assertEqual(len({r["turn"] for r in calls}), 8)
        self.assertEqual([len(g) for g in sequences(calls)], [5, 1, 4, 5, 5, 5, 5, 5, 4])
        self.assertEqual(sum(int(r["input"]) for r in calls), 5299296)
        groups = list(sequences(rows))
        self.assertEqual(sum(len(g) >= 3 for g in groups), 19)
        self.assertEqual(sum(len(g) > 3 for g in groups), 18)
        self.assertEqual(sum(len(g[3:]) for g in groups), 32)
