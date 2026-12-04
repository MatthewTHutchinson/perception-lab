import ARKit
import CoreLocation
import CoreML
import CoreMotion
import EstimationCore
import RealityKit
import SwiftUI
import Vision

struct LabSettings {
  // Experimental noise assumption, not a calibrated accuracy guarantee.
  var measurementSigma = 0.03
  var lidar = true, neural = false, imu = true, gps = false, filtering = true, tripod = true,
    features = false, useNeuralMetric = false
  var dictionary: [String: Any] {
    [
      "measurement_sigma_m": measurementSigma, "lidar": lidar, "neural": neural, "imu_logging": imu,
      "gps_logging": gps,
      "filtering": filtering, "tripod": tripod,
      "metric_source": useNeuralMetric ? "calibrated_neural" : "lidar",
    ]
  }
}
struct PlotPoint: Identifiable {
  let id = UUID()
  let time: Double
  let value: Double
  var axis: String = "value"
  var interval: Int = 0
}

/// UI stays on the main queue; measurements and file IO use one serial queue.
/// ARFrame is retained throughout inference so its pose belongs to its pixels.
final class LabSession: NSObject, ObservableObject, ARSessionDelegate, CLLocationManagerDelegate {
  @Published var status = "Start a session, then drag a rectangle over the book."
  @Published var tracking = "Stopped"
  @Published var pose = "—"
  @Published var object = "No selection"
  @Published var latency = 0.0
  @Published var sensorStatus = "No sensor samples yet"
  @Published var box: CGRect?
  @Published var displayMapping = CGAffineTransform.identity
  @Published var confidence: Float = 0
  @Published var recording = false
  @Published var frames = 0
  @Published var dropped = 0
  @Published var runs = [URL]()
  @Published var neuralProcessingEnabled = false
  @Published var preview: UIImage?
  @Published var lidarPreview: UIImage?
  @Published var acceleration = [PlotPoint]()
  @Published var rotation = [PlotPoint]()
  @Published var speed = [PlotPoint]()
  @Published var positionComparison = [PlotPoint]()
  // All charts share elapsed seconds, while recordings retain native timestamps.
  private let plotOrigin = ProcessInfo.processInfo.systemUptime
  private var lastAccelPlot = -Double.infinity
  private var lastGyroPlot = -Double.infinity
  private var comparisonLast: Double?
  private var comparisonSegment: String?
  private var comparisonInterval = 0
  let view = ARView(frame: .zero, cameraMode: .ar, automaticallyConfigureSession: false)
  private let captureQueue = DispatchQueue(label: "perception.capture")
  private var busy = false
  private let queue = DispatchQueue(label: "perception.session", qos: .userInitiated)
  private let motion = CMMotionManager(), motionQueue = OperationQueue()
  private let location = CLLocationManager()
  private var settings = LabSettings(), recorder: Recorder?, neural: NeuralDepth?
  private var neuralCalibration: [Double]?
  private var request: VNTrackObjectRequest?, sequence = VNSequenceRequestHandler()
  private var filters = [AxisFilter](), lastTime: Double?, lastMeasurement: Double?
  private var lastProcessed = -Double.infinity, segment = UUID().uuidString
  private var origin: simd_float4x4?, processed = 0, skipped = 0
  private var viewport = CGSize(width: 1, height: 1)
  private var orientation: UIInterfaceOrientation = .portrait
  private var selectionOrientation: UIInterfaceOrientation = .portrait

