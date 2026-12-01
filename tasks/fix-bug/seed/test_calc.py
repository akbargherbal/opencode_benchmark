import unittest

from calc import add, mean


class TestAdd(unittest.TestCase):
    def test_adds_positive(self):
        self.assertEqual(add(2, 3), 5)

    def test_adds_negative(self):
        self.assertEqual(add(-4, 1), -3)


class TestMean(unittest.TestCase):
    def test_mean_of_numbers(self):
        self.assertEqual(mean([2, 4, 6]), 4)


if __name__ == "__main__":
    unittest.main()
