import ARKit
import CoreImage
import CoreML
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// Called only on the session queue: image + metadata always share a timestamp.
/// Raw image orientation is retained so camera intrinsics still describe pixels.
final class Recorder {
  let folder: URL
  private var frames: FileHandle
  private var sensors: FileHandle
  private let context = CIContext()
  private var index = 0
  init(settings: [String: Any]) throws {
    let root = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    folder = root.appendingPathComponent("run-" + UUID().uuidString)
    try FileManager.default.createDirectory(
      at: folder.appendingPathComponent("images"), withIntermediateDirectories: true)
    try FileManager.default.createDirectory(
      at: folder.appendingPathComponent("depth"), withIntermediateDirectories: true)
    let metadata: [String: Any] = [
      "schema": 1, "created": ISO8601DateFormatter().string(from: Date()),
      "timestamp":
        "ARFrame/CoreMotion monotonic seconds since boot; location includes wall-clock time",
      "matrix_order": "row-major", "image_axes": "right/down/forward",
      "arkit_axes": "right/up/back",
      "depth_units": "meters", "imu_acceleration_units": "m/s^2 including gravity",
      "imu_calibrated": false, "settings": settings,
    ]
    try JSONSerialization.data(withJSONObject: metadata, options: [.prettyPrinted, .sortedKeys])
      .write(to: folder.appendingPathComponent("manifest.json"))
    let f = folder.appendingPathComponent("frames.jsonl")
    let s = folder.appendingPathComponent("sensors.jsonl")
    FileManager.default.createFile(atPath: f.path, contents: nil)
    FileManager.default.createFile(atPath: s.path, contents: nil)
    frames = try FileHandle(forWritingTo: f)
    sensors = try FileHandle(forWritingTo: s)
  }
  func sensor(_ value: [String: Any]) throws { try line(value, to: sensors) }
  private func line(_ value: [String: Any], to handle: FileHandle) throws {
    var data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    data.append(10)
    try handle.write(contentsOf: data)
  }
  func frame(_ frame: ARFrame, extra: [String: Any], neural: MLMultiArray? = nil) throws {
    let name = String(format: "%06d", index)
    index += 1
    let image = CIImage(cvPixelBuffer: frame.capturedImage)
    guard let cg = context.createCGImage(image, from: image.extent),
      let destination = CGImageDestinationCreateWithURL(
        folder.appendingPathComponent("images/\(name).jpg") as CFURL,
        UTType.jpeg.identifier as CFString, 1, nil)
    else { throw CocoaError(.fileWriteUnknown) }
    CGImageDestinationAddImage(
      destination, cg, [kCGImageDestinationLossyCompressionQuality: 0.95] as CFDictionary)
    guard CGImageDestinationFinalize(destination) else { throw CocoaError(.fileWriteUnknown) }
    let k = frame.camera.intrinsics
    let T = frame.camera.transform
    var row = extra
    row["t"] = frame.timestamp
    row["image"] = "images/\(name).jpg"
    row["K"] = (0..<3).map { i in (0..<3).map { j in Double(k[j][i]) } }
    row["world_from_camera"] = (0..<4).map { i in (0..<4).map { j in Double(T[j][i]) } }
    if let depth = frame.sceneDepth {
      let d = depth.depthMap
      CVPixelBufferLockBaseAddress(d, .readOnly)
      defer { CVPixelBufferUnlockBaseAddress(d, .readOnly) }
      let w = CVPixelBufferGetWidth(d)
      let h = CVPixelBufferGetHeight(d)
      let stride = CVPixelBufferGetBytesPerRow(d) / 4
      let base = CVPixelBufferGetBaseAddress(d)!.assumingMemoryBound(to: Float.self)
      var values = [Float]()
      values.reserveCapacity(w * h)
      for y in 0..<h {
        values.append(contentsOf: UnsafeBufferPointer(start: base + y * stride, count: w))
      }
      try values.withUnsafeBytes {
        try Data($0).write(to: folder.appendingPathComponent("depth/\(name).f32"))
      }
      row["depth"] = "depth/\(name).f32"
      row["depth_shape"] = [h, w]
      if let c = depth.confidenceMap {
        CVPixelBufferLockBaseAddress(c, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(c, .readOnly) }
        let b = CVPixelBufferGetBaseAddress(c)!.assumingMemoryBound(to: UInt8.self)
        let stride = CVPixelBufferGetBytesPerRow(c)
        var confidence = [UInt8]()
        for y in 0..<h {
          confidence.append(contentsOf: UnsafeBufferPointer(start: b + y * stride, count: w))
        }
        try Data(confidence).write(to: folder.appendingPathComponent("depth/\(name).u8"))
        row["confidence"] = "depth/\(name).u8"
      }
    }
    if let neural = neural {
      // Serialize in logical row-major order; MLMultiArray may have padded strides.
      let h = neural.shape[neural.shape.count - 2].intValue
      let w = neural.shape.last!.intValue
      var values = [Float]()
      for y in 0..<h {
        for x in 0..<w {
          var indices = Array(repeating: NSNumber(value: 0), count: neural.shape.count)
          indices[indices.count - 2] = NSNumber(value: y)
          indices[indices.count - 1] = NSNumber(value: x)
          values.append(neural[indices].floatValue)
        }
      }
      try values.withUnsafeBytes {
        try Data($0).write(to: folder.appendingPathComponent("depth/\(name)-relative.f32"))
      }
      row["neural"] = "depth/\(name)-relative.f32"
      row["neural_shape"] = [h, w]
      row["neural_units"] = "relative inverse depth; NOT meters"
    }
    try line(row, to: frames)
  }
  func close() throws {
    try frames.synchronize()
    try sensors.synchronize()
    try frames.close()
    try sensors.close()
  }
}