  func updateViewport(_ size: CGSize, orientation: UIInterfaceOrientation) {
    guard size.width > 0, size.height > 0 else { return }
    selectionOrientation = orientation
    queue.async { self.viewport = size; self.orientation = orientation }
  }
  private var marker: AnchorEntity?
  override init() {
    super.init()
    view.session.delegate = self
    view.session.delegateQueue = captureQueue
    location.delegate = self
    motionQueue.maxConcurrentOperationCount = 1
    motionQueue.underlyingQueue = queue
    refreshRuns()
    if let url = Bundle.main.url(forResource: "DepthAnythingV2SmallF16", withExtension: "mlmodelc")
    {
      loadModel(url)
    }
  }
  func configure(_ new: LabSettings) {
    neuralProcessingEnabled = new.neural
    queue.async {
      self.settings = new
      self.filters = []
      self.lastTime = nil
      do {
        try self.recorder?.sensor([
          "type": "settings", "t": ProcessInfo.processInfo.systemUptime, "settings": new.dictionary,
        ])
      } catch { self.fail(error) }
    }
    view.debugOptions = new.features ? [.showFeaturePoints] : []
    let config = ARWorldTrackingConfiguration()
    if new.lidar && ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) {
      config.frameSemantics.insert(.sceneDepth)
    }
    view.session.run(config)
    motion.stopAccelerometerUpdates()
    motion.stopGyroUpdates()
    if new.imu {
      motion.accelerometerUpdateInterval = 0.01
      motion.gyroUpdateInterval = 0.01
      // Raw streams are logged separately at their own timestamps. Offline
      // tools interpolate onto a shared clock; never pair callbacks by order.
      motion.startAccelerometerUpdates(to: motionQueue) { [weak self] sample, error in
        guard let self = self, let s = sample else { return }
        let a = s.acceleration
        let v = [a.x * 9.80665, a.y * 9.80665, a.z * 9.80665]
        self.log(["type": "accel", "t": s.timestamp, "value": v])
        // Save every IMU sample; redraw charts at 10 Hz to avoid overwhelming UI.
        guard s.timestamp - self.lastAccelPlot >= 0.1 else { return }
        self.lastAccelPlot = s.timestamp
        DispatchQueue.main.async {
          for i in 0..<3 {
            self.acceleration.append(
              PlotPoint(time: s.timestamp - self.plotOrigin, value: v[i], axis: ["x", "y", "z"][i]))
          }
          self.acceleration = Array(self.acceleration.suffix(600))
        }
      }
      motion.startGyroUpdates(to: motionQueue) { [weak self] sample, error in
        guard let self = self, let s = sample else { return }
        let w = s.rotationRate
        self.log(["type": "gyro", "t": s.timestamp, "value": [w.x, w.y, w.z]])
        guard s.timestamp - self.lastGyroPlot >= 0.1 else { return }
        self.lastGyroPlot = s.timestamp
        DispatchQueue.main.async {
          for (i, value) in [w.x, w.y, w.z].enumerated() {
            self.rotation.append(
              PlotPoint(time: s.timestamp - self.plotOrigin, value: value, axis: ["x", "y", "z"][i]))
          }
          self.rotation = Array(self.rotation.suffix(600))
        }
      }
    }
    if new.gps {
      location.requestWhenInUseAuthorization()
      location.startUpdatingLocation()
    } else {
      location.stopUpdatingLocation()
    }
  }
  func stop() {
    view.session.pause()
    motion.stopAccelerometerUpdates()
    motion.stopGyroUpdates()
    location.stopUpdatingLocation()
    stopRecording()
    tracking = "Stopped"
  }
  func reset(_ new: LabSettings) {
    neuralProcessingEnabled = new.neural
    queue.async {
      self.segment = UUID().uuidString
      self.origin = nil
      self.filters = []
      self.lastTime = nil
      self.request = nil
      self.sequence = VNSequenceRequestHandler()
      self.settings = new
    }
    let c = ARWorldTrackingConfiguration()
    if new.lidar && ARWorldTrackingConfiguration.supportsFrameSemantics(.sceneDepth) {
      c.frameSemantics.insert(.sceneDepth)
    }
    view.session.run(c, options: [.resetTracking, .removeExistingAnchors])
    DispatchQueue.main.async {
      self.marker?.removeFromParent()
      self.marker = nil
      self.box = nil
    }
  }
  func select(_ rect: CGRect, size: CGSize) {
    guard let frame = view.session.currentFrame else {
      status = "Start the camera before selecting an object."
      return
    }
    let normalized = CGRect(
      x: rect.minX / size.width, y: rect.minY / size.height, width: rect.width / size.width,
      height: rect.height / size.height)
    let raw = normalized.applying(
      frame.displayTransform(for: selectionOrientation, viewportSize: size).inverted()
    ).intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
    guard !raw.isNull, raw.width > 0.02, raw.height > 0.02 else {
      status = "Selection too small. Drag a larger rectangle around the object."
      return
    }
    status = "Selection received. Keep the object visible."
    comparisonLast = nil
    let vision = CGRect(x: raw.minX, y: 1 - raw.maxY, width: raw.width, height: raw.height)
    queue.async {
      self.request = VNTrackObjectRequest(
        detectedObjectObservation: VNDetectedObjectObservation(boundingBox: vision))
      self.request?.trackingLevel = .accurate
      self.sequence = VNSequenceRequestHandler()
      self.filters = []
      self.lastTime = nil
      self.viewport = size
      self.log(["type": "selection", "t": frame.timestamp,
                "box": [raw.minX, raw.minY, raw.width, raw.height]])
    }
  }
  func loadModel(_ url: URL) {
    queue.async {
      let scoped = url.startAccessingSecurityScopedResource()
      defer { if scoped { url.stopAccessingSecurityScopedResource() } }
      do {
        self.neural = try NeuralDepth(url: url)
        self.neuralCalibration = nil  // A different model invalidates its old scale/offset.
        DispatchQueue.main.async {
          self.status = "Neural model ready: relative inverse depth, not meters."
        }
      } catch { self.fail(error) }
    }
  }
  /// Import the depth comparison report; calibration frames must precede evaluation.
  func loadCalibration(_ url: URL) {
    queue.async {
      let scoped = url.startAccessingSecurityScopedResource()
      defer { if scoped { url.stopAccessingSecurityScopedResource() } }
      do {
        let object = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
        guard let c = object?["calibration"] as? [Double], c.count == 2,
          c.allSatisfy({ $0.isFinite }), c[0] > 0
        else {
          throw NSError(
            domain: "Calibration", code: 1,
            userInfo: [
              NSLocalizedDescriptionKey:
                "Import a depth comparison JSON containing two valid calibration coefficients."
            ])
        }
        self.neuralCalibration = c
        self.filters = []
        self.lastTime = nil
        DispatchQueue.main.async {
          self.status =
            "Neural scale loaded. Use only with the same model; validate on held-out scenes."
        }
      } catch { self.fail(error) }
    }
  }
  func startRecording() {
    queue.async {
      guard self.recorder == nil else { return }
      do {
        self.recorder = try Recorder(settings: self.settings.dictionary)
        DispatchQueue.main.async {
          self.recording = true
          self.status = "Recording locally. Stop before sharing."
        }
      } catch { self.fail(error) }
    }
  }
  func stopRecording() {
    queue.async {
      do {
        try self.recorder?.close()
        self.recorder = nil
        DispatchQueue.main.async {
          self.recording = false
          self.refreshRuns()
          self.status = "Recording saved in Files → On My iPhone → Perception Lab."
        }
      } catch { self.fail(error) }
    }
  }
  func refreshRuns() {
    let root = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    runs =
      ((try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.creationDateKey]))
      ?? []).filter { $0.lastPathComponent.hasPrefix("run-") }.sorted {
        ((try? $0.resourceValues(forKeys: [.creationDateKey]))?.creationDate ?? .distantPast)
          > ((try? $1.resourceValues(forKeys: [.creationDateKey]))?.creationDate ?? .distantPast)
      }
  }
  private func log(_ value: [String: Any]) {
    do { try recorder?.sensor(value) } catch { fail(error) }
  }
  private func fail(_ error: Error) {
    DispatchQueue.main.async { self.status = error.localizedDescription }
  }
  func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
    for l in locations where l.horizontalAccuracy >= 0 {
      queue.async {
        self.log([
          "type": "gps", "wall_time": l.timestamp.timeIntervalSince1970,
          "received_t": ProcessInfo.processInfo.systemUptime, "latitude": l.coordinate.latitude,
          "longitude": l.coordinate.longitude, "altitude": l.altitude,
          "accuracy": l.horizontalAccuracy,
        ])
      }
    }
  }
  func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) { fail(error) }
  func session(_ session: ARSession, didFailWithError error: Error) { fail(error) }
  func sessionWasInterrupted(_ session: ARSession) {
    queue.async {
      self.filters = []
      self.lastTime = nil
      self.lastMeasurement = nil
    }
    DispatchQueue.main.async {
      self.tracking = "Interrupted"
      self.marker?.isEnabled = false
    }
  }
  func sessionInterruptionEnded(_ session: ARSession) {
    queue.async {
      self.segment = UUID().uuidString
      self.origin = nil
      self.filters = []
      self.lastTime = nil
      self.request = nil
    }
    DispatchQueue.main.async { self.status = "Session resumed: select the book again." }
  }
  func session(_ session: ARSession, didUpdate frame: ARFrame) {
    // One frame in flight: slow neural inference cannot grow an unbounded queue.
    // This gate runs only on captureQueue; algorithm state stays on queue.
    guard !busy, frame.timestamp - lastProcessed >= 0.1 else {
      skipped += 1
      return
    }
    busy = true
    lastProcessed = frame.timestamp
    let skippedCount = skipped
    queue.async {
      self.process(frame, skippedCount: skippedCount)
      self.captureQueue.async { self.busy = false }
    }
  }
  private func process(_ frame: ARFrame, skippedCount: Int) {
    let start = ProcessInfo.processInfo.systemUptime
    let normal: Bool
    if case .normal = frame.camera.trackingState { normal = true } else { normal = false }
    if origin == nil && normal { origin = frame.camera.transform }
    let T = settings.tripod ? origin ?? frame.camera.transform : frame.camera.transform
    var extra: [String: Any] = [
      "segment": segment, "tracking": String(describing: frame.camera.trackingState),
      "features": frame.rawFeaturePoints?.points.count ?? 0, "skipped": skippedCount,
      "settings": settings.dictionary,
    ]
    var tracked: VNDetectedObjectObservation?
    var depth: DepthSample?
    var world: SIMD3<Float>?
    var velocity: Double?
    var comparisonRaw: [Double]?
    var comparisonFiltered: [Double]?
    var neuralResult: MLMultiArray?
    do {
      if settings.neural, let model = neural {
        neuralResult = try model.predict(frame.capturedImage)
      }
      if let req = request {
        try sequence.perform([req], on: frame.capturedImage, orientation: .up)
        if let o = req.results?.first as? VNDetectedObjectObservation, o.confidence >= 0.5 {
          tracked = o
          req.inputObservation = o
          let b = o.boundingBox
          extra["box"] = [b.minX, 1 - b.maxY, b.width, b.height]
          extra["confidence"] = o.confidence
          if settings.useNeuralMetric {
            if let result = neuralResult, let calibration = neuralCalibration {
              depth = DepthProvider.calibratedNeural(result, box: b, calibration: calibration)
              extra["neural_calibration"] = calibration
            }
          } else if settings.lidar {
            depth = DepthProvider.lidar(frame, box: b)
          }
          if let d = depth, normal {
            let k = frame.camera.intrinsics
            let res = frame.camera.imageResolution
            let p = Geometry.cameraPoint(
              u: b.midX * res.width, v: (1 - b.midY) * res.height, depth: Double(d.meters),
              fx: Double(k[0][0]), fy: Double(k[1][1]), cx: Double(k[2][0]), cy: Double(k[2][1]))
            let q = T * SIMD4(Float(p.x), Float(p.y), Float(p.z), 1)
            let raw = [Double(q.x), Double(q.y), Double(q.z)]
            if filters.isEmpty || frame.timestamp - (lastMeasurement ?? frame.timestamp) > 0.5 {
              filters = raw.map { AxisFilter($0) }
              lastTime = nil
            }
            if let previous = lastTime {
              for i in 0..<3 {
                filters[i].step(
                  dt: frame.timestamp - previous, measurement: raw[i],
                  sigma: settings.measurementSigma)
              }
            }
            lastTime = frame.timestamp
            lastMeasurement = frame.timestamp
            comparisonRaw = raw
            comparisonFiltered = filters.map(\.position)
            let out = settings.filtering ? filters.map(\.position) : raw
            world = SIMD3(Float(out[0]), Float(out[1]), Float(out[2]))
            velocity = sqrt(filters.reduce(0) { $0 + $1.velocity * $1.velocity })
            extra["raw_position"] = raw
            extra["position"] = out
            extra["velocity"] = filters.map(\.velocity)
            extra["variance"] = filters.map(\.variance)
            extra["sample_pixels"] = d.pixels
          }
        } else {
          request = nil
        }
      }
      extra["lidar_present"] = frame.sceneDepth != nil
      extra["neural_ran"] = neuralResult != nil
      extra["processing_ms"] = (ProcessInfo.processInfo.systemUptime - start) * 1000
      try recorder?.frame(frame, extra: extra, neural: neuralResult)
    } catch { fail(error) }
    processed += 1
    let b = tracked?.boundingBox
    let conf = tracked?.confidence ?? 0
    let count = processed
    let transform = frame.displayTransform(for: orientation, viewportSize: viewport)
    let displayBox = b.map {
      CGRect(x: $0.minX, y: 1 - $0.maxY, width: $0.width, height: $0.height).applying(transform)
    }
    let image = neuralResult.flatMap { NeuralDepth.preview($0) }
    let lidarImage = frame.sceneDepth.flatMap { try? NeuralDepth.array($0.depthMap) }.flatMap {
      NeuralDepth.preview($0, metricDepth: true)
    }
    let availability =
      "LiDAR frame: \(frame.sceneDepth == nil ? "no" : "yes") · neural result: \(neuralResult == nil ? "no" : "yes")"
    let elapsed = (ProcessInfo.processInfo.systemUptime - start) * 1000
    let chartRaw = comparisonRaw
    let chartFiltered = comparisonFiltered
    let chartSegment = segment
    let position = frame.camera.transform.columns.3
    let angles = frame.camera.eulerAngles * 180 / Float.pi
    let cameraRotation = simd_quatf(frame.camera.transform)
    DispatchQueue.main.async {
      // Keep raw and filtered samples paired, and never bridge missing tracking.
      if let raw = chartRaw, let filtered = chartFiltered {
        if self.comparisonLast == nil || frame.timestamp - (self.comparisonLast ?? 0) > 0.5
          || self.comparisonSegment != chartSegment {
          self.comparisonInterval += 1
        }
        let elapsed = frame.timestamp - self.plotOrigin
        for (i, axis) in ["X", "Y", "Z"].enumerated() {
          self.positionComparison.append(PlotPoint(time: elapsed, value: raw[i], axis: "Raw " + axis, interval: self.comparisonInterval))
          self.positionComparison.append(PlotPoint(time: elapsed, value: filtered[i], axis: "Filtered " + axis, interval: self.comparisonInterval))
        }
        self.positionComparison = Array(self.positionComparison.suffix(1200))
        self.comparisonLast = frame.timestamp
        self.comparisonSegment = chartSegment
      } else {
        self.comparisonLast = nil
      }
      self.displayMapping = transform
      self.sensorStatus = availability
      self.box = displayBox
      self.confidence = conf
      self.latency = elapsed
      self.frames = count
      self.dropped = skippedCount
      self.tracking = String(describing: frame.camera.trackingState)
      self.pose =
        String(format: "Camera %.2f, %.2f, %.2f m", position.x, position.y, position.z)
        + String(format: "\nRotation %.0f°, %.0f°, %.0f°", angles.x, angles.y, angles.z)
      self.preview = image
      self.lidarPreview = lidarImage
      if let p = world {
        self.object = String(
          format: "Surface %.2f, %.2f, %.2f m · %.2f m/s", p.x, p.y, p.z, velocity ?? 0)
        if self.marker == nil {
          let anchor = AnchorEntity(world: SIMD3<Float>.zero)
          anchor.addChild(
            ModelEntity(
              mesh: .generateSphere(radius: 0.018),
              materials: [SimpleMaterial(color: .cyan, isMetallic: false)]))
          let label = ModelEntity(
            mesh: .generateText("BOOK", extrusionDepth: 0.001, font: .systemFont(ofSize: 0.06)),
            materials: [SimpleMaterial(color: .white, isMetallic: false)])
          label.name = "book-label"
          label.position = SIMD3(0.03, 0.03, 0)
          anchor.addChild(label)
          self.view.scene.addAnchor(anchor)
          self.marker = anchor
        }
        self.marker?.position = p
        self.marker?.isEnabled = true
        self.marker?.findEntity(named: "book-label")?.orientation = cameraRotation
      } else {
        self.marker?.isEnabled = false
        self.object =
          tracked == nil
          ? "Tracking lost — select book" : "2D tracking only — no valid metric depth/pose"
      }
      if let v = velocity {
        self.speed.append(PlotPoint(time: frame.timestamp - self.plotOrigin, value: v, interval: self.comparisonInterval))
        self.speed = Array(self.speed.suffix(200))
      }
    }
  }
}
