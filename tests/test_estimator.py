import math
import random
import unittest

from custom_components.bbq_cook.core.estimator import MeatEstimator, PitMonitor


def newton(t, start=5.0, pit=110.0, k=1 / 5400):
    return pit - (pit - start) * math.exp(-k * t)


class Estimator(unittest.TestCase):
    def run_cook(self, seconds, pit=110.0, k=1 / 5400, noise=0.1, target=95.0, step=5):
        rng = random.Random(1)
        e = MeatEstimator()
        for t in range(0, seconds, step):
            e.update(t, round(newton(t, pit=pit, k=k) + rng.gauss(0, noise), 1), pit)
        return e, e.estimate(seconds - step, target, pit)

    def test_estimating_at_first(self):
        _, est = self.run_cook(300)
        self.assertEqual(est.trend, "estimating")
        self.assertIsNone(est.eta_seconds)

    def test_eta_close_to_truth_after_an_hour(self):
        k, pit, target = 1 / 5400, 110.0, 95.0
        e, est = self.run_cook(3600, pit=pit, k=k, target=target)
        true_done = -math.log((pit - target) / (pit - 5.0)) / k
        true_eta = true_done - (3600 - 5)
        self.assertEqual(est.trend, "cooking")
        self.assertLess(abs(est.eta_seconds - true_eta) / true_eta, 0.1)
        self.assertGreater(est.rate_per_hour, 0)

    def test_wont_reach_when_pit_below_target(self):
        _, est = self.run_cook(3600, pit=90.0, target=95.0)
        self.assertEqual(est.trend, "wont_reach")

    def test_stall_detected(self):
        e = MeatEstimator()
        pit, k = 120.0, 1 / 4000
        t, temp = 0, 5.0
        while temp < 65:  # normal heating up to the stall
            temp = newton(t, pit=pit, k=k)
            e.update(t, temp, pit)
            t += 5
        for i in range(0, 5400, 5):  # 90 minutes creeping up 1 C/h
            e.update(t + i, temp + i / 3600, pit)
        self.assertEqual(e.estimate(t + 5400, 95.0, pit).trend, "stalled")

    def test_forecast_ends_near_target(self):
        _, est = self.run_cook(3600)
        points = MeatEstimator.forecast(3595, 110.0, est)
        self.assertGreater(len(points), 2)
        self.assertGreaterEqual(points[-1][1], 94.0)

    def test_lid_open(self):
        m = PitMonitor()
        for t in range(0, 60, 5):
            m.update(t, 110.0)
        self.assertFalse(m.lid_open(60))
        m.update(65, 95.0)
        self.assertTrue(m.lid_open(70))
        self.assertFalse(m.lid_open(65 + 301))


if __name__ == "__main__":
    unittest.main()
