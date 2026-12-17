import unittest

from app.services import state


class StateMachineTests(unittest.TestCase):
    def test_pipeline_order(self):
        self.assertEqual(state.next_stage(state.QUEUED), state.PREPROCESSING)
        self.assertEqual(state.next_stage(state.PREPROCESSING), state.GENERATING_AUDIO)
        self.assertEqual(state.next_stage(state.GENERATING_AUDIO), state.GENERATING_VIDEO)
        self.assertEqual(state.next_stage(state.GENERATING_VIDEO), state.MERGING)
        self.assertEqual(state.next_stage(state.MERGING), state.DONE)

    def test_cannot_skip_a_stage(self):
        with self.assertRaises(state.InvalidTransition):
            state.validate_transition(state.PREPROCESSING, state.MERGING)

    def test_failure_allowed_from_any_work_stage(self):
        for stage in state.WORK_STAGES:
            state.validate_transition(stage, state.FAILED)

    def test_terminal_states_cannot_change(self):
        with self.assertRaises(state.InvalidTransition):
            state.validate_transition(state.DONE, state.FAILED)
        with self.assertRaises(state.InvalidTransition):
            state.validate_transition(state.FAILED, state.PREPROCESSING)

    def test_done_has_no_next_stage(self):
        with self.assertRaises(state.InvalidTransition):
            state.next_stage(state.DONE)


if __name__ == "__main__":
    unittest.main()
