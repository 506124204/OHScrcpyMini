# Copyright 2026 Guanglin Liu (lam) <506124204@qq.com>
# SPDX-License-Identifier: Apache-2.0

"""坐标映射单元测试。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from client.ui.video_canvas import compute_render_rect, map_point_to_device


class CoordinateTest(unittest.TestCase):
    def test_letterbox_horizontal(self):
        # 画布 1000x500，图像 1280x720 -> 高度受限
        rect = compute_render_rect((1000, 500), (1280, 720))
        self.assertEqual(rect[2], 888)
        self.assertEqual(rect[3], 500)
        self.assertEqual(rect[0], 56)
        self.assertEqual(rect[1], 0)

    def test_letterbox_vertical(self):
        rect = compute_render_rect((400, 800), (1280, 720))
        self.assertEqual(rect[2], 400)
        self.assertEqual(rect[3], 225)
        self.assertEqual(rect[0], 0)
        self.assertEqual(rect[1], 287)

    def test_corner_mapping(self):
        rect = (0, 0, 1280, 720)
        self.assertEqual(map_point_to_device(0, 0, rect, (1280, 720)), (0, 0))
        self.assertEqual(map_point_to_device(640, 360, rect, (1280, 720)), (640, 360))
        self.assertEqual(map_point_to_device(1280, 720, rect, (1280, 720)), (1280, 720))

    def test_scaled_mapping(self):
        rect = (56, 0, 888, 500)
        point = map_point_to_device(56, 0, rect, (1280, 720))
        self.assertEqual(point, (0, 0))
        point = map_point_to_device(56 + 444, 250, rect, (1280, 720))
        self.assertEqual(point, (640, 360))

    def test_out_of_bounds(self):
        rect = (56, 0, 888, 500)
        self.assertIsNone(map_point_to_device(10, 100, rect, (1280, 720)))
        self.assertIsNone(map_point_to_device(1000, 100, rect, (1280, 720)))

    def test_empty_rect(self):
        self.assertEqual(compute_render_rect((0, 0), (1280, 720)), (0, 0, 0, 0))
        self.assertIsNone(map_point_to_device(0, 0, (0, 0, 0, 0), (1280, 720)))


if __name__ == "__main__":
    unittest.main()
