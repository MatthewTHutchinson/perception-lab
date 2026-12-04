import Charts
import RealityKit
import SwiftUI
import UniformTypeIdentifiers

@main struct PerceptionLabApp: App {
  var body: some SwiftUI.Scene { WindowGroup { LabScreen() } }
}

/// ARKit images keep their sensor orientation. Layout supplies the actual screen
/// orientation and viewport so selection, boxes and depth use the same transform.
final class CameraContainer: UIView {
  let session: LabSession
  init(_ session: LabSession) {
    self.session = session
    super.init(frame: .zero)
    addSubview(session.view)
  }
  required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }
  override func layoutSubviews() {
    super.layoutSubviews()
    session.view.frame = bounds
    session.updateViewport(bounds.size, orientation: window?.windowScene?.interfaceOrientation ?? .portrait)
  }
}
struct CameraView: UIViewRepresentable {
  let session: LabSession
  func makeUIView(context: Context) -> CameraContainer { CameraContainer(session) }
  func updateUIView(_ view: CameraContainer, context: Context) { view.setNeedsLayout() }
}

/// Draw in normalized image coordinates, then apply ARKit's crop/rotation and
/// scale to screen pixels. Stretching a raw depth image would misalign it.
final class DepthCanvas: UIView {
  var image: UIImage?
  override func layoutSubviews() {
    super.layoutSubviews()
    setNeedsDisplay()
  }
  var mapping = CGAffineTransform.identity
  override func draw(_ rect: CGRect) {
    guard let image, let context = UIGraphicsGetCurrentContext() else { return }
    context.saveGState()
    context.scaleBy(x: bounds.width, y: bounds.height)
    context.concatenate(mapping)
    image.draw(in: CGRect(x: 0, y: 0, width: 1, height: 1))
    context.restoreGState()
  }
}
struct DepthView: UIViewRepresentable {
  let image: UIImage?
  let mapping: CGAffineTransform
  func makeUIView(context: Context) -> DepthCanvas {
    let view = DepthCanvas(); view.isOpaque = false; view.backgroundColor = .clear
    view.contentMode = .redraw
    view.isUserInteractionEnabled = false
    return view
  }
  func updateUIView(_ view: DepthCanvas, context: Context) {
    view.image = image; view.mapping = mapping; view.setNeedsDisplay()
  }
}

struct LabScreen: View {
  @StateObject private var session = LabSession()
  @State private var settings = LabSettings()
  @State private var selection: CGRect?
  @State private var showSettings = false
  @State private var showFiles = false
  @State private var showSignals = false
  @State private var metric = "Position"
  @State private var axis = "X"
  @State private var positionLayout = "Together"
  @State private var depthMode = "Overlay"
  @State private var depthSource = "LiDAR"
  @State private var depthOpacity = 0.85
  @State private var importing = false
  @State private var importingCalibration = false
  @State private var started = false
  private var depthImage: UIImage? { depthSource == "LiDAR" ? session.lidarPreview : session.preview }

