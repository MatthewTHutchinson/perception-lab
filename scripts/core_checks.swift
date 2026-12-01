// Executable checks for Macs with Command Line Tools but no XCTest SDK.
// Build together with Filter.swift; assertions exercise the same app core.
import Foundation

@main struct CoreChecks {
  static func main() {
    var filter = AxisFilter(0)
    for i in 1...300 { filter.step(dt: 0.02, measurement: Double(i) * 0.006) }
    precondition(abs(filter.velocity - 0.3) < 0.015, "Velocity failed to converge")
    precondition(filter.variance > 0, "Covariance must stay positive")
    let p = Geometry.cameraPoint(u: 320, v: 240, depth: 2, fx: 500, fy: 500, cx: 320, cy: 240)
    precondition(p == SIMD3(0, 0, -2), "Coordinate sign convention is wrong")
    var outlier = AxisFilter(1)
    outlier.step(dt: 0.02, measurement: 100)
    precondition(abs(outlier.position - 1) < 0.01, "Outlier gate failed")
    print("PASS: velocity convergence, covariance, camera coordinates, outlier gate")
  }
}
