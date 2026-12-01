#!/usr/bin/env python3
"""Build pinned C++ dependencies on the SSD without modifying system libraries.

A reproducible build attempt, not a claim of successful ORB-SLAM3 compilation.
Every subprocess stops on failure; logs preserve the exact compiler diagnosis.
"""

from pathlib import Path
import os, subprocess

root = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab")
cmake = root / "venv/bin/cmake"
prefix = root / "native"
source = root / "upstream"
build = root / "build"
env = os.environ.copy()
env["PATH"] = str(root / "venv/bin") + ":" + env["PATH"]


def run(args):
    print(" ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), env=env, check=True)


def configure(name, args):
    run(
        [
            cmake,
            "-S",
            source / name,
            "-B",
            build / name,
            "-G",
            "Ninja",
            f"-DCMAKE_INSTALL_PREFIX={prefix}",
            f"-DCMAKE_PREFIX_PATH={prefix};/opt/homebrew",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
            *args,
        ]
    )


def install(name):
    run([cmake, "--build", build / name, "--parallel", "6"])
    run([cmake, "--install", build / name])


if not (prefix / "include/eigen3/Eigen/Core").exists():
    configure("eigen", ["-DBUILD_TESTING=OFF"])
    install("eigen")
if not (prefix / "lib/libopencv_core.dylib").exists():
    configure(
        "opencv",
        [
            "-DBUILD_LIST=core,imgproc,imgcodecs,features2d,calib3d,highgui,video",
            "-DBUILD_TESTS=OFF",
            "-DBUILD_PERF_TESTS=OFF",
            "-DBUILD_EXAMPLES=OFF",
            "-DBUILD_opencv_python3=OFF",
            "-DBUILD_opencv_python2=OFF",
            "-DWITH_FFMPEG=OFF",
            "-DWITH_GSTREAMER=OFF",
            "-DWITH_OPENEXR=OFF",
            "-DWITH_PROTOBUF=OFF",
            "-DWITH_IPP=OFF",
            "-DWITH_VTK=OFF",
            "-DBUILD_JAVA=OFF",
        ],
    )
    install("opencv")
configure(
    "Pangolin",
    [
        "-DBUILD_EXAMPLES=OFF",
        "-DBUILD_TOOLS=OFF",
        "-DBUILD_PANGOLIN_PYTHON=OFF",
        "-DBUILD_PANGOLIN_FFMPEG=OFF",
    ],
)
install("Pangolin")
print("Native dependency build complete", flush=True)
