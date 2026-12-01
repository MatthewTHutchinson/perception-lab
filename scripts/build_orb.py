#!/usr/bin/env python3
"""Build a separate macOS worktree; preserve the pinned upstream checkout.

Compatibility edits only: dylib suffixes, C++17, explicit Homebrew support
libraries, and headless example execution. Algorithms remain upstream code.
"""

from pathlib import Path
import os, subprocess, tarfile

root = Path("/Volumes/Extreme-SSD-APFS/Development/PerceptionLab")
original = root / "upstream/ORB_SLAM3"
source = root / "upstream/ORB_SLAM3-macos"
cmake = root / "venv/bin/cmake"
prefix = root / "native"
env = os.environ.copy()
env["PATH"] = str(root / "venv/bin") + ":" + env["PATH"]


def run(args):
    print(" ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), env=env, check=True)


if not source.exists():
    run(["git", "-C", original, "worktree", "add", "--detach", source, "HEAD"])
p = source / "CMakeLists.txt"
s = (
    p.read_text()
    .replace("libDBoW2.so", "libDBoW2.dylib")
    .replace("libg2o.so", "libg2o.dylib")
)
s = s.replace("-std=c++11", "-std=c++17").replace("-std=c++0x", "-std=c++17")
s = s.replace("/opt/homebrew/include\n", "").replace(
    "/opt/homebrew/opt/openssl@3/include\n", ""
)
s = s.replace(
    "include_directories(\n",
    "include_directories(\n/opt/homebrew/include\n/opt/homebrew/opt/openssl@3/include\n",
    1,
)
s = s.replace(
    "-lboost_serialization", "/opt/homebrew/lib/libboost_serialization.dylib"
).replace("-lcrypto", "/opt/homebrew/opt/openssl@3/lib/libcrypto.dylib")
p.write_text(s)
for mode, name in [
    ("Monocular", "mono_euroc"),
    ("Monocular-Inertial", "mono_inertial_euroc"),
]:
    p = source / f"Examples/{mode}/{name}.cc"
    s = p.read_text()
    # Upstream examples enable Pangolin by their final boolean constructor arg.
    s = s.replace(
        "ORB_SLAM3::System::MONOCULAR, true", "ORB_SLAM3::System::MONOCULAR, false"
    )
    s = s.replace(
        "ORB_SLAM3::System::IMU_MONOCULAR, true",
        "ORB_SLAM3::System::IMU_MONOCULAR, false",
    )
    p.write_text(s)
# Old g2o hardcodes C++11; all libraries use the same modern language mode.
for p in [
    source / "Thirdparty/g2o/CMakeLists.txt",
    source / "Thirdparty/DBoW2/CMakeLists.txt",
]:
    p.write_text(p.read_text().replace("-std=c++11", "-std=c++17"))
for p in source.rglob("*"):
    if p.suffix in [".cpp", ".cc", ".h", ".hpp"]:
        text = p.read_text()
        updated = (
            text.replace("<stdint-gcc.h>", "<stdint.h>")
            .replace("<tr1/unordered_map>", "<unordered_map>")
            .replace("<tr1/unordered_set>", "<unordered_set>")
            .replace("std::tr1::", "std::")
            .replace("<tr1/", "<")
            .replace(
                "mnFullBAIdx++;",
                "mnFullBAIdx = true; // C++11 bool++ semantics, explicit for C++17",
            )
        )
        if updated != text:
            p.write_text(updated)
p = source / "src/System.cc"
s = p.read_text()
if "// Perception Lab: wait for workers" not in s:
    s = s.replace(
        "    mpLoopCloser->RequestFinish();",
        "    mpLoopCloser->RequestFinish();\n    // Perception Lab: wait for workers before exporting/destroying shared state.\n    // Upstream has its shutdown wait commented out; macOS exposed a mutex race.\n    while (!mpLocalMapper->isFinished() || !mpLoopCloser->isFinished() || mpLoopCloser->isRunningGBA())\n        usleep(1000);\n    if (mptLocalMapping->joinable()) mptLocalMapping->join();\n    if (mptLoopClosing->joinable()) mptLoopClosing->join();",
    )
    p.write_text(s)
patch = subprocess.check_output(["git", "-C", str(source), "diff"], text=True)
patchdir = Path(__file__).resolve().parents[1] / "patches"
patchdir.mkdir(exist_ok=True)
(patchdir / "orb-macos.patch").write_text(patch)
for component in ["Thirdparty/DBoW2", ""]:
    src = source / component
    build = root / "build" / ("orb-dbow" if component else "orb")
    run(
        [
            cmake,
            "-S",
            src,
            "-B",
            build,
            "-G",
            "Ninja",
            f"-DCMAKE_PREFIX_PATH={prefix};/opt/homebrew",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DCMAKE_CXX_STANDARD=17",
            "-DCMAKE_CXX_FLAGS=-I/opt/homebrew/include -D_LIBCPP_ENABLE_CXX17_REMOVED_UNARY_BINARY_FUNCTION",
            "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
        ]
    )
    targets = [] if component else ["--target", "mono_euroc", "mono_inertial_euroc"]
    run([cmake, "--build", build, "--parallel", "3", *targets])
if not (source / "Vocabulary/ORBvoc.txt").exists():
    with tarfile.open(source / "Vocabulary/ORBvoc.txt.tar.gz") as archive:
        archive.extractall(source / "Vocabulary", filter="data")
print("Built independent monocular and visual-inertial executables", flush=True)
