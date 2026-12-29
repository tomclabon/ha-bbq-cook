import unittest

from custom_components.bbq_cook.core.engine import CookEngine, Settings


def engine(roles=("pit", "pit", "meat_1", "meat_1", "meat_2", "unused")):
    s = Settings.from_dict({"roles": list(roles)}, probe_count=6, meat_count=6)
    return CookEngine(s)


class Grouping(unittest.TestCase):
    def test_pit_mean_meat_min(self):
        e = engine()
        snap = e.step(0, [110.0, 114.0, 40.0, 35.0, 20.0, None])
        self.assertEqual(snap.pit_c, 112.0)
        self.assertEqual(snap.pit_probes, (1, 2))
        self.assertEqual(snap.meats[0].temperature_c, 35.0)
        self.assertEqual(snap.meats[0].probes, (3, 4))
        self.assertEqual(snap.meats[2].status, "no_probes")

    def test_unplugged_probe_dropped(self):
        snap = engine().step(0, [110.0, None, 40.0, None, None, None])
        self.assertEqual(snap.pit_c, 110.0)
        self.assertEqual(snap.meats[0].temperature_c, 40.0)

    def test_settings_roundtrip_and_validation(self):
        s = Settings.from_dict({"roles": ["pit", "meat_9"]}, probe_count=3, meat_count=2)
        self.assertEqual(s.roles, ["pit", "unused", "unused"])
        self.assertEqual(len(s.meats), 2)
        again = Settings.from_dict(s.to_dict(), 3, 2)
        self.assertEqual(again, s)


class Stages(unittest.TestCase):
    def test_cook_start_set_on_cooking(self):
        e = engine()
        e.set_stage(0, "cooking", 1000)
        self.assertEqual(e.settings.meats[0].cook_start, 1000)
        snap = e.step(1001, [110.0, 110.0, 40.0, 40.0, None, None])
        self.assertTrue(snap.cook_in_progress)
        self.assertEqual(snap.cook_start, 1000)
        e.set_stage(0, "resting", 2000)
        e.set_stage(0, "cooking", 3000)  # back in: keeps the original start
        self.assertEqual(e.settings.meats[0].cook_start, 1000)

    def test_new_session_after_long_silence(self):
        e = engine()
        e.set_stage(0, "cooking", 0)
        e.step(0, [110.0, 110.0, 40.0, 40.0, None, None])
        e.step(100, [None] * 6)
        e.step(100 + 3600, [20.0, 20.0, 5.0, 5.0, None, None])
        self.assertEqual(e.settings.meats[0].stage, "prepping")


class Alerts(unittest.TestCase):
    def test_meat_ready_and_ack_sets_resting(self):
        e = engine()
        e.set_stage(0, "cooking", 0)
        snap = e.step(10, [110.0, 110.0, 96.0, 96.0, None, None])
        self.assertIn("meat_1_ready", snap.alerts)
        self.assertEqual(snap.meats[0].status, "ready")
        e.acknowledge("meat_1_ready", 20)
        snap = e.step(30, [110.0, 110.0, 96.0, 96.0, None, None])
        self.assertNotIn("meat_1_ready", snap.alerts)
        self.assertEqual(snap.meats[0].status, "resting")

    def test_pit_low_needs_arming_and_delay(self):
        e = engine()
        e.set_stage(0, "cooking", 0)
        snap = e.step(0, [80.0, 80.0, 20.0, 20.0, None, None])
        self.assertEqual(snap.pit_status, "warming_up")
        self.assertNotIn("pit_low", snap.alerts)
        e.step(10, [110.0, 110.0, 20.0, 20.0, None, None])  # reaches temp: armed
        e.step(20, [100.0, 100.0, 20.0, 20.0, None, None])
        self.assertNotIn("pit_low", e.step(100, [100.0, 100.0, 20.0, 20.0, None, None]).alerts)
        self.assertIn("pit_low", e.step(150, [100.0, 100.0, 20.0, 20.0, None, None]).alerts)

    def test_snooze_and_ack(self):
        e = engine()
        e.set_stage(0, "cooking", 0)
        hot = [170.0, 170.0, 20.0, 20.0, None, None]
        self.assertNotIn("pit_high", e.step(0, hot).alerts)  # held for 60 s first
        self.assertIn("pit_high", e.step(100, hot).alerts)
        e.acknowledge("pit_high", 100, snooze_s=600)
        self.assertNotIn("pit_high", e.step(200, hot).alerts)
        self.assertIn("pit_high", e.step(800, hot).alerts)
        e.acknowledge("pit_high", 800)
        self.assertNotIn("pit_high", e.step(2000, hot).alerts)
        e.step(2010, [150.0, 150.0, 20.0, 20.0, None, None])  # resolved: latch clears
        self.assertNotIn("pit_high", e.step(2020, hot).alerts)  # delay restarts
        self.assertIn("pit_high", e.step(2090, hot).alerts)

    def test_notifications_off(self):
        e = engine()
        e.settings.notifications = False
        e.set_stage(0, "cooking", 0)
        self.assertEqual(e.step(10, [110.0, 110.0, 96.0, 96.0, None, None]).alerts, ())

    def test_probes_lost(self):
        e = engine()
        e.set_stage(0, "cooking", 0)
        e.step(0, [110.0, 110.0, 40.0, 40.0, None, None])
        e.step(10, [None] * 6)
        self.assertIn("probes_lost", e.step(200, [None] * 6, fresh=False).alerts)


if __name__ == "__main__":
    unittest.main()
