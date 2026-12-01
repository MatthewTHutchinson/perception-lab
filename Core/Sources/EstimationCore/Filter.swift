import Foundation

/// One axis of a constant-velocity Kalman filter. Units: meters, seconds.
/// Independent axes keep the equations readable; cross-axis coupling is omitted.
public struct AxisFilter: Sendable {
  public private(set) var position: Double
  public private(set) var velocity = 0.0
  public private(set) var variance = 0.01
  private var cross = 0.0
  private var velocityVariance = 1.0
  public init(_ position: Double) { self.position = position }
  public mutating func step(dt: Double, measurement: Double?, sigma: Double = 0.03) {
    guard dt > 0, dt <= 1, dt.isFinite else { return }
    position += velocity * dt
    // Integrate continuous white acceleration with spectral density 1.
    variance += 2 * dt * cross + dt * dt * velocityVariance + dt * dt * dt / 3
    cross += dt * velocityVariance + dt * dt / 2
    velocityVariance += dt
    guard let z = measurement, z.isFinite else { return }
    let innovation = z - position
    let s = variance + sigma * sigma
    guard innovation * innovation / s < 16.27 else { return }
    let k0 = variance / s
    let k1 = cross / s
    position += k0 * innovation
    velocity += k1 * innovation
    let oldCross = cross
    variance *= 1 - k0
    cross *= 1 - k0
    velocityVariance -= k1 * oldCross
  }
}

public enum Geometry {
  /// Raw image pixel to ARKit camera: +x right, +y up, forward is -z.
  public static func cameraPoint(
    u: Double, v: Double, depth: Double,
    fx: Double, fy: Double, cx: Double, cy: Double
  ) -> SIMD3<Double> {
    SIMD3((u - cx) * depth / fx, -(v - cy) * depth / fy, -depth)
  }
}
