// Boots the game and runs the frame loop: input -> physics -> traffic and people -> rides -> camera -> draw.
import * as THREE from 'three';
import { input, attachKeyboard } from './input.js';
import { Car, TOP_SPEED, impactSeverity, curbJolt } from './car.js';
import { buildWorld } from './world.js';
import { buildCar } from './models.js';
import { roadPos, LANE_OUTER, N, PITCH, mulberry32 } from './layout.js';
import { Hud } from './hud.js';
import { Audio } from './audio.js';
import { Chat } from './chat.js';
import { Rides, REQUEST_SECONDS, MAX_DAMAGE } from './rides.js';
import { Traffic } from './traffic.js';
import { RoadRules } from './signals.js';
import { SignalView } from './signalView.js';
import { Pedestrians } from './pedestrians.js';
import { PedestrianView } from './pedestrianView.js';
import { Particles, SkidMarks, Debris } from './effects.js';
import { Props, PROP_TYPES, placeStreetFurniture } from './props.js';
import { decorateRoads } from './roads.js';
import { Vehicle } from './vehicle.js';
import { Atmosphere } from './weather.js';
import { connectPi } from './pi.js';

const canvas = document.getElementById('view');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.toneMapping = THREE.NeutralToneMapping;      // keeps the low-poly colours saturated
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0xcfe6f7, 260, 1700);
const camera = new THREE.PerspectiveCamera(62, 1, 0.5, 4000);

const ambient = new THREE.HemisphereLight(0xdcefff, 0xb0a48c, 1.9);
scene.add(ambient);
const sun = new THREE.DirectionalLight(0xfff1d6, 2.3);
sun.castShadow = true;
sun.shadow.mapSize.set(4096, 4096);
Object.assign(sun.shadow.camera, { left: -110, right: 110, top: 110, bottom: -110, near: 10, far: 420 });
sun.shadow.bias = -0.0005;
sun.shadow.normalBias = 0.5;
scene.add(sun, sun.target);

// ---- the city and everything standing in it
const world = buildWorld(scene);
const particles = new Particles(scene);
const skids = new SkidMarks(scene);
const debris = new Debris(scene);
const props = new Props(scene, world.circles, debris, particles);
const streetRng = mulberry32(77);                    // seeded, so the street furniture is the same every run
placeStreetFurniture(props, streetRng);
decorateRoads(scene, world.circles, props, streetRng);
props.build();
const signals = new SignalView(scene, world.circles);

// ---- the player's taxi
const car = new Car();
const taxi = buildCar({ taxi: true });
const taxiRoot = new THREE.Group();        // position and heading; the model inside leans and pitches
taxiRoot.add(taxi.group);
scene.add(taxiRoot);
const vehicle = new Vehicle(taxi, particles, debris);
// headlight beam: off by day, switched on by the weather at night and in rain
const headlights = new THREE.SpotLight(0xfff0c8, 0, 70, 0.55, 0.7, 1.4);
headlights.position.set(0, 0.9, 1.9);
headlights.target.position.set(0, -0.6, 16);
taxiRoot.add(headlights, headlights.target);
const atmosphere = new Atmosphere({ scene, world, sun, ambient, lamps: props.list.filter(p => p.type === 'lamp'), headlights, renderer });
const rules = new RoadRules();
// right-hand lane of a central north-south road, facing south
const toStart = () => car.place(roadPos(3) - LANE_OUTER, (roadPos(2) + roadPos(3)) / 2, 0);
toStart();

// ---- everyone else
const TRAFFIC_COLORS = [0xd9483b, 0x3b7dd9, 0xf2f2f2, 0x2f3542, 0x4caf6e, 0x9b59b6, 0xe08a2e, 0x8fa3b8, 0x1f8a8a, 0xc9b28a];
const TRAFFIC_TYPES = ['sedan', 'sedan', 'sedan', 'van', 'pickup'];
const pickFrom = list => list[Math.floor(Math.random() * list.length)];
const traffic = new Traffic(22, Math.random, car, () => {
  const model = buildCar({ color: pickFrom(TRAFFIC_COLORS), type: pickFrom(TRAFFIC_TYPES) });
  scene.add(model.group);
  return model.group;
});
const crowd = new Pedestrians(46, Math.random);
const crowdView = new PedestrianView(scene, crowd.people);

