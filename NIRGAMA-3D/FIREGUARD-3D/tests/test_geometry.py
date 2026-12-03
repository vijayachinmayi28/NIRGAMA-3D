import unittest

from engine.building.geometry import (
    boundary_distance, point_in_polygon, polygon_area, polygon_centroid,
    polygon_self_intersects, segments_intersect,
)

SQUARE = [(0, 0), (4, 0), (4, 4), (0, 4)]


class GeometryTests(unittest.TestCase):
    def test_area_sign_and_value(self):
        self.assertAlmostEqual(polygon_area(SQUARE), 16.0)
        self.assertAlmostEqual(polygon_area(SQUARE[::-1]), -16.0)

    def test_centroid(self):
        self.assertEqual(polygon_centroid(SQUARE), (2.0, 2.0))

    def test_point_in_polygon(self):
        self.assertTrue(point_in_polygon((2, 2), SQUARE))
        self.assertTrue(point_in_polygon((0, 2), SQUARE))      # on the wall
        self.assertFalse(point_in_polygon((5, 2), SQUARE))
        self.assertTrue(point_in_polygon((4.1, 2), SQUARE, tol=0.15))

    def test_boundary_distance(self):
        self.assertAlmostEqual(boundary_distance((2, 2), SQUARE), 2.0)
        self.assertAlmostEqual(boundary_distance((6, 2), SQUARE), 2.0)

    def test_segment_intersection(self):
        self.assertTrue(segments_intersect((0, 0), (2, 2), (0, 2), (2, 0)))
        self.assertFalse(segments_intersect((0, 0), (1, 0), (0, 1), (1, 1)))
        self.assertTrue(segments_intersect((0, 0), (2, 0), (1, 0), (3, 0)))  # collinear overlap

    def test_self_intersection(self):
        self.assertFalse(polygon_self_intersects(SQUARE))
        self.assertTrue(polygon_self_intersects([(0, 0), (4, 4), (4, 0), (0, 4)]))  # bow-tie


if __name__ == "__main__":
    unittest.main()
