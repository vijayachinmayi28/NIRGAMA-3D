"""Small, dependency-free 2D geometry helpers (all coordinates in metres)."""
from __future__ import annotations

import math

Point = tuple[float, float]
EPS = 1e-9


def polygon_area(poly: list[Point]) -> float:
    """Signed area (shoelace). Positive = counter-clockwise."""
    s = 0.0
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def polygon_centroid(poly: list[Point]) -> Point:
    a = polygon_area(poly)
    if abs(a) < EPS:
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    cx = cy = 0.0
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        cross = x1 * y2 - x2 * y1
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    return (cx / (6 * a), cy / (6 * a))


def point_segment_distance(p: Point, a: Point, b: Point) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    seg_len2 = dx * dx + dy * dy
    if seg_len2 < EPS:
        return math.hypot(p[0] - ax, p[1] - ay)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / seg_len2))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def boundary_distance(p: Point, poly: list[Point]) -> float:
    """Shortest distance from p to the polygon outline."""
    return min(
        point_segment_distance(p, poly[i], poly[(i + 1) % len(poly)])
        for i in range(len(poly))
    )


def point_in_polygon(p: Point, poly: list[Point], tol: float = 1e-9) -> bool:
    """True if p is inside the polygon or within `tol` of its boundary."""
    if boundary_distance(p, poly) <= tol:
        return True
    x, y = p
    inside = False
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _orient(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a: Point, b: Point, c: Point) -> bool:
    """c is collinear with ab; is it within the segment's bounding box?"""
    return (min(a[0], b[0]) - EPS <= c[0] <= max(a[0], b[0]) + EPS
            and min(a[1], b[1]) - EPS <= c[1] <= max(a[1], b[1]) + EPS)


def segments_intersect(p1: Point, p2: Point, p3: Point, p4: Point) -> bool:
    """Inclusive segment intersection (touching counts)."""
    d1, d2 = _orient(p3, p4, p1), _orient(p3, p4, p2)
    d3, d4 = _orient(p1, p2, p3), _orient(p1, p2, p4)
    if ((d1 > EPS and d2 < -EPS) or (d1 < -EPS and d2 > EPS)) and \
       ((d3 > EPS and d4 < -EPS) or (d3 < -EPS and d4 > EPS)):
        return True
    return ((abs(d1) <= EPS and _on_segment(p3, p4, p1))
            or (abs(d2) <= EPS and _on_segment(p3, p4, p2))
            or (abs(d3) <= EPS and _on_segment(p1, p2, p3))
            or (abs(d4) <= EPS and _on_segment(p1, p2, p4)))


def polygon_self_intersects(poly: list[Point]) -> bool:
    """True if any two non-adjacent edges touch or cross."""
    n = len(poly)
    for i in range(n):
        a1, a2 = poly[i], poly[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue  # adjacent edges share a vertex by definition
            if segments_intersect(a1, a2, poly[j], poly[(j + 1) % n]):
                return True
    return False
