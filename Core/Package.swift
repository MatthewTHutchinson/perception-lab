// swift-tools-version: 6.0
import PackageDescription

let package = Package(
  name: "EstimationCore", products: [.library(name: "EstimationCore", targets: ["EstimationCore"])],
  targets: [
    .target(name: "EstimationCore"),
    .testTarget(name: "EstimationCoreTests", dependencies: ["EstimationCore"]),
  ])
