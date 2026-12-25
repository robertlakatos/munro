// Munro story demo player (T14, T15): replays a mission recorded with the real emulator and mappers.
// Left: the real world (robot, pods, structures). Right, top: the gold reference (scene truth); right,
// bottom: what Munro reconstructs from the raw data, with its error against the reference. All three views
// share one camera. Times are real (exposure) seconds.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

// ---------------------------------------------------------------------------------------------- text
const TEXT = {
  en: {
    subtitle: 'muon and neutron site survey', realTime: 'Real time elapsed', playback: 'Playback',
    worldTitle: 'Real world', worldHint: 'what you would see on site: defects and soil moisture are hidden',
    munroTitle: 'What Munro sees', munroHint: 'maps reconstructed from the raw detector data only',
    goldTitle: 'Reference: the truth', goldHint: 'the real defects and soil moisture, for comparison only', neutronNote:
      'Neutron paths are illustrative; their number follows the measured rate. Muon directions come from detected events.',
    mapError: 'Agreement with the reference', moistureRms: 'Soil moisture (RMS error)', errorNote:
      'Layer overlap (IoU): cells the map flags at ≥ 3σ that are defect cells of the reference, over the cells either of them marks; 100 % = exact match.',
    podsMany: (n) => `${n} pods: ${n - 1} imaging + 1 neutron`, podsOne: '1 pod: stays on the deck, measures muons and neutrons',
    position: 'Position',
    speedAuto: 'Auto speed', muons: 'Muons', neutrons: 'Neutrons', maxParticles: 'Max per second',
    layerDeck: 'Bridge deck', layerRoof: 'Garage roof', layerMoisture: 'Soil moisture', modeRecon: "Munro's map",
    outlines: 'Truth outlines', camStructures: 'Bridge & garage', camPark: 'Park',
    camFollow: 'Follow robot', loading: 'Loading the recorded mission…', defects: 'Defects (gold reference)',
    found: 'found', notYet: 'not yet', missed: 'not found', positions: 'Positions', parkStops: 'Park stops',
    defectsFound: 'Defects found', excess: 'Muon excess (more muons = less material)', moisture: 'Soil moisture (m³/m³)',
    goldMass: 'Missing material (kg/m²)', lessMaterial: 'less material', moreMaterial: 'more material',
    round: 'Imaging round', measuring: 'pods measuring', of: 'of', day: 'd', speedIs: '1 s =',
    scoreNote: 'Found = the map shows it at ≥ 3σ with the right sign.', robot: 'Munro',
    where: { aboveGarage: '(above the garage)', openSpan: '(open span)', underBridge: '(under the bridge)',
      besideBridge: '(beside the bridge)' },
    kinds: { survey: 'Site survey', drive: 'Driving', pick: 'Picking up a pod', place: 'Placing a pod',
      park_stop: 'Neutron measurement', measure: 'Muon and neutron measurement', wait: 'Waiting', idle: 'Done' },
    defectKinds: { void: 'Air void', low_density: 'Honeycombed concrete', dense_inclusion: 'Steel plate',
      water_filled: 'Water-filled pocket', delamination: 'Thin delamination' },
  },
  hu: {
    subtitle: 'müon- és neutronalapú helyszínfelmérés', realTime: 'Eltelt valós idő', playback: 'Lejátszás',
    worldTitle: 'Valós világ', worldHint: 'ahogy a helyszínen látnád: a hibák és a talajnedvesség rejtve',
    munroTitle: 'Amit a Munro lát', munroHint: 'csak a nyers detektoradatokból rekonstruált térképek',
    goldTitle: 'Referencia: a valóság', goldHint: 'a valódi hibák és talajnedvesség, csak összehasonlításhoz', neutronNote:
      'A neutronpályák szemléltetők, a számuk a mért rátát követi. A müonirányok detektált eseményekből jönnek.',
    mapError: 'Egyezés a referenciával', moistureRms: 'Talajnedvesség (RMS-hiba)', errorNote:
      'Rétegek átfedése (IoU): a térkép ≥ 3σ-s cellái közül a referencia hibacelláira esők aránya a kettő közül bármelyik által jelölt cellákhoz képest; 100 % = pontos egyezés.',
    podsMany: (n) => `${n} pod: ${n - 1} képalkotó + 1 neutron`, podsOne: '1 pod: a fedélzeten marad, müont és neutront mér',
    position: 'Mérési pont',
    speedAuto: 'Automatikus', muons: 'Müonok', neutrons: 'Neutronok', maxParticles: 'Max. darab/s',
    layerDeck: 'Hídpálya', layerRoof: 'Garázsfödém', layerMoisture: 'Talajnedvesség', modeRecon: 'Munro térképe',
    outlines: 'Valós körvonalak', camStructures: 'Híd és garázs', camPark: 'Park',
    camFollow: 'Robot követése', loading: 'A rögzített küldetés betöltése…', defects: 'Hibák (aranytérkép)',
    found: 'megtalálva', notYet: 'még nem', missed: 'nem találta', positions: 'Mérési pontok', parkStops: 'Parki megállók',
    defectsFound: 'Megtalált hibák', excess: 'Müontöbblet (több müon = kevesebb anyag)', moisture: 'Talajnedvesség (m³/m³)',
    goldMass: 'Hiányzó anyag (kg/m²)', lessMaterial: 'kevesebb anyag', moreMaterial: 'több anyag',
    round: 'Képalkotási kör', measuring: 'a podok mérnek', of: '/', day: 'n', speedIs: '1 mp =',
    scoreNote: 'Megtalálva = a térkép ≥ 3σ-val, helyes előjellel mutatja.', robot: 'Munro',
    where: { aboveGarage: '(a garázs fölött)', openSpan: '(szabad nyílás)', underBridge: '(a híd alatt)',
      besideBridge: '(a híd mellett)' },
    kinds: { survey: 'Helyszínfelmérés', drive: 'Úton', pick: 'Pod felvétele', place: 'Pod lerakása',
      park_stop: 'Neutronmérés', measure: 'Müon- és neutronmérés', wait: 'Várakozás', idle: 'Kész' },
    defectKinds: { void: 'Légüreg', low_density: 'Fészkes beton', dense_inclusion: 'Acéllemez',
      water_filled: 'Vízzel telt üreg', delamination: 'Vékony leválás' },
  },
};
const HU_LABELS = [
  [/^round (\d+): pick up (c\d+)$/, '$1. kör: $2 felvétele'],
  [/^round (\d+): place (c\d+)$/, '$1. kör: $2 lerakása'],
  [/^recovery: pick up (c\d+)$/, 'visszagyűjtés: $1 felvétele'],
  [/^recovery: return (c\d+)$/, 'visszagyűjtés: $1 lerakása a bázison'],
  [/^drive to (c\d+)$/, 'úton a $1 podhoz'],
  [/^carry (c\d+)$/, '$1 szállítása'],
  [/^survey the site$/, 'a helyszín bejárása (LiDAR)'],
  [/^take the neutron pod$/, 'a neutronpod felvétele'],
  [/^park the neutron pod$/, 'a neutronpod leparkolása a bázison'],
  [/^drive to the next park stop$/, 'a következő parki mérőpontra'],
  [/^measure soil moisture$/, 'talajnedvesség mérése'],
  [/^wait at the depot$/, 'várakozás a bázison'],
  [/^wait for the round to end$/, 'várakozás a kör végéig'],
  [/^return to the depot$/, 'vissza a bázisra'],
  [/^position (\d+): measure muons and neutrons$/, '$1. pont: müon- és neutronmérés'],
  [/^drive to position (\d+)$/, 'úton a $1. mérési pontra'],
];
let lang = 'en';
let podCount = 0;
const t = (key) => TEXT[lang][key] ?? TEXT.en[key] ?? key;
function label(text) {
  if (lang !== 'hu' || !text) return text ?? '';
  for (const [pattern, replacement] of HU_LABELS) if (pattern.test(text)) return text.replace(pattern, replacement);
  return text;
}
function applyText() {
  document.documentElement.lang = lang;
  for (const el of document.querySelectorAll('[data-i18n]')) el.textContent = t(el.dataset.i18n);
  if (podCount) document.getElementById('pods-label').textContent = podCount === 1 ? t('podsOne') : t('podsMany')(podCount);
  document.getElementById('lang').textContent = lang === 'en' ? 'HU' : 'EN';
}