const hud = new Hud(world);
const audio = new Audio();
const chat = new Chat(hud, input, audio);
const rides = new Rides({ scene, car, hud, chat, audio, input, vehicle, taxi: { root: taxiRoot, doors: taxi.doors }, patience: () => atmosphere.patience });
traffic.onHonk = other => audio.honk(1 - Math.hypot(other.x - car.x, other.z - car.z) / 60);

// A shift (one game) ends after this many rides or this much driving, whichever comes first.
const SHIFT = { rides: 3, seconds: 180 };
const QUIT_HOLD = 3;          // seconds of holding green that end a shift early
hud.ridesGoal = SHIFT.rides;

const game = {
  state: 'menu',              // menu | playing | paused | over (the end-of-shift summary)
  shiftLeft: SHIFT.seconds,   // driving seconds left in this shift
  quitHold: 0,                // seconds green has been held, towards ending the shift early
  overAt: 0,                  // game.time when the shift ended
  manual: false,              // true: the frame loop only draws, and tests call tick() themselves
  time: 0,
  cameraMode: 0,
  cameraYaw: 0,
  groundY: 0,
  lean: 0,
  pitch: 0,
  lastForward: 0,
  impactCooldown: 0,
  shake: 0,
  surface: { height: 0, drag: 0, grip: 1, grass: false },     // what the taxi is driving on
  warned: false,              // the driver has been told the damage is affecting the car
};

// ---- camera
const CAMERAS = [
  { back: 9.5, up: 4.3, ahead: 4 },       // chase
  { back: 16, up: 9, ahead: 6 },          // far chase
  { back: 0.5, up: 46, ahead: 6 },        // overhead
];
const lookAt = new THREE.Vector3();
const angleDelta = (to, from) => Math.atan2(Math.sin(to - from), Math.cos(to - from));

function updateCamera(dt) {
  if (game.state === 'menu') {
    // slow orbit over the city behind the start screen
    const a = game.time * 0.05;
    camera.position.set(Math.cos(a) * 330, 150, Math.sin(a) * 330);
    camera.lookAt(0, 20, 0);
    return;
  }
  const mode = CAMERAS[game.cameraMode];
  game.cameraYaw += angleDelta(car.yaw, game.cameraYaw) * (1 - Math.exp(-5 * dt));
  const sx = Math.sin(game.cameraYaw), sz = Math.cos(game.cameraYaw);
  // pull the camera in if a building would sit between it and the car
  let back = mode.back + Math.abs(car.forwardSpeed) * 0.06;
  while (back > 3.5 && (world.blocked(car.x - sx * back, car.z - sz * back) || world.blocked(car.x - sx * back * 0.6, car.z - sz * back * 0.6))) back -= 0.75;
  game.shake *= Math.exp(-7 * dt);
  const jolt = () => (Math.random() - 0.5) * game.shake;
  camera.position.set(car.x - sx * back + jolt(), game.groundY + mode.up + jolt(), car.z - sz * back + jolt());
  lookAt.set(car.x + car.fx * mode.ahead, game.groundY + 1.3, car.z + car.fz * mode.ahead);
  camera.lookAt(lookAt);
  const fov = 62 + 5 * Math.min(1, car.speed / TOP_SPEED) + (car.boosting ? 12 : 0);
  camera.fov += (fov - camera.fov) * (1 - Math.exp(-4 * dt));
  camera.updateProjectionMatrix();
}

// ---- things that go wrong

function harm(points) {
  const wrecked = vehicle.hurt(points);
  if (vehicle.health >= 60) game.warned = false;         // repaired since the last warning
  else if (!game.warned && !wrecked) {
    game.warned = true;
    hud.toast(`The taxi is damaged: it pulls to the ${vehicle.side > 0 ? 'right' : 'left'} and is losing speed.`, 3.5);
  }
  if (!wrecked) return;
  // wrecked: the taxi stops dead and is towed
  car.vx = car.vz = 0;
  rides.breakdown();
}

