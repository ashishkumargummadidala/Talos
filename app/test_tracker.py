"""Run: python test_tracker.py   (the mirror drawing only; the camera itself needs real hardware)"""
import cv2
import numpy as np

import tracker

rgb = np.zeros((240, 320, 3), np.uint8)
hand = [(0.5 + 0.01 * i, 0.5 + 0.005 * i) for i in range(21)]
eye = [[(0.3 + 0.02 * i, 0.3) for i in range(6)], [(0.6 + 0.02 * i, 0.3) for i in range(6)]]
a = tracker.draw_preview(cv2, rgb, [hand], eye, 0.30, 0.30)
b = tracker.draw_preview(cv2, rgb, [], eye, 0.10, 0.30)  # eyes shut: drawn differently
assert a.shape == rgb.shape and a.any() and not rgb.any(), "returns a new picture, input untouched"
assert (a != b).any()
assert tracker.draw_preview(cv2, rgb, [], [], None, 0.0).any()  # nothing seen: still draws the status text
print("all tracker drawing tests passed")
