import "./style.css";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// Acquisition timestamps drive every view. Playback only chooses an index; it
// never changes estimator time or interpolates absent model predictions.
const $ = (id) => document.getElementById(id);
const state = {
  library: null,
  run: null,
  frames: [],
  index: 0,
  layer: "image",
  axis: 0,
  playing: false,
  results: {},
};
const names = {
  openvins: "OpenVINS replay",
  segment: "Foreground mask",
  body: "Body pose",
  hands: "Hand pose",
};
const colors = ["#8ab9ed", "#efb573", "#77cfbe"];
async function api(path, body) {
  const response = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail),
    );
  return data;
}
function notice(message) {
  $("notice").textContent = message;
  $("notice").hidden = false;
  clearTimeout(notice.timer);
  notice.timer = setTimeout(() => ($("notice").hidden = true), 8000);
}
const guarded =
  (fn) =>
  async (...args) => {
    try {
      await fn(...args);
    } catch (e) {
      notice(e.message);
    }
  };
const clock = (s) =>
  `${Math.floor(s / 60)}:${(s % 60).toFixed(2).padStart(5, "0")}`;
const asset = (id, name) =>
  `/api/jobs/${id}/assets/${encodeURIComponent(name)}`;
function element(tag, text, className) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}
async function library() {
  state.library = await api("library");
  $("runs").replaceChildren();
  for (const run of state.library.runs) {
    const button = element(
      "button",
      "",
      "run-button" + (run.id === state.run?.id ? " selected" : ""),
    );
    button.title = run.path;
    button.append(
      element("strong", run.name),
      element(
        "span",
        `${run.kind === "phone" ? "iPhone" : run.kind === "synthetic" ? "Synthetic" : "EuRoC"} · ${Math.round(run.duration)} s · ${run.count} frames`,
      ),
    );
    button.onclick = guarded(() => selectRun(run.id));
    $("runs").append(button);
  }
  if (!state.library.runs.length)
    $("runs").append(element("p", "Add a recording folder to begin.", "hint"));
  renderJobs();
}
let selectionVersion = 0;
async function selectRun(id) {
  const version = ++selectionVersion;
  const data = await api("runs/" + id);
  if (version !== selectionVersion) return;
  state.run = data.meta;
  state.frames = data.frames;
  state.index = 0;
  state.playing = false;
  state.results = {};
  $("runName").textContent = data.meta.name;
  $("runType").textContent =
    `${data.meta.kind === "phone" ? "iPhone capture" : data.meta.kind === "synthetic" ? "Synthetic test recording" : "EuRoC benchmark"} · ${data.meta.width} × ${data.meta.height} · ${data.meta.fps.toFixed(1)} fps`;
  $("scrub").max = data.frames.length - 1;
  $("duration").textContent = clock(data.meta.duration);
  $("startFrame").value = 0;
  $("stopFrame").value = data.meta.calibrated_profile
    ? data.meta.count
    : Math.min(data.meta.count, 300);
  $("captureSettings").textContent = JSON.stringify(
    data.meta.settings,
    null,
    2,
  );
  $("trajectorySource").value =
    data.meta.kind === "euroc" ? "openvins" : "phone";
  $("imageStage").style.aspectRatio = `${data.meta.width}/${data.meta.height}`;
  $("annotations").setAttribute(
    "viewBox",
    `0 0 ${data.meta.width} ${data.meta.height}`,
  );
  // Restore the latest result for each processor without applying it to another run.
  for (const kind of Object.keys(names)) {
    const job = state.library.jobs
      .filter(
        (j) =>
          j.run === id && j.kind === kind && j.status.startsWith("completed"),
      )
      .sort((a, b) => b.created - a.created)[0];
    if (job) {
      const result = await api("jobs/" + job.id);
      if (version !== selectionVersion) return;
      state.results[kind] = result;
    }
  }
  configure();
  renderFrame();
  rebuildScene();
  await library();
}
function configure() {
  const kind = $("processor").value,
    vio = kind === "openvins";
  $("processorHint").textContent = vio
    ? "Replay camera + IMU with measured calibration. Feature tracks are the real tracker output."
    : kind === "segment"
      ? "Apple Vision foreground instances. This is a foreground mask, not a named-object detector."
      : "Apple Vision 2D keypoints. Confidence filtering hides uncertain points; IDs are not tracked across frames.";
  $("strideLabel").hidden = vio;
  $("calibrationLabel").hidden = !vio || !!state.run?.calibrated_profile;
  $("calibrationHint").textContent = vio
    ? state.run?.calibrated_profile
      ? "Published EuRoC calibration is available. No ground truth enters the estimator."
      : "iPhone replay needs a measured camera–IMU calibration descriptor. Raw video alone is insufficient."
    : "Sparse processing leaves unprocessed frames empty; it does not reuse stale predictions.";
  $("runJob").textContent = "Run " + names[kind];
  $("runJob").disabled =
    !state.run ||
    !state.library?.workers[vio ? "openvins" : "vision"] ||
    (vio && !state.run?.calibrated_profile && !$("calibration").value.trim());
  $("runWarning").textContent =
    state.library && !state.library.workers[vio ? "openvins" : "vision"]
      ? "Worker is not installed. Run desktop/setup.sh and read the desktop guide."
      : "";
}
function renderFrame() {
  if (!state.run) return;
  const f = state.frames[state.index],
    base = `/api/runs/${state.run.id}/frames/${state.index}/`;
  $("scrub").value = state.index;
  $("time").textContent = clock(f.time);
  $("play").textContent = state.playing ? "Ⅱ" : "▶";
  $("frameImage").src = base + "image";
  $("depthImage").style.display = "none";
  $("annotations").replaceChildren();
  let note = `Frame ${state.index} · ${clock(f.time)}`;
  const kind = state.layer;
  if (kind === "depth" || kind === "neural") {
    if (f[kind]) {
      $("depthImage").src = base + kind;
      $("depthImage").style.display = "block";
      note +=
        kind === "depth"
          ? " · Near bright · 0–4 m"
          : " · Relative model output · frame-normalized";
    } else note += " · No recorded depth on this frame";
  } else if (kind !== "image") {
    const result = state.results[kind],
      row = result?.frames.find((r) => r.index === state.index);
    if (row?.error) note += " · " + row.error;
    else if (row) {
      if (kind === "segment" && row.mask) {
        $("depthImage").src = asset(result.job.id, row.mask);
        $("depthImage").style.display = "block";
      }
      if (kind === "openvins" && row.image)
        $("frameImage").src = asset(result.job.id, row.image);
      if (kind === "body" || kind === "hands")
        drawPose(row[kind === "body" ? "people" : "hands"] || [], kind);
      note += " · " + names[kind];
      if (kind === "segment" && !row.mask) note += " · No foreground found";
    } else note += " · No processed result for this frame";
  }
  $("depthImage").style.opacity = $("opacity").value;
  $("frameNote").textContent = note;
  $("readout").replaceChildren(
    element("span", `Tracking: ${f.tracking || "dataset"}`),
    element("span", `Segment: ${f.segment ?? "—"}`),
    element(
      "span",
      `Object confidence: ${Number.isFinite(f.confidence) ? f.confidence.toFixed(2) : "—"}`,
    ),
  );
  drawPlot();
  updateMarkers();
}
function drawPose(people, kind) {
  // Vision uses normalized bottom-left coordinates. The Swift worker flips y
  // once into image coordinates, so SVG and the recorded image share axes.
  const w = state.run.width,
    h = state.run.height,
    ns = "http://www.w3.org/2000/svg";
  for (const person of people) {
    const points = person.points || person;
    const entries = Array.isArray(points)
      ? points
      : Object.entries(points).map(([name, p]) => ({ name, ...p }));
    const good = entries.filter((p) => p.confidence >= 0.3);
    const byName = Object.fromEntries(good.map((p) => [p.name, p]));
    const chains =
      kind === "hands"
        ? [
            ["VNHLKWRI", "VNHLKTCMC", "VNHLKTMP", "VNHLKTIP", "VNHLKTTIP"],
            ...["I", "M", "R", "P"].map((f) => [
              "VNHLKWRI",
              ...["MCP", "PIP", "DIP", "TIP"].map((j) => "VNHLK" + f + j),
            ]),
          ]
        : [
            ["head_joint", "neck_1_joint", "root"],
            ...["left", "right"].flatMap((side) => [
              [
                "neck_1_joint",
                side + "_shoulder_1_joint",
                side + "_forearm_joint",
                side + "_hand_joint",
              ],
              [
                "root",
                side + "_upLeg_joint",
                side + "_leg_joint",
                side + "_foot_joint",
              ],
            ]),
          ];
    for (const chain of chains)
      for (let i = 1; i < chain.length; i++) {
        const a = byName[chain[i - 1]],
          b = byName[chain[i]];
        if (!a || !b) continue;
        const line = document.createElementNS(ns, "line");
        for (const [key, value] of Object.entries({
          x1: a.x * w,
          y1: a.y * h,
          x2: b.x * w,
          y2: b.y * h,
          stroke: "#77efbc",
          "stroke-width": Math.max(2, w / 350),
        }))
          line.setAttribute(key, value);
        $("annotations").append(line);
      }
    for (const p of good) {
      const c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", p.x * w);
      c.setAttribute("cy", p.y * h);
      c.setAttribute("r", Math.max(3, w / 180));
      c.setAttribute("fill", "#77efbc");
      c.setAttribute("stroke", "#102b25");
      c.setAttribute("stroke-width", "2");
      $("annotations").append(c);
    }
  }
}
function renderJobs() {
  const jobs = (state.library?.jobs || [])
    .filter((j) => j.run === state.run?.id)
    .sort((a, b) => b.created - a.created);
  $("jobs").replaceChildren();
  $("jobCount").textContent = jobs.length;
  for (const j of jobs) {
    const box = element("div", "", "job"),
      header = element("header", "");
    header.append(element("strong", names[j.kind]));
    const view = element("button", "View");
    view.onclick = guarded(async () => {
      state.results[j.kind] = await api("jobs/" + j.id);
      setLayer(j.kind);
      if (j.kind === "openvins") {
        $("trajectorySource").value = "openvins";
        rebuildScene();
      }
    });
    header.append(view);
    box.append(header);
    box.append(
      element(
        "div",
        `${j.status.replaceAll("_", " ")} · ${j.done}/${j.total} frames`,
        "status",
      ),
    );
    if (j.status === "running" || j.status === "queued") {
      const progress = document.createElement("progress");
      progress.max = j.total;
      progress.value = j.done;
      box.append(progress);
      const cancel = element("button", "Cancel");
      cancel.onclick = guarded(async () => {
        await api(`jobs/${j.id}/cancel`, {});
        await library();
      });
      box.append(cancel);
    }
    if (j.error) box.append(element("p", j.error));
    const links = element("div", "", "job-links");
    for (const [label, file] of [
      ["Log", "worker.log"],
      ["Settings", "job.json"],
      ["Results", "frames.jsonl"],
      ...(j.kind === "openvins" ? [["Trajectory", "trajectory.csv"]] : []),
    ]) {
      const a = element("a", label);
      a.href = asset(j.id, file);
      a.target = "_blank";
      links.append(a);
    }
    box.append(links);
    $("jobs").append(box);
  }
}
function setLayer(kind) {
  state.layer = kind;
  document
    .querySelectorAll("[data-layer]")
    .forEach((b) => b.classList.toggle("active", b.dataset.layer === kind));
  renderFrame();
}
function seek(i) {
  state.index = Math.max(0, Math.min(state.frames.length - 1, i));
  renderFrame();
}
let last = 0,
  playTime = 0;
