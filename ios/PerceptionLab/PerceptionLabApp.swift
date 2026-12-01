import Charts
import RealityKit
import SwiftUI
import UniformTypeIdentifiers

@main struct PerceptionLabApp: App {
  var body: some Scene { WindowGroup { LabScreen() } }
}
struct CameraView: UIViewRepresentable {
  let session: LabSession
  func makeUIView(context: Context) -> ARView { session.view }
  func updateUIView(_ uiView: ARView, context: Context) {}
}
struct LabScreen: View {
  @StateObject private var session = LabSession()
  @State private var settings = LabSettings(), selecting: CGPoint?, selection: CGRect?
  @State private var panel = 0, importing = false, started = false, importingCalibration = false
  var body: some View {
    HStack(spacing: 0) {
      GeometryReader { geo in
        ZStack(alignment: .topLeading) {
          CameraView(session: session)
          if let b = session.box {
            Rectangle().stroke(.cyan, lineWidth: 2).frame(
              width: b.width * geo.size.width, height: b.height * geo.size.height
            ).position(x: b.midX * geo.size.width, y: b.midY * geo.size.height)
            Rectangle().stroke(.yellow, style: StrokeStyle(lineWidth: 1, dash: [4])).frame(
              width: b.width * geo.size.width / 2, height: b.height * geo.size.height / 2
            ).position(x: b.midX * geo.size.width, y: b.midY * geo.size.height)
          }
          if let r = selection {
            Rectangle().stroke(.white, lineWidth: 2).frame(width: r.width, height: r.height)
              .position(x: r.midX, y: r.midY)
          }
          VStack(alignment: .leading) {
            Text("PERCEPTION / LAB").font(.caption.monospaced()).bold()
            Text(session.object).font(.caption.monospaced())
            Text("Drag around book · yellow = depth samples").font(.caption2)
          }.padding(10).background(.black.opacity(0.65)).foregroundStyle(.white)
        }
        .contentShape(Rectangle())
        .gesture(
          DragGesture(minimumDistance: 4).onChanged { value in
            let p = value.startLocation
            let q = value.location
            selection = CGRect(
              x: min(p.x, q.x), y: min(p.y, q.y), width: abs(p.x - q.x), height: abs(p.y - q.y))
          }.onEnded { _ in
            if let rect = selection { session.select(rect, size: geo.size) }
            selection = nil
          })
      }
      VStack(alignment: .leading, spacing: 10) {
        Picker("Panel", selection: $panel) {
          Text("Run").tag(0)
          Text("Signals").tag(1)
          Text("Files").tag(2)
        }.pickerStyle(.segmented)
        ScrollView {
          VStack(alignment: .leading, spacing: 8) {
            if panel == 0 {
              Button(started ? "Restart settings" : "Start camera") {
                session.configure(settings)
                started = true
              }
              Toggle("Tripod: fixed camera pose", isOn: $settings.tripod)
              Toggle("LiDAR depth", isOn: $settings.lidar)
              Toggle("Neural depth (relative)", isOn: $settings.neural)
              Toggle("Position from calibrated neural depth", isOn: $settings.useNeuralMetric)
              Toggle("IMU logging", isOn: $settings.imu)
              Toggle("GPS logging", isOn: $settings.gps)
              Toggle("Filter position", isOn: $settings.filtering)
              Text(String(format: "Measurement uncertainty: %.3f m", settings.measurementSigma))
                .font(.caption)
              Slider(value: $settings.measurementSigma, in: 0.005...0.5)
              Toggle("Feature points", isOn: $settings.features)
              Button("Apply controls") {
                session.configure(settings)
                started = true
              }
              Button("Import Core ML depth model") {
                importingCalibration = false
                importing = true
              }
              Button("Import depth calibration JSON") {
                importingCalibration = true
                importing = true
              }
              Button(session.recording ? "Stop recording" : "Record experiment") {
                if session.recording { session.stopRecording() } else { session.startRecording() }
              }
              Button("Stop camera") {
                session.stop()
                started = false
              }
              Button("Reset world") { session.reset(settings) }
              Text(
                "Controls affect our pipeline. ARKit still uses internal visual-inertial tracking."
              ).font(.caption)
            } else if panel == 1 {
              Text(session.pose).font(.caption.monospaced())
              Text(session.tracking).font(.caption)
              Text(session.sensorStatus).font(.caption2)
              Text(
                String(
                  format: "%.0f ms · %d processed / %d skipped", session.latency, session.frames,
                  session.dropped)
              ).font(.caption.monospaced())
              plot("Acceleration incl. gravity · m/s²", session.acceleration)
              plot("Angular rate · rad/s", session.rotation)
              plot("Filtered surface speed · m/s", session.speed)
              if let image = session.lidarPreview {
                Image(uiImage: image).resizable().scaledToFit()
                Text("LiDAR depth · brighter = farther · display normalized").font(.caption2)
              }
              if let image = session.preview {
                Image(uiImage: image).resizable().scaledToFit()
                Text("Neural inverse depth · brighter = nearer · not meters").font(.caption2)
              }
            } else {
              Text(
                "Copy a run folder using Files or Finder file sharing. It contains images, depth, camera poses, IMU and settings."
              ).font(.caption)
              ForEach(session.runs, id: \.self) { url in
                ShareLink(item: url) { Text(url.lastPathComponent).font(.caption.monospaced()) }
              }
              Button("Refresh files") { session.refreshRuns() }
            }
            Divider()
            Text(session.status).font(.caption).foregroundStyle(.secondary)
          }
        }
      }.padding(12).frame(width: 300).background(Color(.secondarySystemBackground))
    }.fileImporter(isPresented: $importing, allowedContentTypes: [.folder, .item]) { result in
      if case .success(let url) = result {
        if importingCalibration { session.loadCalibration(url) } else { session.loadModel(url) }
      }
    }
  }
  private func plot(_ title: String, _ points: [PlotPoint]) -> some View {
    VStack(alignment: .leading) {
      Text(title).font(.caption2)
      Chart(points) { p in
        LineMark(x: .value("Time", p.time), y: .value("Value", p.value)).foregroundStyle(
          by: .value("Axis", p.axis))
      }.frame(height: 70)
    }
  }
}