function onImpact(hit) {
  if (hit.circle?.car) traffic.bump(hit.circle.car);
  const severity = impactSeverity(hit.speed);
  if (!severity || game.impactCooldown > 0) return;
  game.impactCooldown = 0.5;
  game.shake = Math.max(game.shake, 0.4 + severity);
  audio.thud(severity);
  particles.sparks(car.x + car.fx * 1.8, game.groundY + 0.6, car.z + car.fz * 1.8, 6 + Math.round(severity * 10));
  rides.report('crash', severity);
  harm(severity * 16);
}

/** The taxi went up or down a curb: a jolt, a little damage, and the rider notices. */
function onCurb() {
  const jolt = curbJolt(car.speed);
  if (!jolt) return;
  car.vx *= 1 - jolt.slow; car.vz *= 1 - jolt.slow;
  game.shake = Math.max(game.shake, 0.12 + jolt.damage * 0.08);
  audio.thud(0.15 + jolt.damage * 0.06);
  rides.report('curb');
  harm(jolt.damage);
}

function onPropBroken(prop) {
  const type = PROP_TYPES[prop.type];
  game.shake = Math.max(game.shake, 0.25 + type.slow * 2);
  audio.thud(0.2 + type.slow * 2);
  rides.report('prop', type);
  harm(type.harm);
}

// ---- one step of the game
const STEP = 1 / 120;

function stepPhysics(dt, circles) {
  const surface = world.surfaceAt(car.x, car.z), was = game.surface.height, worn = vehicle.handling;
  game.surface = surface;
  if (surface.height !== was) onCurb();
  car.power = worn.power;
  car.pull = worn.pull;
  car.grip = atmosphere.grip * surface.grip * worn.grip;
  car.update(dt, {
    steer: input.steer,
    drive: input.drive,
    handbrake: input.isDown('handbrake'),
    nitro: input.isDown('nitro'),
  }, surface.drag);
  for (const prop of props.hit(car)) onPropBroken(prop);
  const hit = car.collide(world.boxes, circles);
  if (hit.speed > 0) onImpact(hit);
}

/** Tyre marks, smoke and screech while the car slides; nitro flames. */
function tyreEffects(dt) {
  const sliding = car.speed > 5 && (car.slip > 3.2 || input.isDown('handbrake'));
  const hardBraking = car.braking && Math.abs(car.forwardSpeed) > 13;
  const y = game.groundY + 0.03;
  for (const side of [-1, 1]) {
    // rear wheels: 1.38 m behind the centre, 0.83 m either side
    const x = car.x - car.fx * 1.38 - car.fz * side * 0.83, z = car.z - car.fz * 1.38 + car.fx * side * 0.83;
    if (sliding || hardBraking) {
      skids.mark(side, x, y, z, car.yaw);
      if (sliding && Math.random() < dt * 14) particles.smoke(x, y + 0.2, z, 0xe6e6e6, 0.35);
    } else skids.lift(side);
    // grass and dirt thrown up by the wheels
    if (game.surface.grass && car.speed > 4 && Math.random() < dt * car.speed) particles.smoke(x, y + 0.15, z, Math.random() < 0.5 ? 0x5f8f3e : 0x7a5c3c, 0.3);
    if (car.boosting) particles.flame(car.x - car.fx * 2.35 + car.fz * side * 0.45, game.groundY + 0.42, car.z - car.fz * 2.35 - car.fx * side * 0.45, car.vx - car.fx * 5, car.vz - car.fz * 5);
  }
  audio.setScreech(sliding ? Math.min(1, car.slip / 8 + 0.3) : hardBraking ? 0.35 : 0);
  if (sliding) rides.report('skid', dt);
}