  var body: some View {
    GeometryReader { outer in
      VStack(spacing: 0) {
        ZStack(alignment: .bottom) {
          let layout = outer.size.width > outer.size.height
            ? AnyLayout(HStackLayout(spacing: 2)) : AnyLayout(VStackLayout(spacing: 2))
          layout {
            camera
            if depthMode == "Split" {
              ZStack {
                Color.black
                DepthView(image: depthImage, mapping: session.displayMapping)
              }
            }
          }
          if showSignals {
            signals.padding(10).frame(maxWidth: 520)
          }
        }.clipped()
        controls
      }.background(Color(.systemBackground))
    }
    .onChange(of: depthSource) { _, source in
      // Choosing a display must not silently change capture settings mid-run.
      if source == "Neural" && !session.neuralProcessingEnabled { showSettings = true }
    }
    .sheet(isPresented: $showSettings) {
      NavigationStack {
        Form {
          if depthSource == "Neural" && !session.neuralProcessingEnabled {
            Section("Enable the neural preview") {
              Text("Neural is selected for display, but processing is off. Enable it to generate a depth map. This also adds neural inference to capture and may slow updates.")
              if session.recording {
                Text("Save the current recording first, then enable neural processing.")
              } else {
                Button("Enable neural depth and apply") {
                  settings.neural = true
                  session.configure(settings); started = true; showSettings = false
                }
              }
            }
          }
          Section("Capture") {
            Toggle("Camera fixed on tripod", isOn: $settings.tripod)
            Text(settings.tripod ? "Keep the phone still. Turn this off before moving the camera." : "ARKit camera motion is used to compensate object position.").font(.caption)
            Toggle("LiDAR depth", isOn: $settings.lidar)
            Text("Uses the phone’s depth sensor for surface distance in meters. Saves depth and confidence maps while recording; also supplies the grayscale preview.").font(.caption).foregroundStyle(.secondary)
            Toggle("Neural depth processing", isOn: $settings.neural)
            Text("Runs the image-based depth model. Saves relative inverse-depth maps while recording. Does not change object position unless calibrated neural position is enabled. Currently slows capture.").font(.caption).foregroundStyle(.secondary)
            Toggle("Use calibrated neural position", isOn: $settings.useNeuralMetric)
            Text("Replaces LiDAR distance in the object-position calculation with calibrated neural depth. Requires neural processing and an imported calibration. Otherwise no metric object estimate is available.").font(.caption).foregroundStyle(.secondary)
            Toggle("Filter displayed position", isOn: $settings.filtering)
            Text("Shows the constant-velocity Kalman estimate instead of raw position. Raw positions are still saved. The live comparison shows both; recorded position follows this switch.").font(.caption).foregroundStyle(.secondary)
            Toggle("IMU logging", isOn: $settings.imu)
            Text("Records accelerometer and gyroscope samples and feeds their charts. Turning this off does not disable ARKit’s internal IMU use.").font(.caption).foregroundStyle(.secondary)
            Toggle("GPS logging", isOn: $settings.gps)
            Text("Records outdoor location and accuracy when permitted. GPS is not fused into the current object-position estimate.").font(.caption).foregroundStyle(.secondary)
            Toggle("Feature points", isOn: $settings.features)
            Text("Displays ARKit’s tracked scene features. This is a visual aid, not object detection; it does not change our estimator.").font(.caption).foregroundStyle(.secondary)
            Text(String(format: "Measurement uncertainty: %.3f m", settings.measurementSigma))
            Slider(value: $settings.measurementSigma, in: 0.005...0.5)
            Text("Assumed measurement noise, not measured accuracy. Larger values give the motion prediction more weight; smaller values follow measurements more closely.").font(.caption).foregroundStyle(.secondary)
            Button("Apply capture settings") { session.configure(settings); started = true; showSettings = false }
          }.disabled(session.recording)
          if session.recording { Text("Stop recording to change capture settings.") }
          Section("Depth display") {
            Picker("Source", selection: $depthSource) { Text("LiDAR").tag("LiDAR"); Text("Neural").tag("Neural") }
            Picker("View", selection: $depthMode) { ForEach(["Off", "Overlay", "Split"], id: \.self) { Text($0) } }
            Slider(value: $depthOpacity, in: 0.15...1.0) { Text("Overlay opacity") }
            Text("Near objects are bright; far objects are dark. LiDAR shows 0–4 meters (black beyond 4 m or where depth is missing). Neural brightness is relative and normalized per frame.").font(.caption)
          }
          Section("Reading the charts") {
            Text("Horizontal: elapsed seconds in a rolling 10-second window. Vertical: the selected quantity. X/Y/Z are separate colored traces; position axes belong to the ARKit world, while acceleration and rotation use phone sensor axes.")
            Text("Position is the sampled surface point, not the object’s center. Speed is estimated translational speed. Acceleration includes gravity, so a still phone reads about 9.81 m/s² along gravity. Rotation is angular velocity in rad/s, not an orientation angle.")
            Text("Missing tracking breaks position lines. With neural processing enabled, slow updates currently reset the filter frequently; speed and smoothing are not reliable in that mode yet.")
          }.font(.caption)
          Section("Models") {
            Button("Import depth model") { importingCalibration = false; importing = true }
            Button("Import depth calibration") { importingCalibration = true; importing = true }
          }.disabled(session.recording)
          Section {
            Button("Reset world") { session.reset(settings) }
            Button("Stop camera") { session.stop(); started = false; showSettings = false }
          }.disabled(session.recording || !started)
          Section("Status") { Text(session.status); Text(session.sensorStatus) }
        }.navigationTitle("Settings").navigationBarTitleDisplayMode(.inline)
          .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { showSettings = false } } }
      }.presentationDetents([.medium, .large])
        .fileImporter(isPresented: $importing, allowedContentTypes: [.folder, .item]) { result in
          if case .success(let url) = result {
            if importingCalibration { session.loadCalibration(url) } else { session.loadModel(url) }
          }
        }
    }
    .sheet(isPresented: $showFiles) {
      NavigationStack {
        List {
          if session.runs.isEmpty { ContentUnavailableView("No recordings yet", systemImage: "waveform", description: Text("Saved experiments will appear here.")) }
          ForEach(session.runs, id: \.self) { url in
            ShareLink(item: url) {
              HStack(spacing: 12) {
                Image(systemName: "waveform.path").foregroundStyle(.blue)
                VStack(alignment: .leading, spacing: 4) {
                  Text(runDate(url)).font(.headline).lineLimit(1)
                  Text("Run " + url.lastPathComponent.replacingOccurrences(of: "run-", with: "").prefix(8)).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                Image(systemName: "square.and.arrow.up").accessibilityLabel("Share recording")
              }.padding(.vertical, 6)
            }.foregroundStyle(.primary)
          }
        }.navigationTitle("Recordings")
          .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { showFiles = false } } }
          .refreshable { session.refreshRuns() }
          .onAppear { session.refreshRuns() }
      }.presentationDetents([.large])
    }
  }

  private var camera: some View {
    GeometryReader { geo in
      ZStack {
        CameraView(session: session).allowsHitTesting(false)
        if depthMode == "Overlay" {
          DepthView(image: depthImage, mapping: session.displayMapping).frame(width: geo.size.width, height: geo.size.height).opacity(depthOpacity).allowsHitTesting(false)
        }
        if let b = session.box {
          Rectangle().stroke(.cyan, lineWidth: 2)
            .frame(width: b.width * geo.size.width, height: b.height * geo.size.height)
            .position(x: b.midX * geo.size.width, y: b.midY * geo.size.height)
            .allowsHitTesting(false)
        }
        if let r = selection {
          Rectangle().stroke(.white, lineWidth: 2).frame(width: r.width, height: r.height)
            .position(x: r.midX, y: r.midY).allowsHitTesting(false)
        }
      }.contentShape(Rectangle()).clipped()
        .gesture(DragGesture(minimumDistance: 4).onChanged { v in
          selection = CGRect(x: min(v.startLocation.x, v.location.x), y: min(v.startLocation.y, v.location.y), width: abs(v.location.x-v.startLocation.x), height: abs(v.location.y-v.startLocation.y))
        }.onEnded { _ in
          if let selection { session.select(selection, size: geo.size) }
          selection = nil
        })

    }
  }
  private var controls: some View {
    VStack(spacing: 5) {
      Text(!started ? "Start camera to select an object" : session.box == nil ? "Drag around your object to track it" : session.object)
        .font(.caption).lineLimit(2).foregroundStyle(.secondary)
      HStack {
        Button { showSettings = true } label: { Image(systemName: "slider.horizontal.3").frame(width: 44, height: 44) }.accessibilityLabel("Settings")
        Button { showSignals.toggle() } label: { Image(systemName: "waveform.path.ecg").frame(width: 44, height: 44) }.accessibilityLabel("Toggle signals").tint(showSignals ? .blue : .secondary)
        Menu {
          Picker("Depth view", selection: $depthMode) { ForEach(["Off", "Overlay", "Split"], id: \.self) { Text($0) } }
          Picker("Depth source", selection: $depthSource) { Text("LiDAR").tag("LiDAR"); Text("Neural").tag("Neural") }
        } label: { Image(systemName: "square.3.layers.3d").frame(width: 44, height: 44) }.accessibilityLabel("Depth display")
        Spacer(minLength: 0)
        Button {
          if !started { session.configure(settings); started = true }
          else if session.recording { session.stopRecording() }
          else { session.startRecording() }
        } label: {
          Label(!started ? "Start" : session.recording ? "Save" : "Record", systemImage: !started ? "camera" : session.recording ? "stop.fill" : "record.circle")
            .font(.headline).frame(minHeight: 36)
        }.buttonStyle(.borderedProminent).tint(session.recording ? .red : .blue)
        Spacer(minLength: 0)
        Button { showFiles = true } label: { Image(systemName: "folder").frame(width: 44, height: 44) }.accessibilityLabel("Recordings")
      }
    }.padding(.horizontal, 10).padding(.vertical, 5)
  }
  private var signals: some View {
    VStack(spacing: 6) {
      HStack(spacing: 6) {
        cycleButton("Signal", selection: $metric, options: ["Position", "Speed", "Acceleration", "Rotation"])
        Spacer(minLength: 0)
        if metric == "Position" {
          cycleButton("Position layout", selection: $positionLayout, options: ["Single", "Together"])
          if positionLayout == "Single" {
            cycleButton("Axis", selection: $axis, options: ["X", "Y", "Z"])
          }
        }
        Button { showSignals = false } label: { Image(systemName: "xmark.circle.fill").frame(width: 32,height: 32) }.accessibilityLabel("Hide signals")
      }
      if metric == "Position" {
        HStack(spacing: 8) {
          Text("Raw ┄").foregroundStyle(positionLayout == "Together" ? Color.primary : .orange)
          Text("Filtered ━").foregroundStyle(positionLayout == "Together" ? Color.primary : .blue)
          Spacer(minLength: 0)
          Text("Object · world \(positionLayout == "Single" ? axis : "X/Y/Z") · m").foregroundStyle(.secondary)
        }.font(.caption2)
        positionChart(axes: positionLayout == "Single" ? [axis] : ["X", "Y", "Z"],
                      combined: positionLayout == "Together", showTime: true).frame(height: 180)
        HStack(spacing: 12) {
          Text("Elapsed time (s)").foregroundStyle(.secondary)
          if positionLayout == "Together" {
            Spacer(minLength: 0)
            Text("● X").foregroundStyle(.cyan)
            Text("● Y").foregroundStyle(.green)
            Text("● Z").foregroundStyle(.purple)
          }
        }.font(.caption2)
      } else {
        let points = metric == "Speed" ? session.speed : metric == "Acceleration" ? session.acceleration : session.rotation
        let end = max(10, points.last?.time ?? 10)
        Chart(points.filter { $0.time >= end - 10 }) { p in
          LineMark(x: .value("Time (s)", p.time), y: .value("Value", p.value),
                   series: .value("Series", "\(p.axis)-\(p.interval)"))
            .foregroundStyle(by: .value("Axis", p.axis))
          PointMark(x: .value("Time (s)", p.time), y: .value("Value", p.value))
            .foregroundStyle(by: .value("Axis", p.axis)).symbolSize(6)
        }.chartXScale(domain: (end - 10)...end)
          .chartXAxisLabel("Elapsed time (s)").frame(height: 180)
      }
      if metric != "Position" {
        Text(metric == "Speed" ? "Object speed · world frame · m/s" : metric == "Acceleration" ? "Phone acceleration including gravity · m/s²" : "Phone angular rate · rad/s")
          .font(.caption2).foregroundStyle(.secondary)
      }
    }.padding(10).background(.black.opacity(0.12), in: RoundedRectangle(cornerRadius: 16))
  }
  /// One tap advances to the next choice. Keep the label compact but retain a
  /// full-height touch target and announce the next action to VoiceOver users.
  private func cycleButton(_ title: String, selection: Binding<String>, options: [String]) -> some View {
    let next = options[((options.firstIndex(of: selection.wrappedValue) ?? 0) + 1) % options.count]
    return Button { selection.wrappedValue = next } label: {
      HStack(spacing: 4) {
        Text(selection.wrappedValue).lineLimit(1).fixedSize(horizontal: true, vertical: false)
        Image(systemName: "arrow.triangle.2.circlepath").font(.system(size: 9))
      }.font(.caption.weight(.medium)).padding(.horizontal, 6).frame(minHeight: 44)
    }.buttonStyle(.plain).foregroundStyle(.blue)
      .accessibilityLabel(title).accessibilityValue(selection.wrappedValue)
      .accessibilityHint("Switch to " + next)
  }
  /// All position layouts share one time window; interval IDs keep tracking gaps
  /// disconnected. Color identifies axes in the combined view; dash identifies raw.
  private func positionChart(axes: [String], combined: Bool, showTime: Bool) -> some View {
    let end = max(10, session.positionComparison.last?.time ?? 10)
    let points = session.positionComparison.filter { axes.contains(String($0.axis.suffix(1))) && $0.time >= end - 10 }
    return Chart(points) { p in
      let raw = p.axis.hasPrefix("Raw")
      let color: Color = combined
        ? (p.axis.hasSuffix("X") ? .cyan : p.axis.hasSuffix("Y") ? .green : .purple)
        : (raw ? .orange : .blue)
      LineMark(x: .value("Time (s)", p.time), y: .value("Position (m)", p.value),
               series: .value("Interval", "\(p.axis)-\(p.interval)"))
        .foregroundStyle(color)
        .lineStyle(StrokeStyle(lineWidth: 1.5, dash: raw ? [3, 3] : []))
      PointMark(x: .value("Time (s)", p.time), y: .value("Position (m)", p.value))
        .foregroundStyle(color).symbolSize(7)
    }.chartLegend(.hidden)
      .chartXScale(domain: (end - 10)...end)
      .chartXAxis(showTime ? .visible : .hidden)
      // Limit tick density so close values remain legible.
      .chartYAxis { AxisMarks(values: .automatic(desiredCount: 3)) }
  }
  private func runDate(_ url: URL) -> String {
    let date = (try? url.resourceValues(forKeys: [.creationDateKey]))?.creationDate
    return date?.formatted(date: .abbreviated, time: .standard) ?? "Recording"
  }
}
