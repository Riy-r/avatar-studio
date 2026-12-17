import tempfile
import unittest
from pathlib import Path

from app.db import store
from app.services import state

LEASE = 300


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "test.db"
        store.init_db(self.db)
        self.conn = store.connect(self.db)
        store.create_avatar(self.conn, "a1", "Test", ["avatars/a1/1.jpg"], 0.0)
        store.create_voice(self.conn, "v1", "Karim", "preset", None)
        store.create_job(self.conn, "j1", "a1", "v1", "مرحبا", now=1000.0)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_claim_moves_queued_job_to_first_work_stage(self):
        job = store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        self.assertEqual(job["status"], state.PREPROCESSING)
        self.assertEqual(job["claimed_by"], "w1")
        self.assertEqual(job["attempts"], 1)

    def test_active_lease_blocks_other_workers(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        self.assertIsNone(store.claim_next_job(self.conn, "w2", LEASE, now=1100.0))

    def test_expired_lease_is_reclaimed_at_same_stage(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        store.advance_job(
            self.conn, "j1", "w1", state.PREPROCESSING, state.GENERATING_AUDIO,
            {"reference_image": "jobs/j1/reference.jpg"}, 25, LEASE, now=1001.0,
        )
        job = store.claim_next_job(self.conn, "w2", LEASE, now=2000.0)
        self.assertEqual(job["claimed_by"], "w2")
        self.assertEqual(job["status"], state.GENERATING_AUDIO)
        self.assertIn("reference_image", job["artifacts"])

    def test_only_the_claiming_worker_can_advance(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        self.assertFalse(
            store.advance_job(self.conn, "j1", "w2", state.PREPROCESSING, state.GENERATING_AUDIO,
                              {}, 25, LEASE, now=1001.0)
        )
        self.assertTrue(
            store.advance_job(self.conn, "j1", "w1", state.PREPROCESSING, state.GENERATING_AUDIO,
                              {"reference_image": "jobs/j1/reference.jpg"}, 25, LEASE, now=1001.0)
        )

    def test_full_pipeline_ends_done_and_releases_the_job(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        steps = [
            (state.PREPROCESSING, state.GENERATING_AUDIO, {"reference_image": "jobs/j1/r.jpg"}),
            (state.GENERATING_AUDIO, state.GENERATING_VIDEO, {"audio": "jobs/j1/a.wav"}),
            (state.GENERATING_VIDEO, state.MERGING, {"lipsync_video": "jobs/j1/v.mp4"}),
            (state.MERGING, state.DONE, {"output": "jobs/j1/output.mp4"}),
        ]
        for current, target, artifacts in steps:
            self.assertTrue(store.advance_job(self.conn, "j1", "w1", current, target, artifacts, 0, LEASE, now=1001.0))
        job = store.get_job(self.conn, "j1")
        self.assertEqual(job["status"], state.DONE)
        self.assertIsNone(job["claimed_by"])
        self.assertEqual(job["artifacts"]["output"], "jobs/j1/output.mp4")

    def test_done_requires_output_artifact(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        store.advance_job(self.conn, "j1", "w1", state.PREPROCESSING, state.GENERATING_AUDIO, {}, 25, LEASE, now=1001.0)
        store.advance_job(self.conn, "j1", "w1", state.GENERATING_AUDIO, state.GENERATING_VIDEO, {}, 50, LEASE, now=1001.0)
        store.advance_job(self.conn, "j1", "w1", state.GENERATING_VIDEO, state.MERGING, {}, 90, LEASE, now=1001.0)
        with self.assertRaises(state.InvalidTransition):
            store.advance_job(self.conn, "j1", "w1", state.MERGING, state.DONE, {}, 100, LEASE, now=1001.0)

    def test_fail_then_retry_resumes_the_failed_stage(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        store.advance_job(self.conn, "j1", "w1", state.PREPROCESSING, state.GENERATING_AUDIO,
                          {"reference_image": "jobs/j1/r.jpg"}, 25, LEASE, now=1001.0)
        self.assertTrue(store.fail_job(self.conn, "j1", "w1", "piper crashed", now=1002.0))

        failed = store.get_job(self.conn, "j1")
        self.assertEqual(failed["status"], state.FAILED)
        self.assertEqual(failed["failed_stage"], state.GENERATING_AUDIO)

        self.assertTrue(store.retry_job(self.conn, "j1", now=1003.0))
        retried = store.claim_next_job(self.conn, "w2", LEASE, now=1004.0)
        self.assertEqual(retried["status"], state.GENERATING_AUDIO)
        self.assertIsNone(retried["error"])
        self.assertIn("reference_image", retried["artifacts"])

    def test_wrong_worker_cannot_fail_a_job(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        self.assertFalse(store.fail_job(self.conn, "j1", "w2", "x", now=1001.0))
        self.assertEqual(store.get_job(self.conn, "j1")["status"], state.PREPROCESSING)

    def test_renew_lease_only_for_owner(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        self.assertTrue(store.renew_lease(self.conn, "j1", "w1", LEASE, now=1100.0))
        self.assertFalse(store.renew_lease(self.conn, "j1", "w2", LEASE, now=1100.0))

    def test_invalid_transition_is_rejected_before_touching_db(self):
        store.claim_next_job(self.conn, "w1", LEASE, now=1000.0)
        with self.assertRaises(state.InvalidTransition):
            store.advance_job(self.conn, "j1", "w1", state.PREPROCESSING, state.MERGING, {}, 0, LEASE, now=1001.0)
        self.assertEqual(store.get_job(self.conn, "j1")["status"], state.PREPROCESSING)


if __name__ == "__main__":
    unittest.main()