function tick(dt) {
  game.time += dt;
  const playing = game.state === 'playing';
  crowd.time = traffic.time;                 // people and cars read the same traffic lights
  crowd.update(dt, playing ? car : null);
  traffic.update(dt, playing ? car : { x: 1e6, z: 1e6 }, crowd.onRoad);
  signals.update(traffic.time);

  if (playing) {
    game.impactCooldown -= dt;
    const circles = world.circles.concat(traffic.circles);
    for (let left = dt; left > 1e-6; left -= STEP) stepPhysics(Math.min(STEP, left), circles);

    // road rules
    const broken = rules.update(car, traffic.time);
    if (broken.redLight) { rides.report('redLight'); audio.chime('bad'); }
    if (broken.wrongSide) rides.report('wrongSide', dt);
    if (world.surfaceAt(car.x, car.z).height > 0 && car.speed > 3) rides.report('sidewalk', dt);

    // people
    const { hits, scares } = crowd.checkCar(car);
    for (let n = 0; n < hits; n++) {
      rides.report('pedestrianHit');
      audio.thud(0.7);
      game.shake = Math.max(game.shake, 0.7);
      harm(5);
    }
    for (let n = 0; n < scares; n++) rides.report('pedestrianScare');

    tyreEffects(dt);
    props.update(dt, car);
    vehicle.update(dt, car, game.groundY);
    rides.update(dt);
    // the shift clock stops while the rating card is up
    if (rides.state !== 'rating') game.shiftLeft = Math.max(0, game.shiftLeft - dt);
    // green's job is a tap, so a long hold of it is free: it ends the shift early
    game.quitHold = input.isDown('accept') ? game.quitHold + dt : 0;
    hud.setQuit(game.quitHold > 0.6 ? Math.min(1, game.quitHold / QUIT_HOLD) : 0);
    if (rides.stats.rides >= SHIFT.rides && rides.state !== 'rating') endShift(`${SHIFT.rides} rides done`);
    else if (game.shiftLeft === 0) endShift("Time's up");
    else if (game.quitHold >= QUIT_HOLD) endShift('Ended early');
    pi.led(rides.state === 'request' ? 'pulse' : rides.state === 'rating' ? 'on' : 'off');   // the button glows when it has something to do
    hud.setDash(car, vehicle.health);
    hud.setObjective(rides.objective, car);
    hud.drawMaps({ car, route: rides.routePoints, pickup: rides.pickup, dropoff: rides.dropoff, traffic: traffic.cars });
    hud.tick(dt);
    hud.setClock(clock(game.shiftLeft));
    audio.setRain(atmosphere.rain);
    audio.setEngine(Math.min(1.4, car.speed / TOP_SPEED), Math.max(0, input.drive), car.boosting);
  }
  world.update(dt);
  atmosphere.update(dt, camera);
  particles.update(dt);
  debris.update(dt);
  crowdView.update(crowd.people, (x, z) => world.surfaceAt(x, z).height);

  // place and dress the taxi model
  const surface = world.surfaceAt(car.x, car.z);
  game.groundY += (surface.height - game.groundY) * (1 - Math.exp(-18 * dt));
  taxiRoot.position.set(car.x, game.groundY, car.z);
  taxiRoot.rotation.y = car.yaw;
  const fwd = car.forwardSpeed;
  const accel = dt > 0 ? (fwd - game.lastForward) / dt : 0;
  game.lastForward = fwd;
  const smooth = 1 - Math.exp(-8 * dt);
  game.lean += (car.steer * Math.min(1, Math.abs(fwd) / 14) * 0.07 - game.lean) * smooth;
  game.pitch += (Math.max(-0.05, Math.min(0.04, -accel * 0.0022)) - game.pitch) * smooth;
  taxi.group.rotation.set(game.pitch, 0, game.lean + vehicle.sag);
  for (const wheel of taxi.wheels) wheel.rotation.x += fwd * dt / 0.36;
  for (const pivot of taxi.steerPivots) pivot.rotation.y = -car.steer * 0.42;
  taxi.tailLights.emissiveIntensity = car.braking ? 2.4 : 0.35;

  sun.position.set(car.x, 0, car.z).add(atmosphere.sunOffset);
  sun.target.position.set(car.x, 0, car.z);
  updateCamera(dt);
}

function resize() {
  renderer.setSize(window.innerWidth, window.innerHeight, false);
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);
resize();

const clock = seconds => `${Math.floor(Math.ceil(seconds) / 60)}:${String(Math.ceil(seconds) % 60).padStart(2, '0')}`;
const average = list => list.length ? list.reduce((a, b) => a + b, 0) / list.length : null;

