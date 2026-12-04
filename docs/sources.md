# Primary sources checked during implementation

- Apple Xcode compatibility: https://developer.apple.com/xcode/system-requirements
- ARKit world tracking: https://developer.apple.com/documentation/arkit/arworldtrackingconfiguration
- Tracking lifecycle: https://developer.apple.com/documentation/arkit/managing-session-life-cycle-and-tracking-quality
- Scene depth: https://developer.apple.com/documentation/arkit/arframe/scenedepth
- Core Motion: https://developer.apple.com/documentation/coremotion
- Core ML depth model: https://huggingface.co/apple/coreml-depth-anything-v2-small
  revision `cfef6f6f2a70783dedc0bfae40cecbc2052285d3`, Apache 2.
- ORB-SLAM3: https://github.com/UZ-SLAMLab/ORB_SLAM3
  revision `4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4`, GPLv3.
- VINS-Mono: https://github.com/HKUST-Aerial-Robotics/VINS-Mono

Do not treat the saved Claude conversation as API documentation. Original note
is preserved in Notebook/inbox/Claude Conversation.md. Model weights and upstream checkouts are not included. The ORB-SLAM3
compatibility patch contains changes derived from its GPLv3 source.
