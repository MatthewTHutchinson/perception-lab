#!/usr/bin/env python3
"""Convert upstream ORB EuRoC nanosecond trajectory timestamps to TUM seconds.

This changes units only. Camera/body extrinsics must still match the reference.
Never assume file names tell you which coordinate frame was exported.
"""

import argparse
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("source")
p.add_argument("destination")
a = p.parse_args()
x = np.atleast_2d(np.loadtxt(a.source))
if x.shape[1] != 8:
    raise SystemExit("Expected timestamp, position xyz, quaternion xyzw")
x[:, 0] *= 1e-9
np.savetxt(a.destination, x, fmt="%.9f")