/** What the controller's screen shows (controller/meter.py draws it). */
function meterState() {
  if (game.state === 'menu') return { mode: 'menu' };
  const s = rides.stats, r = rides.request;
  const round = (v, step) => +(Math.round(v / step) * step).toFixed(2), rating = average(s.ratings);
  const state = {
    mode: game.state === 'paused' || game.state === 'over' ? game.state : rides.state,
    earned: round(s.earned, 0.01),
    rating: rating === null ? null : round(rating, 0.01),
    rides: s.rides,
    goal: SHIFT.rides,
    shift: Math.ceil(game.shiftLeft),
  };
  if (game.state === 'over') return Object.assign(state, { reason: game.overReason });
  if (r) Object.assign(state, { rider: r.rider.name, pickup: r.pickup.name, dropoff: r.dropoff.name, fare: r.fare });
  switch (rides.state) {
    case 'request': state.left = round(Math.max(0, rides.timer / REQUEST_SECONDS), 0.05); break;
    case 'toPickup': state.seconds = Math.floor(rides.waitSeconds); break;
    case 'inRide':
      state.seconds = Math.floor(rides.tripSeconds);
      state.par = Math.round(rides.par);
      state.comfort = round(Math.max(0, 1 - (rides.trip.damage + rides.trip.rules * 0.5) / MAX_DAMAGE), 0.05);
      break;
    case 'rating': Object.assign(state, { overall: rides.lastResult?.overall ?? 0, pay: round(rides.lastPay ?? 0, 0.01) }); break;
  }
  return state;
}

let last = performance.now();
function frame(now) {
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  if (game.state !== 'paused' && !game.manual) tick(dt);
  pi.meter(meterState());
  renderer.render(scene, camera);
  requestAnimationFrame(frame);
}

// ---- controls that are not driving
attachKeyboard();
const pi = connectPi(input, text => hud.toast(text, 2.5), m => chat.heard(m), mode => onSteering(mode));
chat.pi = pi;
// Sound may only start after a click or key on the page. If the Pi's button started the game,
// the sound waits for the first one.
// iPad Safari only counts the end of a touch (or a click), not its start. Each one creates the sound
// if it is not there yet and wakes it.
const wakeSound = () => {
  audio.start();
  audio.ctx?.resume();
  if (audio.ctx) document.getElementById('tap-sound').hidden = true;
};
for (const kind of ['pointerdown', 'pointerup', 'touchend', 'click', 'keydown']) window.addEventListener(kind, wakeSound, { capture: true });
document.getElementById('tap-sound').hidden = !matchMedia('(pointer: coarse)').matches;   // touch screens only
input.onPress('camera', () => { game.cameraMode = (game.cameraMode + 1) % CAMERAS.length; });
input.onPress('reset', () => {
  if (game.state !== 'playing') return;
  // back into the right-hand lane of the nearest north-south road, facing south
  const k = Math.max(0, Math.min(N, Math.round((car.x - roadPos(0)) / PITCH)));
  const j = Math.max(0, Math.min(N - 1, Math.floor((car.z - roadPos(0)) / PITCH)));
  car.place(roadPos(k) - LANE_OUTER, roadPos(j) + PITCH / 2, 0);
  game.cameraYaw = 0;
});
input.onPress('pause', () => {
  if (game.state !== 'playing' && game.state !== 'paused') return;
  game.state = game.state === 'paused' ? 'playing' : 'paused';
  document.getElementById('paused').hidden = game.state !== 'paused';
  if (game.state === 'paused') audio.silenceEngine();
});
input.onPress('map', () => { if (game.state === 'playing') hud.toggle('bigmap'); });
input.onPress('help', () => { if (game.state !== 'menu') hud.toggle('help'); });
input.on('horn', down => audio.horn(down && game.state === 'playing'));
input.onPress('mute', () => hud.toast(audio.toggleMute() ? 'Sound off' : 'Sound on', 1.5));
input.onPress('time', () => { if (game.state === 'playing') { atmosphere.skip(3); hud.toast('Three hours later...', 1.5); } });
input.onPress('weather', () => { if (game.state === 'playing') hud.toast(atmosphere.toggleRain() ? 'Rain is coming in.' : 'The rain is clearing.', 2); });