function tick(now) {
  requestAnimationFrame(tick);
  if (state.playing && state.run) {
    playTime += ((now - last) / 1000) * Number($("rate").value);
    let i = state.index;
    while (i + 1 < state.frames.length && state.frames[i + 1].time <= playTime)
      i++;
    if (i !== state.index) seek(i);
    if (i === state.frames.length - 1) {
      state.playing = false;
      renderFrame();
    }
  }
  last = now;
  controls.update();
  renderer.render(scene, camera);
}
// A small graph deliberately plots missing samples as gaps. Connecting across a
// tracking reset or long capture pause would suggest motion we never measured.
function series() {
  const mode = $("metric").value,
    a = state.axis;
  if ($("trajectorySource").value === "openvins") {
    const rows = state.results.openvins?.trajectory || [];
    let j = 0;
    return state.frames.map((f) => {
      while (j + 1 < rows.length && rows[j + 1].t <= f.t + 0.001) j++;
      const row = rows[j];
      return [
        row && Math.abs(row.t - f.t) < 0.02 && mode !== "relative"
          ? mode === "speed"
            ? Math.hypot(...row.velocity)
            : row.position[a]
          : null,
        null,
        null,
      ];
    });
  }
  return state.frames.map((f, i) => {
    if (mode === "relative")
      return [null, f.relative?.[a] ?? null, f.filtered_relative?.[a] ?? null];
    if (mode === "speed") {
      const prev = state.frames[i - 1],
        dt = prev ? f.t - prev.t : 0;
      const speed =
        prev?.camera &&
        f.camera &&
        dt > 0 &&
        dt <= 0.5 &&
        prev.segment === f.segment
          ? Math.hypot(...f.camera.map((x, j) => (x - prev.camera[j]) / dt))
          : null;
      return [speed, null, f.velocity ? Math.hypot(...f.velocity) : null];
    }
    return [
      f.camera?.[a] ?? null,
      f.object?.[a] ?? null,
      f.filtered?.[a] ?? null,
    ];
  });
}
function drawPlot() {
  const canvas = $("plot"),
    rect = canvas.getBoundingClientRect(),
    dpr = devicePixelRatio;
  canvas.width = rect.width * dpr;
  canvas.height = rect.height * dpr;
  const c = canvas.getContext("2d");
  c.scale(dpr, dpr);
  if (!state.run) return;
  const values = series(),
    flat = values.flat().filter(Number.isFinite);
  let low = flat.length ? Math.min(...flat) : 0,
    high = flat.length ? Math.max(...flat) : 1;
  if (high - low < 0.01) {
    low -= 0.05;
    high += 0.05;
  }
  const w = rect.width,
    h = rect.height,
    left = 53,
    right = w - 12,
    top = 10,
    bottom = h - 24;
  const x = (t) =>
      left + (t / Math.max(state.run.duration, 0.01)) * (right - left),
    y = (v) => bottom - ((v - low) / (high - low)) * (bottom - top);
  c.font = "11px -apple-system, sans-serif";
  if (!flat.length) {
    c.fillStyle = "#a4b0c0";
    c.fillText("No measurements for this signal / source", left + 12, top + 22);
  }
  for (let n = 0; n <= 4; n++) {
    let v = low + ((high - low) * n) / 4;
    c.strokeStyle = "#303a49";
    c.beginPath();
    c.moveTo(left, y(v));
    c.lineTo(right, y(v));
    c.stroke();
    c.fillStyle = "#a4b0c0";
    c.fillText(v.toFixed(2), 2, y(v) + 4);
    let t = (state.run.duration * n) / 4;
    c.fillText(t.toFixed(1), x(t) - 8, h - 5);
  }
  for (let k = 0; k < 3; k++) {
    c.strokeStyle = colors[k];
    c.lineWidth = 1.6;
    c.beginPath();
    let pen = false;
    values.forEach((row, i) => {
      const v = row[k],
        f = state.frames[i],
        prev = state.frames[i - 1];
      if (!Number.isFinite(v)) {
        pen = false;
        return;
      }
      if (!pen || (prev && (f.t - prev.t > 0.5 || f.segment !== prev.segment)))
        c.moveTo(x(f.time), y(v));
      else c.lineTo(x(f.time), y(v));
      pen = true;
    });
    c.stroke();
  }
  c.strokeStyle = "#fff8";
  c.beginPath();
  c.moveTo(x(state.frames[state.index].time), top);
  c.lineTo(x(state.frames[state.index].time), bottom);
  c.stroke();
  document.querySelector(".legend").innerHTML =
    $("trajectorySource").value === "openvins"
      ? "<i class=phone></i>OpenVINS · IMU origin"
      : "<i class=phone></i>Phone<i class=object></i>Raw object<i class=filtered></i>Filtered";
  $("plotUnits").textContent =
    $("metric").value === "speed"
      ? "World speed · m/s"
      : $("metric").value === "relative"
        ? `Camera ${"XYZ"[state.axis]} · meters`
        : `${$("trajectorySource").value === "openvins" ? "OpenVINS" : "ARKit"} world ${"XYZ"[state.axis]} · meters`;
}
// OpenVINS and ARKit use independent world frames. Display them separately until
// an explicit time/SE(3) alignment and camera-to-IMU lever arm are available.
const scene = new THREE.Scene();
scene.background = new THREE.Color("#121922");
const camera = new THREE.PerspectiveCamera(45, 1, 0.001, 10000);
camera.position.set(2, 2, 3);
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
$("scene").append(renderer.domElement);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
const lines = new THREE.Group();
scene.add(lines);
scene.add(new THREE.AxesHelper(0.4));
const markers = colors.map((color) => {
  const m = new THREE.Mesh(
    new THREE.SphereGeometry(0.025, 12, 8),
    new THREE.MeshBasicMaterial({ color }),
  );
  scene.add(m);
  return m;
});
function sceneSamples() {
  return $("trajectorySource").value === "openvins"
    ? (state.results.openvins?.trajectory || []).map((r) => ({
        t: r.t,
        points: [r.position, null, null],
      }))
    : state.frames.map((f) => ({
        t: f.t,
        segment: f.segment,
        points: [f.camera, f.object, f.filtered],
      }));
}
function rebuildScene() {
  while (lines.children.length) {
    const obj = lines.children[0];
    lines.remove(obj);
    obj.geometry.dispose();
    obj.material.dispose();
  }
  const samples = sceneSamples(),
    bounds = new THREE.Box3();
  for (let k = 0; k < 3; k++) {
    const vertices = [];
    samples.forEach((s, i) => {
      const p = s.points[k],
        prev = samples[i - 1];
      if (p) bounds.expandByPoint(new THREE.Vector3(...p));
      if (
        p &&
        prev?.points[k] &&
        s.t - prev.t <= 0.5 &&
        s.segment === prev.segment
      )
        vertices.push(...prev.points[k], ...p);
    });
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(vertices, 3),
    );
    lines.add(
      new THREE.LineSegments(
        geometry,
        new THREE.LineBasicMaterial({ color: colors[k] }),
      ),
    );
  }
  if (!bounds.isEmpty()) {
    const center = bounds.getCenter(new THREE.Vector3()),
      size = Math.max(bounds.getSize(new THREE.Vector3()).length(), 0.5);
    controls.target.copy(center);
    camera.position.copy(center).add(new THREE.Vector3(size, size * 0.7, size));
    camera.far = Math.max(100, size * 20);
    camera.updateProjectionMatrix();
    markers.forEach((m) => m.scale.setScalar((size * 0.025) / 0.025));
  }
  drawPlot();
  $("sceneNote").textContent =
    $("trajectorySource").value === "openvins"
      ? "OpenVINS world · IMU origin · meters"
      : "ARKit local world · phone and object · meters";
  updateMarkers();
}
function updateMarkers() {
  if (!state.run) return;
  const t = state.frames[state.index].t,
    samples = sceneSamples();
  let best = null;
  for (const s of samples) {
    if (s.t > t + 0.001) break;
    best = s;
  }
  markers.forEach((m, i) => {
    const p = best && Math.abs(best.t - t) < 0.2 ? best.points[i] : null;
    m.visible = !!p;
    if (p) m.position.set(...p);
  });
}
new ResizeObserver(() => {
  const box = $("scene").getBoundingClientRect();
  if (box.width && box.height) {
    renderer.setSize(box.width, box.height);
    camera.aspect = box.width / box.height;
    camera.updateProjectionMatrix();
  }
  drawPlot();
}).observe($("scene"));
new ResizeObserver(drawPlot).observe($("plot"));
$("layers").onclick = (e) => {
  if (e.target.dataset.layer) setLayer(e.target.dataset.layer);
};
$("opacity").oninput = renderFrame;
$("scrub").oninput = () => {
  state.playing = false;
  seek(Number($("scrub").value));
};
$("play").onclick = () => {
  if (!state.run) return;
  if (state.index === state.frames.length - 1) seek(0);
  state.playing = !state.playing;
  playTime = state.frames[state.index].time;
  renderFrame();
};
$("back").onclick = () => seek(state.index - 1);
$("next").onclick = () => seek(state.index + 1);
$("metric").onchange = drawPlot;
$("axis").onclick = () => {
  state.axis = (state.axis + 1) % 3;
  $("axis").textContent = "XYZ"[state.axis];
  drawPlot();
};
$("plot").onclick = (e) => {
  if (!state.run) return;
  const rect = $("plot").getBoundingClientRect(),
    t =
      Math.max(0, (e.clientX - rect.left - 53) / (rect.width - 65)) *
      state.run.duration;
  const i = state.frames.findIndex((f) => f.time >= t);
  seek(i < 0 ? state.frames.length - 1 : i);
};
$("trajectorySource").onchange = () => {
  rebuildScene();
  drawPlot();
};
for (const [id, cls] of [
  ["toggleScene", "hide-scene"],
  ["toggleInspector", "hide-inspector"],
])
  $(id).onclick = () => {
    document.body.classList.toggle(cls);
    $(id).setAttribute("aria-pressed", !document.body.classList.contains(cls));
  };