// ---------------------------------------------------------------------------------------------- data
async function load() {
  const [site, story, maps, events] = await Promise.all([
    fetch('/data/site.json').then((r) => r.json()),
    fetch('/data/story.json').then((r) => r.json()),
    fetch('/data/maps.bin').then((r) => r.arrayBuffer()),
    fetch('/data/events.bin').then((r) => r.arrayBuffer()),
  ]);
  return { site, story, maps, events };
}
const decode64 = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));

function lastIndexAtOrBefore(times, value) {
  let lo = 0, hi = times.length - 1, best = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= value) { best = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return best;
}
function interpolateKeys(keys, times, time, out) {
  const i = Math.max(0, lastIndexAtOrBefore(times, time));
  const a = keys[i], b = keys[Math.min(i + 1, keys.length - 1)];
  const span = b[0] - a[0];
  const f = span > 0 ? Math.min(1, Math.max(0, (time - a[0]) / span)) : 0;
  for (let k = 1; k < a.length; k++) out[k - 1] = a[k] + (b[k] - a[k]) * f;
  return out;
}
function interpolateYaw(keys, times, time) {
  const i = Math.max(0, lastIndexAtOrBefore(times, time));
  const a = keys[i], b = keys[Math.min(i + 1, keys.length - 1)];
  const span = b[0] - a[0];
  const f = span > 0 ? Math.min(1, Math.max(0, (time - a[0]) / span)) : 0;
  let d = b[3] - a[3];
  d = Math.atan2(Math.sin(d), Math.cos(d));
  return a[3] + d * f;
}
function formatReal(seconds) {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${days} ${t('day')} ${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`;
}
function formatSpeed(speed) {
  if (speed >= 86400) return `${(speed / 86400).toFixed(speed >= 864000 ? 0 : 1)} ${t('day')}`;
  if (speed >= 3600) return `${(speed / 3600).toFixed(speed >= 36000 ? 0 : 1)} h`;
  if (speed >= 60) return `${(speed / 60).toFixed(speed >= 600 ? 0 : 1)} min`;
  return `${speed.toFixed(0)} s`;
}

// ---------------------------------------------------------------------------------------------- colour
const hex = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
const BLUE_RAMP = ['#cce3fd', '#84b9f3', '#338ced', '#1b64be', '#0e3d7e'].map(hex);
const DIVERGE_NEG = hex('#1b64be');
const DIVERGE_POS = hex('#dc3c3d');
const DIVERGE_MID = hex('#5a5f66');
function mix(a, b, f) { return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]; }
function diverging(v) {
  const c = Math.max(-1, Math.min(1, v));
  return c >= 0 ? mix(DIVERGE_MID, DIVERGE_POS, c) : mix(DIVERGE_MID, DIVERGE_NEG, -c);
}
function sequential(f) {
  const c = Math.max(0, Math.min(1, f)) * (BLUE_RAMP.length - 1);
  const i = Math.min(BLUE_RAMP.length - 2, Math.floor(c));
  return mix(BLUE_RAMP[i], BLUE_RAMP[i + 1], c - i);
}
const css = (rgb) => `rgb(${rgb.map((v) => Math.round(v)).join(',')})`;
const EXCESS_FULL = 0.08;
const SQRT_WEIGHT_FULL = 25;
const GOLD_FULL_KG_M2 = 600;
const THETA_LOW = 0.05, THETA_HIGH = 0.40;
const DEPOT_LABEL_RADIUS_M = 3.5;
const MOISTURE_ALPHA = 0.6;
// Display smoothing of the layer maps: kernel-weighted mean over this many cells each side (sums and
// weights are smoothed separately, so it is a weighted average, not a blur of the ratio).
const SMOOTH_CELLS = 2;

// ---------------------------------------------------------------------------------------------- app
const state = {
  time: 0, playing: true, speedMode: 'auto', speed: 3600, camera: 'structures',
  frame: -1, maxParticles: 60, showMuons: true, showNeutrons: true,
};

async function main() {
  const data = await load();
  const { site, story } = data;
  podCount = site.pods ?? site.all_capsules.length;
  applyText();
  const app = buildApp(data);
  wireControls(app, site, story);
  document.getElementById('loading').classList.add('hidden');
  let last = performance.now();
  function frame(now) {
    const dt = Math.min(0.1, Math.max(0, (now - last) / 1000));
    last = now;
    app.tick(dt);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

function buildApp(data) {
  const { site, story } = data;
  const worldEl = document.getElementById('world');
  const goldEl = document.getElementById('gold');
  const munroEl = document.getElementById('munro');
  const worldRenderer = new THREE.WebGLRenderer({ antialias: true });
  const goldRenderer = new THREE.WebGLRenderer({ antialias: true });
  const munroRenderer = new THREE.WebGLRenderer({ antialias: true });
  const views = [[worldRenderer, worldEl], [goldRenderer, goldEl], [munroRenderer, munroEl]];
  for (const [r, el] of views) {
    r.setPixelRatio(Math.min(2, window.devicePixelRatio));
    el.appendChild(r.domElement);
  }
  // One camera pose for all three views; the map views have their own aspect ratio.
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  camera.position.set(-38, -46, 30);
  const mapCamera = new THREE.PerspectiveCamera(45, 1, 0.1, 5000);
  const controls = views.map(([r]) => new OrbitControls(camera, r.domElement));
  const controlsA = controls[0];
  for (const c of controls) { c.target = controlsA.target; c.enableDamping = true; c.maxPolarAngle = Math.PI * 0.49; }
  controlsA.target.set(0, -3, 3);

  const world = new THREE.Scene();
  world.background = new THREE.Color('#bcd3e6');
  world.fog = new THREE.Fog('#bcd3e6', 250, 900);
  world.add(new THREE.HemisphereLight('#ffffff', '#5b6b4a', 1.6));
  const sun = new THREE.DirectionalLight('#ffffff', 1.6);
  sun.position.set(-60, -40, 120);
  world.add(sun);
  const munro = new THREE.Scene();
  munro.background = new THREE.Color('#15181c');
  munro.add(new THREE.HemisphereLight('#ffffff', '#202428', 1.4));

  const half = site.terrain_half_m;
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(2 * half, 2 * half), new THREE.MeshStandardMaterial({ color: '#7aa363', roughness: 1 }));
  world.add(ground);
  const darkGround = new THREE.Mesh(new THREE.PlaneGeometry(2 * half, 2 * half), new THREE.MeshBasicMaterial({ color: '#1f2328' }));
  munro.add(darkGround);
  const grid = new THREE.GridHelper(2 * half, 40, '#2d333a', '#262b31');
  grid.rotation.x = Math.PI / 2;
  grid.position.z = 0.01;
  munro.add(grid);

  // Paved area under the structures and the as-designed boxes (never the defects).
  const structures = site.boxes;
  const low = [Math.min(...structures.map((b) => b.low_m[0])) - 4, Math.min(...structures.map((b) => b.low_m[1])) - 4];
  const high = [Math.max(...structures.map((b) => b.high_m[0])) + 4, Math.max(...structures.map((b) => b.high_m[1])) + 4];
  const paved = new THREE.Mesh(new THREE.PlaneGeometry(high[0] - low[0], high[1] - low[1]), new THREE.MeshStandardMaterial({ color: '#8d8f8c', roughness: 1 }));
  paved.position.set((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, 0.02);
  world.add(paved);
  const deckConcrete = new THREE.MeshStandardMaterial({ color: '#a9adb1', roughness: 0.9 });
  const garageConcrete = new THREE.MeshStandardMaterial({ color: '#cdbfa8', roughness: 0.9 });
  for (const b of structures) {
    const concrete = b.path.includes('garage') ? garageConcrete : deckConcrete;
    const size = [0, 1, 2].map((k) => b.high_m[k] - b.low_m[k]);
    const centre = [0, 1, 2].map((k) => (b.high_m[k] + b.low_m[k]) / 2);
    const geometry = new THREE.BoxGeometry(...size);
    const mesh = new THREE.Mesh(geometry, concrete);
    mesh.position.set(...centre);
    world.add(mesh);
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geometry), new THREE.LineBasicMaterial({ color: '#6b7380', transparent: true, opacity: 0.55 }));
    edges.position.set(...centre);
    munro.add(edges);
  }
  addTrees(world, site, story);

  // Depot pad.
  const pad = new THREE.Mesh(new THREE.CircleGeometry(2.2, 40), new THREE.MeshStandardMaterial({ color: '#c9b07a', roughness: 1 }));
  pad.position.set(site.depot_m[0], site.depot_m[1], 0.03);
  world.add(pad);

  // Maps on the Munro side.
  const layerViews = site.layers.map((layer, index) => makeLayerView(site, layer, index, munro));
  const moistureView = makeMoistureView(site, munro);
  const outlines = makeOutlines(site, munro);

  // Robot and pods.
  const labels = new Labels(worldEl, munroEl);
  const robot = new THREE.Group();
  world.add(robot);
  const robotMarker = new THREE.Mesh(new THREE.CylinderGeometry(0.46, 0.46, 0.5, 32).rotateX(Math.PI / 2), new THREE.MeshStandardMaterial({ color: '#f2801a' }));
  munro.add(robotMarker);
  const lidar = makeLidar(robot);
  const podIds = site.all_capsules;
  const neutronId = site.capsules.neutron;
  const pods = {};
  const podMarkers = {};
  for (const id of podIds) {
    const group = new THREE.Group();
    world.add(group);
    pods[id] = group;
    const marker = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.25, 0.8, 24).rotateX(Math.PI / 2), new THREE.MeshStandardMaterial({ color: id === neutronId ? '#00b894' : '#338ced' }));
    munro.add(marker);
    podMarkers[id] = marker;
    labels.add(`w-${id}`, 'world', id, false);
    labels.add(`m-${id}`, 'munro', id, true);
  }
  labels.add('w-robot', 'world', t('robot'), false);
  const loader = new GLTFLoader();
  loader.load(site.models.carrier, (gltf) => { gltf.scene.rotation.x = Math.PI / 2; robot.add(gltf.scene); });
  loader.load(site.models.pod, (gltf) => {
    for (const id of podIds) {
      const copy = gltf.scene.clone(true);
      copy.rotation.x = Math.PI / 2;
      pods[id].add(copy);
    }
  });
  const cones = makeCones(site, world);
  const measured = makeMeasuredDots(story, munro);
  const particles = new Particles(world, site, story, data.events);

  // Lookup tables.
  const carrierTimes = story.carrier.map((k) => k[0]);
  const podTimes = Object.fromEntries(Object.entries(story.pods).map(([id, keys]) => [id, keys.map((k) => k[0])]));
  const activityStarts = story.activities.map((a) => a[0]);
  const frameTimes = story.frames.times_s;
  // Finished positions that are planned imaging positions and entered the maps (a park stop next to a
  // structure can enter them too, but it is not one of the planned positions).
  const PLANNED_TOLERANCE_M = 0.3;
  const planned = story.positions.map((p) => p[4] && site.positions_m.some((q) => Math.hypot(q[0] - p[2], q[1] - p[3]) < PLANNED_TOLERANCE_M));
  const roundStarts = story.rounds.map((r) => r[0]);
  const rateTimes = Object.fromEntries(Object.entries(story.rates).map(([id, rows]) => [id, rows.map((r) => r[0])]));
  const frameSize = site.layers.length * 2 * site.density_grid.nx * site.density_grid.ny
    + 2 * site.moisture_grid.nx * site.moisture_grid.ny;
  const board = buildScoreboard(site, story, (d) => focusOn(d.centre_m));
  const scoreRows = board.rows, errorRows = board.errors;
  let layerShown = site.layers.map(() => true);
  // Draws the map scene for one of the two map views: the gold reference or Munro's reconstruction.
  function renderMaps(renderer, which) {
    layerViews.forEach((view, index) => {
      view.goldMesh.visible = which === 'gold' && layerShown[index];
      view.reconMesh.visible = which === 'recon' && layerShown[index];
    });
    moistureView.select(which);
    outlines.visible = which === 'gold' || document.getElementById('show-outlines').checked;
    renderer.render(munro, mapCamera);
  }
  const timeline = new Timeline(document.getElementById('timeline'), story, (time) => { state.time = time; particles.clear(); });
  const tmp = [0, 0, 0];

  function focusOn(centre) {
    state.camera = 'free';
    document.querySelectorAll('#camera button').forEach((b) => b.classList.remove('active'));
    controlsA.target.set(centre[0], centre[1], centre[2] * 0.6);
    camera.position.set(centre[0] - 10, centre[1] - 14, centre[2] + 10);
  }
  function setCamera(name) {
    state.camera = name;
    if (name === 'structures') { controlsA.target.set(0, -3, 3); camera.position.set(-38, -46, 30); }
    if (name === 'park') { controlsA.target.set(0, 0, 0); camera.position.set(-160, -330, 300); }
  }

  function resize() {
    for (const [r, el] of views) r.setSize(el.clientWidth, el.clientHeight, false);
    camera.aspect = worldEl.clientWidth / Math.max(1, worldEl.clientHeight);
    camera.updateProjectionMatrix();
    // The map views are wider than tall: same horizontal field of view as the world view, cropped in height.
    mapCamera.aspect = munroEl.clientWidth / Math.max(1, munroEl.clientHeight);
    const halfWidth = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect;
    mapCamera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(halfWidth / mapCamera.aspect));
    mapCamera.updateProjectionMatrix();
    timeline.resize();
  }
  window.addEventListener('resize', resize);
  resize();

  function rateAt(id, time) {
    const rows = story.rates[id];
    if (!rows || !rows.length) return [0, 0];
    const i = Math.max(0, lastIndexAtOrBefore(rateTimes[id], time));
    return [rows[i][1], rows[i][2]];
  }

  function currentActivity(time) {
    const i = lastIndexAtOrBefore(activityStarts, time);
    if (i < 0) return null;
    const a = story.activities[i];
    return time <= a[1] ? a : null;
  }

  function update(time, dt) {
    // Carrier.
    interpolateKeys(story.carrier, carrierTimes, time, tmp);
    const yaw = interpolateYaw(story.carrier, carrierTimes, time);
    robot.position.set(tmp[0], tmp[1], 0);
    robot.rotation.z = yaw;
    robotMarker.position.set(tmp[0], tmp[1], 0.25);
    labels.place('w-robot', camera, new THREE.Vector3(tmp[0], tmp[1], 1.5));
    if (state.camera === 'follow') {
      const dx = tmp[0] - controlsA.target.x, dy = tmp[1] - controlsA.target.y;
      controlsA.target.x += dx; controlsA.target.y += dy; camera.position.x += dx; camera.position.y += dy;
    }
    const activity = currentActivity(time);
    lidar.visible = activity?.[2] === 'survey';
    if (lidar.visible) lidar.rotation.z += dt * 6;
    // Pods.
    const podState = {};
    for (const id of podIds) {
      const keys = story.pods[id];
      interpolateKeys(keys, podTimes[id], time, tmp);
      pods[id].position.set(tmp[0], tmp[1], tmp[2]);
      podMarkers[id].position.set(tmp[0], tmp[1], tmp[2] + 0.4);
      podState[id] = [tmp[0], tmp[1], tmp[2]];
      const atDepot = tmp[2] < 0.05 && Math.hypot(tmp[0] - site.depot_m[0], tmp[1] - site.depot_m[1]) < DEPOT_LABEL_RADIUS_M;
      labels.place(`w-${id}`, camera, atDepot ? null : new THREE.Vector3(tmp[0], tmp[1], tmp[2] + 1.15));
      labels.place(`m-${id}`, mapCamera, atDepot ? null : new THREE.Vector3(tmp[0], tmp[1], tmp[2] + 1.15));
    }
    // Measuring rounds: the field of view of each standing imaging pod.
    const r = lastIndexAtOrBefore(roundStarts, time);
    const inRound = r >= 0 && time <= story.rounds[r][1];
    cones.update(site.capsules.imaging.map((id) => podState[id]), inRound ? (time - story.rounds[r][0]) / (story.rounds[r][1] - story.rounds[r][0]) : -1, podCount === 1);
    // Maps.
    const f = Math.max(0, lastIndexAtOrBefore(frameTimes, time));
    if (f !== state.frame || state.dirty) {
      state.frame = f;
      state.dirty = false;
      const offset = f * frameSize;
      layerViews.forEach((view, index) => view.show(data.maps, offset, index));
      moistureView.show(data.maps, offset);
      updateScoreboard(scoreRows, story, f, time);
      updateErrors(errorRows, story, f);
    }
    measured.update(time);
    layerShown = layerViews.map((_, index) => document.getElementById(`layer-${index}`).checked);
    moistureView.setVisible(document.getElementById('layer-moisture').checked);
    // Particles.
    const rates = Object.fromEntries(podIds.map((id) => [id, rateAt(id, time)]));
    particles.update(dt, time, state.playing ? state.speed : 0, podState, rates, state);
    // Text.
    updateNarration(activity, time, r, inRound, story, site);
    document.getElementById('real-time').textContent = formatReal(time);
    document.getElementById('speed-label').textContent = `${t('speedIs')} ${formatSpeed(state.speed)}`;
    const positions = story.positions.filter((p, i) => p[0] <= time && planned[i]).length;
    const stops = story.park_stops.filter((s) => s[1] <= time).length;
    const foundCount = story.scores.found[f]?.filter(Boolean).length ?? 0;
    document.getElementById('progress').textContent =
      `${t('positions')} ${positions}/${site.positions_m.length} · ${t('parkStops')} ${stops}/${story.park_stops.length} · ${t('defectsFound')} ${foundCount}/${site.defects.length}`;
    timeline.draw(time);
  }

  return {
    setCamera,
    refresh() { state.dirty = true; labels.setText('w-robot', t('robot')); buildLegend(site); board.render(); },
    tick(dt) {
      if (state.playing) {
        if (state.speedMode === 'auto') {
          const activity = currentActivity(state.time);
          const moving = activity && ['drive', 'pick', 'place', 'survey'].includes(activity[2]);
          const target = moving ? 25 : 5400;
          state.speed = Math.exp(Math.log(state.speed) + (Math.log(target) - Math.log(state.speed)) * Math.min(1, dt * 2.5));
        } else state.speed = Number(state.speedMode);
        state.time = Math.min(story.duration_s, state.time + state.speed * dt);
        if (state.time >= story.duration_s) state.playing = false;
      }
      for (const c of controls) c.update();
      mapCamera.position.copy(camera.position);
      mapCamera.quaternion.copy(camera.quaternion);
      mapCamera.updateMatrixWorld();
      update(state.time, dt);
      worldRenderer.render(world, camera);
      renderMaps(goldRenderer, 'gold');
      renderMaps(munroRenderer, 'recon');
      labels.flush();
    },
  };
}

function addTrees(scene, site, story) {
  let seed = 1234567;
  const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const stopsX = [...new Set(story.park_stops.map((s) => Math.round(s[2])))];
  const stopsY = [...new Set(story.park_stops.map((s) => Math.round(s[3])))];
  const trunk = new THREE.MeshStandardMaterial({ color: '#6b4f33' });
  const crown = new THREE.MeshStandardMaterial({ color: '#3f6f35', roughness: 1 });
  const half = site.terrain_half_m - 8;
  let placed = 0;
  for (let k = 0; k < 2000 && placed < 260; k++) {
    const x = (random() * 2 - 1) * half, y = (random() * 2 - 1) * half;
    if (Math.abs(x) < 34 && Math.abs(y) < 28) continue;
    if (stopsY.some((v) => Math.abs(y - v) < 6) || stopsX.some((v) => Math.abs(x - v) < 6)) continue;
    const h = 4 + random() * 5;
    const tree = new THREE.Group();
    const t1 = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.22, h * 0.4, 6).rotateX(Math.PI / 2), trunk);
    t1.position.z = h * 0.2;
    const c1 = new THREE.Mesh(new THREE.ConeGeometry(1.2 + random() * 1.2, h * 0.75, 8).rotateX(Math.PI / 2), crown);
    c1.position.z = h * 0.62;
    tree.add(t1, c1);
    tree.position.set(x, y, 0);
    scene.add(tree);
    placed++;
  }
}

function makeLidar(robot) {
  const points = [];
  for (let k = 0; k < 18; k++) {
    const a = (k / 18) * Math.PI * 0.7 - Math.PI * 0.35;
    points.push(new THREE.Vector3(0.05, 0.33, 0.85), new THREE.Vector3(0.05 + 14 * Math.cos(a), 0.33 + 14 * Math.sin(a), 0.6));
  }
  const fan = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: '#ff3b3b', transparent: true, opacity: 0.5 }));
  const pivot = new THREE.Group();
  pivot.add(fan);
  robot.add(pivot);
  pivot.visible = false;
  return pivot;
}

function makeCones(site, scene) {
  const height = Math.max(...site.layers.map((l) => l.high_m[2]));
  const radius = height * Math.tan((40 * Math.PI) / 180);
  const material = new THREE.MeshBasicMaterial({ color: '#ffd84d', transparent: true, opacity: 0.07, depthWrite: false, side: THREE.DoubleSide });
  const ringMaterial = new THREE.MeshBasicMaterial({ color: '#ffd84d', transparent: true, opacity: 0.9, side: THREE.DoubleSide });
  const items = site.capsules.imaging.map(() => {
    const cone = new THREE.Mesh(new THREE.ConeGeometry(radius, height, 40, 1, true).rotateX(-Math.PI / 2), material);
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.42, 0.55, 48, 1, 0, 0.01), ringMaterial);
    scene.add(cone, ring);
    return { cone, ring, fraction: -1 };
  });
  return {
    update(positions, fraction, onDeck) {
      items.forEach((item, i) => {
        const p = positions[i];
        const standing = p && (onDeck || p[2] < 0.05) && fraction >= 0 && Math.hypot(p[0] - site.depot_m[0], p[1] - site.depot_m[1]) > 3;
        item.cone.visible = item.ring.visible = Boolean(standing);
        if (!standing) return;
        item.cone.position.set(p[0], p[1], height / 2 + 0.5);
        item.ring.position.set(p[0], p[1], p[2] + 0.06);
        const rounded = Math.round(fraction * 100) / 100;
        if (rounded !== item.fraction) {
          item.fraction = rounded;
          item.ring.geometry.dispose();
          item.ring.geometry = new THREE.RingGeometry(0.42, 0.55, 48, 1, Math.PI / 2, -Math.max(0.01, rounded) * Math.PI * 2);
        }
      });
    },
  };
}

function makeMeasuredDots(story, scene) {
  const n = story.positions.length;
  const geometry = new THREE.BufferGeometry();
  const positions = new Float32Array(n * 3);
  story.positions.forEach((p, i) => positions.set([p[2], p[3], 0.08], i * 3));
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  const points = new THREE.Points(geometry, new THREE.PointsMaterial({ color: '#ffd84d', size: 5, sizeAttenuation: false }));
  scene.add(points);
  const times = story.positions.map((p) => p[0]);
  return { update(time) { geometry.setDrawRange(0, lastIndexAtOrBefore(times, time) + 1); } };
}

function makeTexturePlane(nx, ny, origin, cell, z) {
  const data = new Uint8Array(nx * ny * 4);
  const texture = new THREE.DataTexture(data, nx, ny, THREE.RGBAFormat);
  texture.magFilter = THREE.NearestFilter;
  texture.minFilter = THREE.LinearFilter;
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.needsUpdate = true;
  const material = new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, side: THREE.DoubleSide });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(nx * cell, ny * cell), material);
  mesh.position.set(origin[0] + (nx * cell) / 2, origin[1] + (ny * cell) / 2, z);
  return { data, texture, mesh };
}

function makeLayerView(site, layer, index, scene) {
  const g = site.density_grid;
  const recon = makeTexturePlane(g.nx, g.ny, g.origin_m, g.cell_m, layer.height_m);
  const truth = makeTexturePlane(g.nx, g.ny, g.origin_m, g.cell_m, layer.height_m);
  scene.add(recon.mesh, truth.mesh);
  const gold = new Int8Array(decode64(site.gold.layers[index]).buffer);
  const inside = new Uint8Array(g.nx * g.ny);
  for (let iy = 0; iy < g.ny; iy++) for (let ix = 0; ix < g.nx; ix++) {
    const x = g.origin_m[0] + (ix + 0.5) * g.cell_m, y = g.origin_m[1] + (iy + 0.5) * g.cell_m;
    inside[iy * g.nx + ix] = x >= layer.low_m[0] && x <= layer.high_m[0] && y >= layer.low_m[1] && y <= layer.high_m[1] ? 1 : 0;
  }
  const cells = g.nx * g.ny;
  const paint = (out, k, rgb, alpha) => { out[k * 4] = rgb[0]; out[k * 4 + 1] = rgb[1]; out[k * 4 + 2] = rgb[2]; out[k * 4 + 3] = alpha * 255; };
  for (let k = 0; k < cells; k++) {  // the gold is static
    const kg = gold[k] * site.gold.step_kg_m2;
    paint(truth.data, k, diverging(-kg / GOLD_FULL_KG_M2), inside[k] ? (Math.abs(kg) > 4 ? 0.95 : 0.25) : 0);
  }
  truth.texture.needsUpdate = true;
  return {
    goldMesh: truth.mesh,
    reconMesh: recon.mesh,
    show(buffer, offset, i) {
      const excess = new Int8Array(buffer, offset + i * 2 * cells, cells);
      const sqrtw = new Uint8Array(buffer, offset + i * 2 * cells + cells, cells);
      const [value, weight] = smoothed(excess, sqrtw, g.nx, g.ny);
      for (let k = 0; k < cells; k++) {
        const alpha = inside[k] ? Math.min(1, (Math.sqrt(weight[k]) * site.sqrt_weight_step) / SQRT_WEIGHT_FULL) * 0.92 : 0;
        paint(recon.data, k, diverging((value[k] * site.excess_step) / EXCESS_FULL), alpha);
      }
      recon.texture.needsUpdate = true;
    },
  };
}

function smoothed(excess, sqrtw, nx, ny) {
  // Separable box kernel on Σ w·v and Σ w (w = sqrt-weight², planes row-major [iy, ix]).
  const n = nx * ny;
  const wv = new Float32Array(n), w = new Float32Array(n);
  for (let k = 0; k < n; k++) { const q = sqrtw[k] * sqrtw[k]; w[k] = q; wv[k] = q * excess[k]; }
  const pass = (src, horizontal) => {
    const dst = new Float32Array(n);
    for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) {
      let sum = 0;
      for (let d = -SMOOTH_CELLS; d <= SMOOTH_CELLS; d++) {
        const x = horizontal ? ix + d : ix, y = horizontal ? iy : iy + d;
        if (x >= 0 && x < nx && y >= 0 && y < ny) sum += src[y * nx + x];
      }
      dst[iy * nx + ix] = sum;
    }
    return dst;
  };
  const sw = pass(pass(w, true), false), swv = pass(pass(wv, true), false);
  const span = (2 * SMOOTH_CELLS + 1) ** 2;
  const value = new Float32Array(n), weight = new Float32Array(n);
  for (let k = 0; k < n; k++) {
    value[k] = sw[k] > 0 ? swv[k] / sw[k] : 0;
    weight[k] = sw[k] / span;
  }
  return [value, weight];
}

function makeMoistureView(site, scene) {
  const g = site.moisture_grid;
  const recon = makeTexturePlane(g.nx, g.ny, g.origin_m, g.cell_m, 0.05);
  scene.add(recon.mesh);
  const gm = site.gold.moisture;
  const truth = makeTexturePlane(gm.nx, gm.ny, gm.origin_m, gm.cell_m, 0.05);
  const raw = decode64(gm.data);
  for (let k = 0; k < gm.nx * gm.ny; k++) {
    const rgb = sequential((raw[k] * gm.step - THETA_LOW) / (THETA_HIGH - THETA_LOW));
    truth.data.set([rgb[0], rgb[1], rgb[2], 255 * MOISTURE_ALPHA], k * 4);
  }
  truth.texture.needsUpdate = true;
  scene.add(truth.mesh);
  const cells = g.nx * g.ny;
  const layersBytes = site.layers.length * 2 * site.density_grid.nx * site.density_grid.ny;
  let visible = true;
  return {
    setVisible(v) { visible = v; },
    select(which) { recon.mesh.visible = visible && which === 'recon'; truth.mesh.visible = visible && which === 'gold'; },
    show(buffer, offset) {
      const theta = new Uint8Array(buffer, offset + layersBytes, cells);
      const confidence = new Uint8Array(buffer, offset + layersBytes + cells, cells);
      for (let k = 0; k < cells; k++) {
        const rgb = sequential((theta[k] * site.theta_step - THETA_LOW) / (THETA_HIGH - THETA_LOW));
        const alpha = (confidence[k] / 255) * MOISTURE_ALPHA;
        recon.data.set([rgb[0], rgb[1], rgb[2], alpha * 255], k * 4);
      }
      recon.texture.needsUpdate = true;
    },
  };
}

function makeOutlines(site, scene) {
  const group = new THREE.Group();
  const material = new THREE.LineDashedMaterial({ color: '#ffffff', dashSize: 0.3, gapSize: 0.2 });
  for (const d of site.defects) {
    const layer = site.layers.find((l) => l.name === d.structure);
    const [cx, cy] = d.centre_m, [sx, sy] = d.size_m;
    const z = layer.height_m + 0.03;
    const pts = [[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]].map(([a, b]) => new THREE.Vector3(cx + (a * sx) / 2, cy + (b * sy) / 2, z));
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), material);
    line.computeLineDistances();
    group.add(line);
  }
  scene.add(group);
  return group;
}

// ---------------------------------------------------------------------------------------------- particles
class Particles {
  constructor(scene, site, story, eventsBuffer) {
    this.max = 400;
    this.site = site;
    const view = new DataView(eventsBuffer);
    const pods = story.events.pods;
    this.events = Object.fromEntries(pods.map((id) => [id, { times: [], di: [], dj: [] }]));
    for (let k = 0; k < story.events.count; k++) {
      const o = k * 8;
      const e = this.events[pods[view.getUint8(o + 4)]];
      e.times.push(view.getFloat32(o, true)); e.di.push(view.getInt8(o + 5)); e.dj.push(view.getInt8(o + 6));
    }
    this.muons = [];
    this.neutrons = [];
    this.muonPositions = new Float32Array(this.max * 6);
    this.muonGeometry = new THREE.BufferGeometry();
    this.muonGeometry.setAttribute('position', new THREE.BufferAttribute(this.muonPositions, 3));
    this.muonLines = new THREE.LineSegments(this.muonGeometry, new THREE.LineBasicMaterial({ color: '#fff2a8', transparent: true, opacity: 0.95 }));
    this.muonLines.frustumCulled = false;
    this.neutronPositions = new Float32Array(this.max * 3);
    this.neutronGeometry = new THREE.BufferGeometry();
    this.neutronGeometry.setAttribute('position', new THREE.BufferAttribute(this.neutronPositions, 3));
    this.neutronPoints = new THREE.Points(this.neutronGeometry, new THREE.PointsMaterial({ color: '#5cf2a0', size: 5, sizeAttenuation: false }));
    this.neutronPoints.frustumCulled = false;
    scene.add(this.muonLines, this.neutronPoints);
    this.muonCredit = 0;
    this.neutronCredit = 0;
    this.wall = 0;
    let seed = 99;
    this.random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  }
  clear() { this.muons = []; this.neutrons = []; }
  direction(id, time) {
    const e = this.events[id];
    if (!e || !e.times.length) return null;
    const i = lastIndexAtOrBefore(e.times, time);
    if (i < 0 || time - e.times[i] > 4000) return null;
    const k = Math.max(0, Math.min(e.times.length - 1, i - Math.floor(this.random() * 48)));
    const slope = this.site.telescope.bar_width_m / this.site.telescope.separation_m;
    return new THREE.Vector3(e.di[k] * slope, e.dj[k] * slope, 1).normalize();
  }
  update(dt, time, speed, podState, rates, settings) {
    this.wall += dt;
    const limit = settings.maxParticles;
    const ids = Object.keys(podState);
    // Muons: the displayed rate is the true rate times the playback speed, capped.
    if (settings.showMuons && speed > 0) {
      const total = ids.reduce((s, id) => s + rates[id][0], 0);
      this.muonCredit += Math.min(limit, total * speed) * dt;
      while (this.muonCredit >= 1 && this.muons.length < limit) {
        this.muonCredit -= 1;
        let pick = this.random() * total, id = ids[0];
        for (const candidate of ids) { pick -= rates[candidate][0]; if (pick <= 0) { id = candidate; break; } }
        const dir = this.direction(id, time);
        if (!dir) continue;
        const p = podState[id];
        this.muons.push({ start: this.wall, end: new THREE.Vector3(p[0], p[1], p[2] + 0.45), dir });
      }
      this.muonCredit = Math.min(this.muonCredit, limit);
    }
    if (!settings.showMuons) this.muons = [];
    this.muons = this.muons.filter((m) => this.wall - m.start < 0.9);
    this.muonPositions.fill(0);
    this.muons.forEach((m, i) => {
      const f = Math.min(1, (this.wall - m.start) / 0.75);
      const head = m.end.clone().addScaledVector(m.dir, 28 * (1 - f));
      const tail = head.clone().addScaledVector(m.dir, 3.5);
      this.muonPositions.set([head.x, head.y, head.z, tail.x, tail.y, tail.z], i * 6);
    });
    this.muonGeometry.attributes.position.needsUpdate = true;
    this.muonGeometry.setDrawRange(0, this.muons.length * 2);
    // Neutrons: illustrative random walks from the soil to the neutron module.
    if (settings.showNeutrons && speed > 0) {
      const total = ids.reduce((s, id) => s + rates[id][1], 0);
      this.neutronCredit += Math.min(limit, total * speed) * dt;
      while (this.neutronCredit >= 1 && this.neutrons.length < limit) {
        this.neutronCredit -= 1;
        let pick = this.random() * total, id = ids[0];
        for (const candidate of ids) { pick -= rates[candidate][1]; if (pick <= 0) { id = candidate; break; } }
        const p = podState[id];
        const hops = [];
        let r = 3 + this.random() * 9, a = this.random() * Math.PI * 2;
        for (let h = 0; h < 4; h++) {
          hops.push(new THREE.Vector3(p[0] + r * Math.cos(a), p[1] + r * Math.sin(a), 0.05));
          r *= 0.45 + this.random() * 0.2; a += (this.random() - 0.5) * 2.2;
        }
        hops.push(new THREE.Vector3(p[0], p[1], p[2] + 0.13));
        this.neutrons.push({ start: this.wall, hops });
      }
      this.neutronCredit = Math.min(this.neutronCredit, limit);
    }
    if (!settings.showNeutrons) this.neutrons = [];
    this.neutrons = this.neutrons.filter((n) => this.wall - n.start < 1.2);
    this.neutrons.forEach((n, i) => {
      const f = Math.min(0.999, (this.wall - n.start) / 1.2) * (n.hops.length - 1);
      const k = Math.floor(f), g = f - k;
      const a = n.hops[k], b = n.hops[k + 1];
      const lift = Math.sin(Math.PI * g) * 0.8 * (1 - k / n.hops.length);
      this.neutronPositions.set([a.x + (b.x - a.x) * g, a.y + (b.y - a.y) * g, a.z + (b.z - a.z) * g + lift], i * 3);
    });
    this.neutronGeometry.attributes.position.needsUpdate = true;
    this.neutronGeometry.setDrawRange(0, this.neutrons.length);
  }
}

// ---------------------------------------------------------------------------------------------- overlays
class Labels {
  constructor(worldEl, munroEl) { this.parents = { world: worldEl, munro: munroEl }; this.items = {}; }
  add(key, where, text, dark) {
    const el = document.createElement('div');
    el.className = `label3d${dark ? ' dark' : ''}`;
    el.textContent = text;
    this.parents[where].appendChild(el);
    this.items[key] = { el, where, pos: null };
  }
  setText(key, text) { this.items[key].el.textContent = text; }
  place(key, camera, position) { this.items[key].pos = position ? position.clone().project(camera) : null; }
  flush() {
    for (const item of Object.values(this.items)) {
      const parent = this.parents[item.where];
      const p = item.pos;
      if (!p || p.z > 1 || Math.abs(p.x) > 1.1 || Math.abs(p.y) > 1.1) { item.el.style.display = 'none'; continue; }
      item.el.style.display = '';
      item.el.style.left = `${((p.x + 1) / 2) * parent.clientWidth}px`;
      item.el.style.top = `${((1 - p.y) / 2) * parent.clientHeight}px`;
    }
  }
}

function updateNarration(activity, time, r, inRound, story, site) {
  const el = document.getElementById('narration');
  const kind = activity ? activity[2] : (time >= story.duration_s ? 'idle' : 'wait');
  const rounds = story.rounds.length;
  let roundText = '';
  if (inRound) {
    const [s, e] = story.rounds[r];
    const what = podCount === 1 ? `${t('position')} ${r + 1} ${t('of')} ${rounds}` : `${t('round')} ${r + 1} ${t('of')} ${rounds}: ${t('measuring')}`;
    roundText = `${what} (${((time - s) / 3600).toFixed(1)} h ${t('of')} ${((e - s) / 3600).toFixed((e - s) < 36000 ? 1 : 0)} h)`;
  }
  el.innerHTML = `<div class="kind">${t('kinds')[kind] ?? kind}</div><div>${label(activity?.[3] ?? '')}</div>${roundText ? `<div class="muted">${roundText}</div>` : ''}`;
}

function buildScoreboard(site, story, onClick) {
  const board = document.getElementById('scoreboard');
  const rows = site.defects.map((d, index) => {
    const row = document.createElement('div');
    row.className = 'item';
    row.innerHTML = '<span class="icon"></span><span class="name"></span><span class="sigma"></span>';
    row.addEventListener('click', () => onClick(d));
    return { row, d, index, where: placeOf(site, d) };
  });
  // Map error rows: one per layer, then the soil moisture; each with a sparkline of the error so far.
  const errorLabels = [...site.layers.map((l) => l.name), 'moisture'];
  const errors = errorLabels.map((name, index) => {
    const row = document.createElement('div');
    row.className = 'error';
    row.innerHTML = '<span class="name"></span><span class="value"></span><canvas></canvas>';
    return { row, name, index, canvas: row.querySelector('canvas') };
  });
  const render = () => {
    board.innerHTML = `<h4>${t('mapError')}</h4>`;
    for (const e of errors) {
      e.row.querySelector('.name').textContent = e.name === 'moisture' ? t('moistureRms') : `${e.name === 'bridge_deck' ? t('layerDeck') : t('layerRoof')} (IoU)`;
      board.appendChild(e.row);
    }
    const heading = document.createElement('h4');
    heading.className = 'toggle';
    heading.textContent = `${board.classList.contains('collapsed') ? '▸' : '▾'} ${t('defects')}`;
    heading.addEventListener('click', () => { board.classList.toggle('collapsed'); render(); });
    board.appendChild(heading);
    for (const r of rows) board.appendChild(r.row);
    const note = document.createElement('div');
    note.className = 'note';
    note.textContent = `${t('scoreNote')} ${t('errorNote')}`;
    board.appendChild(note);
  };
  render();
  return { rows, errors, render };
}

const SPARK_COLOUR = '#84b9f3';
const MOISTURE_RMS_FULL = 0.1;
function errorAt(story, row, frame) {
  // Layer overlap (IoU) as a fraction, or the moisture RMS in m³/m³ (null before the first neutron sample).
  if (row.name === 'moisture') return story.accuracy?.moisture_rms?.[frame]?.[0] ?? null;
  return story.accuracy?.layer_overlap?.[frame]?.[row.index] ?? null;
}
function updateErrors(rows, story, frame) {
  if (!story.accuracy) return;
  const frames = story.frames.times_s.length;
  for (const r of rows) {
    const value = errorAt(story, r, frame);
    const moisture = r.name === 'moisture';
    r.row.querySelector('.value').textContent = value === null ? '–' : moisture ? `${value.toFixed(3)} m³/m³` : `${(value * 100).toFixed(0)} %`;
    const ratio = Math.min(2, window.devicePixelRatio);
    const c = r.canvas;
    if (c.width !== c.clientWidth * ratio) { c.width = c.clientWidth * ratio; c.height = c.clientHeight * ratio; }
    const g = c.getContext('2d');
    g.clearRect(0, 0, c.width, c.height);
    g.strokeStyle = SPARK_COLOUR; g.lineWidth = 1.5 * ratio; g.lineJoin = 'round';
    g.beginPath();
    let started = false;
    const step = Math.max(1, Math.floor(frames / c.width));
    for (let k = 0; k <= frame; k += step) {
      const v = errorAt(story, r, k);
      if (v === null) continue;
      const x = (k / Math.max(1, frames - 1)) * c.width;
      const y = c.height - 1 - Math.min(1, moisture ? v / MOISTURE_RMS_FULL : v) * (c.height - 2);
      if (started) g.lineTo(x, y); else { g.moveTo(x, y); started = true; }
    }
    g.stroke();
  }
}

function placeOf(site, d) {
  // Whether the defect lies where the other structure is stacked above or below it.
  const other = site.layers.find((l) => l.name !== d.structure);
  const [x, y] = d.centre_m;
  const stacked = other && x >= other.low_m[0] && x <= other.high_m[0] && y >= other.low_m[1] && y <= other.high_m[1];
  if (d.structure === 'bridge_deck') return stacked ? 'aboveGarage' : 'openSpan';
  return stacked ? 'underBridge' : 'besideBridge';
}

function updateScoreboard(rows, story, frame, time) {
  const last = story.frames.times_s.length - 1;
  for (const r of rows) {
    const sigma = story.scores.significance[frame]?.[r.index] ?? 0;
    const found = story.scores.found[frame]?.[r.index] ?? false;
    const layer = r.d.structure === 'bridge_deck' ? t('layerDeck') : t('layerRoof');
    r.row.querySelector('.name').textContent = `${t('defectKinds')[r.d.kind] ?? r.d.kind} · ${layer} ${t('where')[r.where]}`;
    r.row.querySelector('.sigma').textContent = `${sigma >= 0 ? '+' : ''}${sigma.toFixed(1)}σ`;
    const icon = r.row.querySelector('.icon');
    icon.textContent = found ? '✓' : frame >= last ? '✗' : '…';
    icon.className = `icon ${found ? 'found' : 'pending'}`;
    r.row.title = found ? t('found') : frame >= last ? t('missed') : t('notYet');
  }
}

function buildLegend(site) {
  const stops = (fn, n = 9) => Array.from({ length: n }, (_, i) => css(fn(i / (n - 1)))).join(',');
  const div = `linear-gradient(90deg, ${stops((f) => diverging(f * 2 - 1))})`;
  const seq = `linear-gradient(90deg, ${stops(sequential)})`;
  const moisture = `<div class="row"><div>${t('moisture')}</div><div class="bar" style="background:${seq}"></div>
      <div class="ticks"><span>${THETA_LOW.toFixed(2)}</span><span>${THETA_HIGH.toFixed(2)}</span></div></div>`;
  const words = `<div class="ticks"><span>${t('moreMaterial')}</span><span>${t('lessMaterial')}</span></div>`;
  document.getElementById('legend-gold').innerHTML = `
    <div class="row"><div>${t('goldMass')}</div><div class="bar" style="background:${div}"></div>
      <div class="ticks"><span>+${GOLD_FULL_KG_M2}</span><span>0</span><span>−${GOLD_FULL_KG_M2}</span></div>${words}</div>${moisture}`;
  document.getElementById('legend').innerHTML = `
    <div class="row"><div>${t('excess')}</div><div class="bar" style="background:${div}"></div>
      <div class="ticks"><span>−${EXCESS_FULL * 100}%</span><span>0</span><span>+${EXCESS_FULL * 100}%</span></div>${words}</div>${moisture}`;
}

class Timeline {
  constructor(canvas, story, onSeek) {
    this.canvas = canvas; this.story = story;
    const seek = (event) => {
      const rect = canvas.getBoundingClientRect();
      onSeek(Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)) * story.duration_s);
    };
    let dragging = false;
    canvas.addEventListener('pointerdown', (e) => { dragging = true; seek(e); });
    window.addEventListener('pointermove', (e) => { if (dragging) seek(e); });
    window.addEventListener('pointerup', () => { dragging = false; });
  }
  resize() {
    const ratio = Math.min(2, window.devicePixelRatio);
    this.canvas.width = this.canvas.clientWidth * ratio;
    this.canvas.height = this.canvas.clientHeight * ratio;
  }
  draw(time) {
    const c = this.canvas.getContext('2d');
    const w = this.canvas.width, h = this.canvas.height, d = this.story.duration_s;
    c.clearRect(0, 0, w, h);
    c.fillStyle = '#1d2024'; c.fillRect(0, 0, w, h);
    c.fillStyle = 'rgba(51, 140, 237, 0.55)';
    for (const [s, e] of this.story.rounds) c.fillRect((s / d) * w, h * 0.15, Math.max(1, ((e - s) / d) * w - 1), h * 0.4);
    c.fillStyle = 'rgba(0, 184, 148, 0.9)';
    for (const [s, e] of this.story.park_stops) c.fillRect((s / d) * w, h * 0.62, Math.max(1, ((e - s) / d) * w), h * 0.25);
    c.fillStyle = '#ffffff';
    c.fillRect((time / d) * w - 1, 0, 2, h);
  }
}

function wireControls(app, site, story) {
  const play = document.getElementById('play');
  const syncPlay = () => { play.textContent = state.playing ? '❚❚' : '▶'; };
  play.addEventListener('click', () => {
    if (state.time >= story.duration_s) state.time = 0;
    state.playing = !state.playing; syncPlay();
  });
  document.getElementById('speed').addEventListener('change', (e) => { state.speedMode = e.target.value; });
  const max = document.getElementById('max-particles');
  max.addEventListener('input', () => { state.maxParticles = Number(max.value); document.getElementById('max-label').textContent = max.value; });
  document.getElementById('show-muons').addEventListener('change', (e) => { state.showMuons = e.target.checked; });
  document.getElementById('show-neutrons').addEventListener('change', (e) => { state.showNeutrons = e.target.checked; });
  for (const b of document.querySelectorAll('#camera button')) b.addEventListener('click', () => {
    document.querySelectorAll('#camera button').forEach((x) => x.classList.toggle('active', x === b));
    app.setCamera(b.dataset.camera);
  });
  document.getElementById('lang').addEventListener('click', () => { lang = lang === 'en' ? 'hu' : 'en'; applyText(); app.refresh(); });
  window.addEventListener('keydown', (e) => { if (e.code === 'Space' && e.target === document.body) { e.preventDefault(); play.click(); } });
  syncPlay();
  app.refresh();
}

main().catch((error) => {
  document.getElementById('loading').textContent = `Could not load the recording: ${error}`;
  console.error(error);
});