// Which control the Pi says steers now. A swap mid-drive gets the big warning; the quiet switch
// back to the joystick between games only updates the corner.
let steering = null;
function onSteering(mode) {
  if (mode && steering && mode !== steering && game.state === 'playing') {
    hud.flashSteering(mode);
    audio.chime('swap');
  }
  steering = mode;
  hud.setSteering(mode);
}

// ---- the tutorial, between the start screen and going online: green steps forward, red back
const pages = [...document.querySelectorAll('#tutorial .page')];
let page = -1;                                  // -1: the start screen
function showPage(n) {
  page = n;
  document.getElementById('start').hidden = n >= 0;
  document.getElementById('tutorial').hidden = n < 0;
  pages.forEach((p, k) => { p.hidden = k !== n; });
  document.getElementById('tut-dots').textContent = pages.map((_, k) => (k === n ? '●' : '○')).join('');
}
function nextPage() {
  if (game.state !== 'menu') return;
  if (page === pages.length - 1) goOnline();
  else showPage(page + 1);
}
function previousPage() {
  if (game.state === 'menu' && page >= 0) showPage(page - 1);
}
document.getElementById('go-online').addEventListener('click', nextPage);
document.getElementById('tut-go').addEventListener('click', goOnline);
input.onPress('accept', nextPage);
input.onPress('decline', previousPage);

function goOnline() {
  if (game.state !== 'menu') return;
  game.state = 'playing';
  game.cameraYaw = car.yaw;
  document.getElementById('start').hidden = true;
  document.getElementById('tutorial').hidden = true;
  document.getElementById('hud').hidden = false;
  audio.start();
  rides.start();
}

/** The shift is over: freeze the taxi and show what it earned. */
function endShift(reason) {
  game.state = 'over';
  game.overAt = game.time;
  game.overReason = reason;
  game.quitHold = 0;
  hud.setQuit(0);
  rides.stop();
  audio.silenceEngine();
  document.getElementById('bigmap').hidden = true;
  pi.led('on');                                 // the green button: play again
  const s = rides.stats, rating = average(s.ratings);
  document.getElementById('over-reason').textContent = reason;
  document.getElementById('over-earned').textContent = (s.earned < 0 ? '−$' : '$') + Math.abs(s.earned).toFixed(2);
  document.getElementById('over-rating').textContent = rating === null ? '–' : `★ ${rating.toFixed(2)}`;
  document.getElementById('over-rides').textContent = `${s.rides} / ${SHIFT.rides}`;
  document.getElementById('over-time').textContent = clock(SHIFT.seconds - game.shiftLeft);
  document.getElementById('over').hidden = false;
}

/** Reset for another shift from the same corner, with a repaired taxi. */
function resetShift() {
  document.getElementById('over').hidden = true;
  toStart();
  game.cameraYaw = car.yaw;
  vehicle.repair();
  game.warned = false;
  game.shiftLeft = SHIFT.seconds;
}
const summaryUp = () => game.state === 'over' && game.time - game.overAt >= 1.5;   // a beat, so a stray press keeps the summary up

/** The same player goes again, straight back online. */
function newShift() {
  if (!summaryUp()) return;
  resetShift();
  game.state = 'playing';
  rides.start();
}
/** Someone new sits down: back to the start screen and the tutorial. */
function newPlayer() {
  if (!summaryUp()) return;
  resetShift();
  game.state = 'menu';
  document.getElementById('hud').hidden = true;
  showPage(-1);
}
document.getElementById('play-again').addEventListener('click', newShift);
input.onPress('accept', newShift);
input.onPress('decline', newPlayer);

// Handles for the browser console and for automated checks.
window.game = { game, car, world, input, scene, camera, renderer, tick, goOnline, endShift, newShift, newPlayer, onSteering, nextPage, pi, meterState, rides, traffic, crowd, props, vehicle, particles, atmosphere, hud, chat, audio };

requestAnimationFrame(frame);