$("fullImage").onclick = guarded(() => $("imageStage").requestFullscreen());
$("processor").onchange = configure;
$("calibration").oninput = configure;
$("runJob").onclick = guarded(async () => {
  const kind = $("processor").value;
  await api("jobs", {
    run: state.run.id,
    kind,
    start: Number($("startFrame").value),
    stop: Number($("stopFrame").value),
    stride: kind === "openvins" ? 1 : Number($("stride").value),
    calibration: $("calibration").value.trim(),
  });
  await library();
  notice("Processing queued. You can keep reviewing the recording.");
});
$("refresh").onclick = guarded(async () => {
  await api("refresh", {});
  await library();
  notice("Recording library refreshed.");
});
$("import").onclick = () => $("importDialog").showModal();
$("cancelImport").onclick = () => $("importDialog").close();
$("importForm").onsubmit = guarded(async (e) => {
  e.preventDefault();
  const run = await api("import", { path: $("importPath").value });
  $("importDialog").close();
  await library();
  await selectRun(run.id);
});
$("learn").onclick = () => $("learnDialog").showModal();
$("closeLearn").onclick = () => $("learnDialog").close();
await guarded(async () => {
  await library();
  if (state.library.runs.length) await selectRun(state.library.runs[0].id);
})();
requestAnimationFrame(tick);
setInterval(
  guarded(async () => {
    if (
      state.library?.jobs.some((j) => ["queued", "running"].includes(j.status))
    ) {
      await library();
    }
  }),
  2000,
);
