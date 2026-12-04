import ARKit
import CoreML
import UIKit
import Vision

struct DepthSample {
  let meters: Float
  let pixels: Int
}
enum DepthProvider {
  /// Convert a separately calibrated inverse-depth prediction to metric samples.
  /// No LiDAR enters this path at inference time; it may remain on for comparison.
  static func calibratedNeural(_ array: MLMultiArray, box: CGRect, calibration: [Double])
    -> DepthSample?
  {
    guard array.shape.count >= 2, calibration.count == 2 else { return nil }
    let h = array.shape[array.shape.count - 2].intValue
    let w = array.shape.last!.intValue
    let x0 = max(0, min(w, Int((box.minX + box.width / 4) * Double(w))))
    let x1 = max(x0, min(w, Int((box.maxX - box.width / 4) * Double(w))))
    let y0 = max(0, min(h, Int((1 - box.maxY + box.height / 4) * Double(h))))
    let y1 = max(y0, min(h, Int((1 - box.minY - box.height / 4) * Double(h))))
    var depths = [Float]()
    for y in y0..<y1 {
      for x in x0..<x1 {
        var ix = Array(repeating: NSNumber(value: 0), count: array.shape.count)
        ix[ix.count - 2] = NSNumber(value: y)
        ix[ix.count - 1] = NSNumber(value: x)
        let inv = calibration[0] * array[ix].doubleValue + calibration[1]
        if inv.isFinite && inv > 0 {
          let z = 1 / inv
          if z > 0.1 && z < 8 { depths.append(Float(z)) }
        }
      }
    }
    guard depths.count >= 9 else { return nil }
    depths.sort()
    return DepthSample(meters: depths[depths.count / 2], pixels: depths.count)
  }

  static func lidar(_ frame: ARFrame, box: CGRect) -> DepthSample? {
    guard let data = frame.sceneDepth, let confidence = data.confidenceMap else { return nil }
    let d = data.depthMap
    let c = confidence
    CVPixelBufferLockBaseAddress(d, .readOnly)
    CVPixelBufferLockBaseAddress(c, .readOnly)
    defer {
      CVPixelBufferUnlockBaseAddress(d, .readOnly)
      CVPixelBufferUnlockBaseAddress(c, .readOnly)
    }
    let w = CVPixelBufferGetWidth(d)
    let h = CVPixelBufferGetHeight(d)
    let dp = CVPixelBufferGetBaseAddress(d)!.assumingMemoryBound(to: Float.self)
    let cp = CVPixelBufferGetBaseAddress(c)!.assumingMemoryBound(to: UInt8.self)
    let ds = CVPixelBufferGetBytesPerRow(d) / 4
    let cs = CVPixelBufferGetBytesPerRow(c)
    // Vision boxes use a bottom-left origin; raw depth buffers use top-left.
    let center = CGRect(
      x: box.minX + box.width / 4, y: 1 - box.maxY + box.height / 4, width: box.width / 2,
      height: box.height / 2)
    let x0 = max(0, min(w, Int(center.minX * Double(w))))
    let x1 = max(0, min(w, Int(center.maxX * Double(w))))
    let y0 = max(0, min(h, Int(center.minY * Double(h))))
    let y1 = max(0, min(h, Int(center.maxY * Double(h))))
    var values = [Float]()
    for y in y0..<max(y0, y1) {
      for x in x0..<max(x0, x1) {
        let z = dp[y * ds + x]
        if cp[y * cs + x] >= 1 && z.isFinite && z > 0.1 && z < 8 { values.append(z) }
      }
    }
    guard values.count >= 9 else { return nil }
    values.sort()
    return DepthSample(meters: values[values.count / 2], pixels: values.count)
  }
}

