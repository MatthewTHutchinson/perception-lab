import XCTest

@testable import EstimationCore

final class FilterTests: XCTestCase {
  func testVelocityConverges() {
    var f = AxisFilter(0)
    for i in 1...300 { f.step(dt: 0.02, measurement: Double(i) * 0.02 * 0.3) }
    XCTAssertEqual(f.velocity, 0.3, accuracy: 0.015)
    XCTAssertGreaterThan(f.variance, 0)
  }
  func testCameraConvention() {
    let p = Geometry.cameraPoint(u: 320, v: 240, depth: 2, fx: 500, fy: 500, cx: 320, cy: 240)
    XCTAssertEqual(p, SIMD3(0, 0, -2))
  }
  func testRejectOutlierAndCoast() {
    var f = AxisFilter(1)
    f.step(dt: 0.02, measurement: 100)
    XCTAssertEqual(f.position, 1, accuracy: 0.01)
    f.step(dt: 0.02, measurement: nil)
    XCTAssertTrue(f.position.isFinite)
  }
}
