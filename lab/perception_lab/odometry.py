"""Independent OpenCV visual odometry; no ARKit pose or LiDAR enters this code.

Shi-Tomasi chooses corners, pyramidal Lucas-Kanade follows them, RANSAC
rejects bad matches, and the essential matrix recovers relative rotation and
translation direction. Monocular translation has NO metric scale. Unit steps
are a teaching baseline, not a full SLAM system with triangulated map scale.
"""

import cv2
import numpy as np


class VisualOdometry:
    def __init__(self, K):
        self.K = np.asarray(K, float)
        self.previous = None
        self.pose = np.eye(4)

    def step(self, gray, excluded_box=None, K=None):
        previous_K = self.K.copy()
        if K is not None:
            self.K = np.asarray(K, float)
        if self.previous is None:
            self.previous = gray.copy()
            return self.pose.copy(), None
        mask = np.full(self.previous.shape, 255, np.uint8)
        if excluded_box is not None:
            # Estimate camera motion from the static room, not the moving book.
            h, w = mask.shape
            x, y, bw, bh = excluded_box
            cv2.rectangle(
                mask,
                (int(x * w), int(y * h)),
                (int((x + bw) * w), int((y + bh) * h)),
                0,
                -1,
            )
        a = cv2.goodFeaturesToTrack(self.previous, 1000, 0.01, 10, mask=mask)
        old = self.previous
        self.previous = gray.copy()
        if a is None or len(a) < 20:
            return self.pose.copy(), None
        b, ok, _ = cv2.calcOpticalFlowPyrLK(old, gray, a, None)
        back, ok2, _ = cv2.calcOpticalFlowPyrLK(gray, old, b, None)
        keep = (
            (ok.ravel() > 0)
            & (ok2.ravel() > 0)
            & (np.linalg.norm(a - back, axis=2).ravel() < 1.0)
        )
        a = a.reshape(-1, 2)[keep]
        b = b.reshape(-1, 2)[keep]
        if len(a) < 20:
            return self.pose.copy(), None
        # Per-frame intrinsics can change with autofocus; normalize each image separately.
        a = cv2.undistortPoints(a.reshape(-1, 1, 2), previous_K, None).reshape(-1, 2)
        b = cv2.undistortPoints(b.reshape(-1, 1, 2), self.K, None).reshape(-1, 2)
        E, mask = cv2.findEssentialMat(
            a, b, np.eye(3), method=cv2.RANSAC, prob=0.999, threshold=1.0 / self.K[0, 0]
        )
        if E is None or E.shape != (3, 3):
            return self.pose.copy(), None
        n, R, t, mask = cv2.recoverPose(E, a, b, np.eye(3), mask=mask)
        if n < 20:
            return self.pose.copy(), None
        # recoverPose gives current_from_previous; our trajectory is world_from_camera.
        delta = np.eye(4)
        delta[:3, :3] = R.T
        delta[:3, 3] = -R.T @ t[:, 0]
        self.pose = self.pose @ delta
        return self.pose.copy(), dict(rotation=R, direction=t[:, 0], inliers=int(n))