/// A relative-depth network is useful for visualization and offline comparison,
/// but cannot supply metric position until independently calibrated.
final class NeuralDepth {
  private let model: VNCoreMLModel
  init(url: URL) throws {
    let compiled = url.pathExtension == "mlmodelc" ? url : try MLModel.compileModel(at: url)
    let config = MLModelConfiguration()
    config.computeUnits = .all
    model = try VNCoreMLModel(for: MLModel(contentsOf: compiled, configuration: config))
  }
  func predict(_ buffer: CVPixelBuffer) throws -> MLMultiArray {
    let request = VNCoreMLRequest(model: model)
    // No crop: output pixel coordinates map linearly back to the raw image.
    request.imageCropAndScaleOption = .scaleFill
    try VNImageRequestHandler(cvPixelBuffer: buffer, orientation: .up).perform([request])
    if let array = request.results?.compactMap({
      ($0 as? VNCoreMLFeatureValueObservation)?.featureValue.multiArrayValue
    }).first {
      return array
    }
    if let image = request.results?.compactMap({ ($0 as? VNPixelBufferObservation)?.pixelBuffer })
      .first
    {
      return try Self.array(image)
    }
    throw NSError(
      domain: "Depth", code: 1,
      userInfo: [
        NSLocalizedDescriptionKey: "Model must return a floating-point depth image or array"
      ])
  }
  static func array(_ buffer: CVPixelBuffer) throws -> MLMultiArray {
    let w = CVPixelBufferGetWidth(buffer)
    let h = CVPixelBufferGetHeight(buffer)
    let format = CVPixelBufferGetPixelFormatType(buffer)
    guard
      format == kCVPixelFormatType_OneComponent16Half
        || format == kCVPixelFormatType_OneComponent32Float
        || format == kCVPixelFormatType_DepthFloat32
        || format == kCVPixelFormatType_DepthFloat16
    else {
      throw NSError(
        domain: "Depth", code: 2,
        userInfo: [NSLocalizedDescriptionKey: "Expected float16/float32 depth pixels"])
    }
    let result = try MLMultiArray(
      shape: [NSNumber(value: h), NSNumber(value: w)], dataType: .float32)
    CVPixelBufferLockBaseAddress(buffer, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
    let base = CVPixelBufferGetBaseAddress(buffer)!
    let stride = CVPixelBufferGetBytesPerRow(buffer)
    for y in 0..<h {
      for x in 0..<w {
        let row = base.advanced(by: y * stride)
        let value: Float =
          (format == kCVPixelFormatType_OneComponent16Half || format == kCVPixelFormatType_DepthFloat16)
          ? Float(Float16(bitPattern: row.assumingMemoryBound(to: UInt16.self)[x]))
          : row.assumingMemoryBound(to: Float.self)[x]
        result[y * w + x] = NSNumber(value: value)
      }
    }
    return result
  }
  static func preview(_ values: MLMultiArray, metricDepth: Bool = false) -> UIImage? {
    let h = values.shape[values.shape.count - 2].intValue
    let w = values.shape.last!.intValue
    var a = [Float]()
    a.reserveCapacity(w * h)
    for y in 0..<h {
      for x in 0..<w {
        var ix = Array(repeating: NSNumber(value: 0), count: values.shape.count)
        ix[ix.count - 2] = NSNumber(value: y)
        ix[ix.count - 1] = NSNumber(value: x)
        a.append(values[ix].floatValue)
      }
    }
    guard let lo = a.filter({ $0.isFinite }).min(), let hi = a.filter({ $0.isFinite }).max() else {
      return nil
    }
    let bytes = a.map { value -> UInt8 in
      guard value.isFinite, !metricDepth || value > 0 else { return 0 }
      // A fixed 0–4 m display range prevents distant outliers from washing out
      // nearby detail. This only affects the preview, never recorded distances.
      let brightness = metricDepth ? 1 - value / 4 : (value - lo) / max(hi - lo, 0.0001)
      return UInt8(max(0, min(255, brightness * 255)))
    }
    guard let provider = CGDataProvider(data: Data(bytes) as CFData),
      let cg = CGImage(
        width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 8, bytesPerRow: w,
        space: CGColorSpaceCreateDeviceGray(), bitmapInfo: [], provider: provider, decode: nil,
        shouldInterpolate: false, intent: .defaultIntent)
    else { return nil }
    return UIImage(cgImage: cg)
  }
}
