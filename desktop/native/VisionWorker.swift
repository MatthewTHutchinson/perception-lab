// Offline Vision worker. The request file maps image paths to acquisition times.
// Output coordinates are normalized top-left image coordinates, matching the
// desktop canvas. Vision's bottom-left Y is flipped exactly once here.
import Foundation
import Vision
import CoreImage
import ImageIO

struct Frame: Decodable { let index: Int; let t: Double; let image: String }
struct Request: Decodable { let mode: String; let frames: [Frame]; let output: String }
let request = try JSONDecoder().decode(Request.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
let destination = URL(fileURLWithPath: request.output)
try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
FileManager.default.createFile(atPath: destination.appendingPathComponent("frames.jsonl").path, contents: nil)
let output = try FileHandle(forWritingTo: destination.appendingPathComponent("frames.jsonl"))
let context = CIContext()
let colorSpace = CGColorSpaceCreateDeviceGray()
for frame in request.frames {
  try autoreleasepool {
    let handler = VNImageRequestHandler(url: URL(fileURLWithPath: frame.image), orientation: .up)
    var row: [String: Any] = ["index": frame.index, "t": frame.t]
    do {
      if request.mode == "segment" {
        let operation = VNGenerateForegroundInstanceMaskRequest()
        try handler.perform([operation])
        if let result = operation.results?.first, !result.allInstances.isEmpty {
          let mask = try result.generateScaledMaskForImage(forInstances: result.allInstances, from: handler)
          let name = "\(frame.index)-mask.png"
          try context.writePNGRepresentation(of: CIImage(cvPixelBuffer: mask), to: destination.appendingPathComponent(name), format: .L8, colorSpace: colorSpace)
          row["mask"] = name
          row["instances"] = result.allInstances.count
        } else { row["instances"] = 0 }
      } else if request.mode == "body" {
        let operation = VNDetectHumanBodyPoseRequest()
        try handler.perform([operation])
        row["people"] = try (operation.results ?? []).map { observation in
          try observation.recognizedPoints(.all).map { name,point -> [String: Any] in
            ["name":name.rawValue.rawValue,"x":point.location.x,"y":1-point.location.y,"confidence":point.confidence]
          }
        }
      } else if request.mode == "hands" {
        let operation = VNDetectHumanHandPoseRequest()
        operation.maximumHandCount = 2
        try handler.perform([operation])
        row["hands"] = try (operation.results ?? []).map { observation in
          try observation.recognizedPoints(.all).map { name,point -> [String: Any] in
            ["name":name.rawValue.rawValue,"x":point.location.x,"y":1-point.location.y,"confidence":point.confidence]
          }
        }
      } else { throw NSError(domain: "VisionWorker", code: 1, userInfo: [NSLocalizedDescriptionKey:"Unknown operation"]) }
    } catch {
      // A per-frame failure remains visible; it is never replaced with a fake mask.
      row["error"] = error.localizedDescription
    }
    var data = try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys])
    data.append(10); try output.write(contentsOf: data)
  }
}
try output.close()
