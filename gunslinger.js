// Gunslinger: a workout timer with very large text and spoken cues.
// Web version of gunslinger_gtk.py; the two share exercise lists and sounds.
//
// Tap to start, pause and resume. With a keyboard: SPACE and Q as on the desktop.
"use strict";

// ---- Settings you may want to change (keep in step with gunslinger_gtk.py) ----
const COUNTDOWN_SECONDS = 60;
const WARNING_TIME = 15;
const NUM_EXERCISES = 10;
const INTRO_SECONDS = 5;
const STOP_SECONDS = 2; // how long STOP stays up
const REST_SECONDS = 20; // rest between exercises, after STOP
const COMPLETE_SECONDS = 3;

const ODD_DAY_FILE = "exercises_a.txt";
const EVEN_DAY_FILE = "exercises_b.txt";
const SPEECH = {
  start: "sounds/Push it!.wav",
  switch: "sounds/And switch!.wav", // halfway through exercises marked "*"
  warning: "sounds/15 seconds to go.wav",
  stop: "sounds/And stop!.wav",
};
const FONT = "system-ui, Roboto, 'Noto Sans', sans-serif";

// phase: [background, text]
const COLOURS = {
  message: ["#ffd500", "#000000"],
  ready: ["#ffd500", "#000000"],
  work: ["#00245c", "#ffffff"],
  warning: ["#35e06f", "#000000"],
  stop: ["#b00000", "#ffffff"],
  rest: ["#c8a2c8", "#000000"], // lilac
  paused: ["#000000", "#ffd500"],
  complete: ["#000000", "#ffffff"],
};

// ---- Exercises ----

function parseExercise(line) {
  const name = line.replace(/[+*\s]+$/, "");
  const marks = line.slice(name.length);
  return {
    name: name.trim().replace(/\s+/g, " "),
    heavy: marks.includes("+"),
    switch: marks.includes("*"),
  };
}

function parseExercises(text, path) {
  const exercises = text.split(/\r?\n/).map(parseExercise).filter((e) => e.name);
  if (exercises.length < NUM_EXERCISES) {
    throw new Error(`${path} needs at least\n${NUM_EXERCISES} exercises, but has ${exercises.length}`);
  }
  return exercises;
}

function exercisesFile(day) {
  return day.getDate() % 2 ? ODD_DAY_FILE : EVEN_DAY_FILE;
}

function shuffled(items) {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

async function download(path) {
  const response = await fetch(encodeURI(path));
  if (!response.ok) throw new Error(`Can't load\n${path}`);
  return response;
}

// ---- Sound ----

class Sounds {
  constructor() {
    this.buffers = {};
    this.context = null;
  }

  /** Prepares every sound up front so each one plays without delay. */
  async load() {
    const decoder = new OfflineAudioContext(1, 1, 44100);
    this.buffers.beep = this.makeBeep(decoder);
    await Promise.all(Object.entries(SPEECH).map(async ([name, path]) => {
      const data = await (await download(path)).arrayBuffer();
      this.buffers[name] = await decoder.decodeAudioData(data);
    }));
  }

  makeBeep(context, freq = 1000, seconds = 0.2, rate = 44100) {
    const n = Math.floor(rate * seconds);
    const fade = rate / 100; // fade the ends to avoid clicks
    const buffer = context.createBuffer(1, n, rate);
    const samples = buffer.getChannelData(0);
    for (let i = 0; i < n; i++) {
      samples[i] = (12000 / 32768) * Math.min(1, i / fade, (n - i) / fade)
        * Math.sin((2 * Math.PI * freq * i) / rate);
    }
    return buffer;
  }

  /** Browsers only allow sound after a tap, so call this from every tap. */
  unlock() {
    this.context ??= new AudioContext();
    if (this.context.state !== "running") this.context.resume().catch(() => {});
  }

  play(name) {
    const source = this.context.createBufferSource();
    source.buffer = this.buffers[name];
    source.connect(this.context.destination);
    source.start();
  }
}

// ---- Workout: tracks where we are. Knows nothing about the display. ----

class Workout {
  constructor(exercises, play) {
    this.exercises = exercises;
    this.play = play;
    this.index = 0;
    this.elapsed = 0; // seconds into the current exercise
    this.paused = false;
    this.finished = false;
    this.workEnd = INTRO_SECONDS + COUNTDOWN_SECONDS;
    this.loadCues();
  }

  loadCues() {
    this.cues = [];
    for (let s = 0; s < INTRO_SECONDS; s++) this.cues.push([s, "beep"]);
    this.cues.push([INTRO_SECONDS, "start"]);
    this.cues.push([this.workEnd - WARNING_TIME, "warning"]);
    this.cues.push([this.workEnd, "stop"]);
    if (!this.complete && this.exercises[this.index].switch) {
      this.cues.push([INTRO_SECONDS + COUNTDOWN_SECONDS / 2, "switch"]);
      this.cues.sort((a, b) => a[0] - b[0]);
    }
  }

  get complete() {
    return this.index >= this.exercises.length;
  }

  get phase() {
    if (this.complete) return "complete";
    if (this.elapsed < INTRO_SECONDS) return "ready";
    if (this.elapsed >= this.workEnd + STOP_SECONDS) return "rest";
    if (this.elapsed >= this.workEnd) return "stop";
    return this.remaining <= WARNING_TIME ? "warning" : "work";
  }

  /** Exact seconds left, held at the full time during the intro. */
  get remaining() {
    return Math.min(COUNTDOWN_SECONDS, Math.max(0, this.workEnd - this.elapsed));
  }

  get restRemaining() {
    return Math.max(0, this.workEnd + STOP_SECONDS + REST_SECONDS - this.elapsed);
  }

  advance(seconds) {
    if (this.paused || this.finished) return;
    this.elapsed += seconds;
    if (this.complete) {
      this.finished = this.elapsed >= COMPLETE_SECONDS;
      return;
    }
    while (this.cues.length && this.cues[0][0] <= this.elapsed) {
      this.play(this.cues.shift()[1]);
    }
    let length = this.workEnd + STOP_SECONDS;
    if (this.index < this.exercises.length - 1) length += REST_SECONDS; // no rest after the last
    if (this.elapsed >= length) {
      this.elapsed -= length;
      this.index += 1;
      this.loadCues();
    }
  }
}

// ---- Drawing: all text is scaled to fill the space it is given ----

const canvas = document.getElementById("screen");
const ctx = canvas.getContext("2d");
const LINE_STEP = 115; // between lines of text, at the 100px measuring size
const measured = new Map();

function setFont(size) {
  ctx.font = `bold ${size}px ${FONT}`;
}

/** Measures the inked area of text at 100px. */
function measure(text) {
  if (!measured.has(text)) {
    setFont(100);
    const lines = text.split("\n").map((line) => {
      const m = ctx.measureText(line);
      return {
        line,
        left: m.actualBoundingBoxLeft,
        width: m.actualBoundingBoxLeft + m.actualBoundingBoxRight,
        ascent: m.actualBoundingBoxAscent,
        descent: m.actualBoundingBoxDescent,
      };
    });
    const top = Math.max(...lines.map((l, i) => l.ascent - i * LINE_STEP));
    const bottom = Math.max(...lines.map((l, i) => l.descent + i * LINE_STEP));
    measured.set(text, {
      lines,
      top,
      width: Math.max(1, ...lines.map((l) => l.width)),
      height: Math.max(1, top + bottom),
    });
  }
  return measured.get(text);
}

function fitSize(text, w, h) {
  const m = measure(text);
  return 100 * Math.min(w / m.width, h / m.height);
}

/**
 * Draws text centred in a box, as large as fits. sizeAs sizes the text as if it
 * were that string, so that a changing number keeps a constant size.
 */
function drawText(text, x, y, w, h, sizeAs = text) {
  const size = fitSize(sizeAs, w, h) * 0.98;
  const scale = size / 100;
  const m = measure(text);
  setFont(size);
  const firstBaseline = y + (h - m.height * scale) / 2 + m.top * scale;
  m.lines.forEach((l, i) => {
    ctx.fillText(l.line, x + (w - l.width * scale) / 2 + l.left * scale,
      firstBaseline + i * LINE_STEP * scale);
  });
}

/** Breaks text over one or two lines, whichever allows larger letters. */
function bestWrap(text, w, h) {
  const words = text.split(" ");
  let best = text;
  for (let i = 1; i < words.length; i++) {
    const choice = `${words.slice(0, i).join(" ")}\n${words.slice(i).join(" ")}`;
    if (fitSize(choice, w, h) > fitSize(best, w, h)) best = choice;
  }
  return best;
}

function roundedRect(x, y, w, h, radius) {
  const r = Math.min(radius, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** Draws a dumbbell centred in a box: big and chunky, or small and slim. */
function drawDumbbell(heavy, x, y, w, h) {
  const unit = Math.min(w / 200, h / 100); // designed on a 200 x 100 grid
  const thickness = heavy ? 22 : 10;
  // Each plate: distance from the middle to its inner edge, width, height
  const plates = heavy
    ? [[34, 24, 100], [61, 20, 80], [84, 12, 48]]
    : [[40, 14, 50], [56, 10, 34]];
  ctx.save();
  ctx.translate(x + w / 2, y + h / 2);
  ctx.scale(unit, unit);
  ctx.fillRect(-50, -thickness / 2, 100, thickness);
  for (const [inner, width, height] of plates) {
    for (const left of [inner, -inner - width]) {
      roundedRect(left, -height / 2, width, height, 5);
      ctx.fill();
    }
  }
  ctx.restore();
}

/** Draws the dumbbell with HEAVY or LIGHT beside it. */
function drawWeightsRow(heavy, x, y, w, h) {
  drawDumbbell(heavy, x, y, w * 0.42, h);
  drawText(heavy ? "HEAVY" : "LIGHT", x + w * 0.46, y, w * 0.54, h, "HEAVY");
}

/** Draws the time bar along the bottom. */
function drawBar(w, h, m, fraction, filled = true) {
  const y = h * 0.84;
  const height = h * 0.16 - m;
  const line = Math.max(3, h * 0.008);
  ctx.lineWidth = line;
  ctx.strokeRect(m + line / 2, y + line / 2, w - 2 * m - line, height - line);
  if (filled) ctx.fillRect(m, y, (w - 2 * m) * fraction, height);
}

/** The QUIT button on the pause screen. */
function quitBox(w, h) {
  const m = Math.min(w, h) * 0.04;
  return { x: w * 0.7, y: h * 0.62, w: w * 0.3 - m, h: h * 0.38 - m };
}

function drawScreen(w, h) {
  const phase = !workout ? "message" : workout.paused ? "paused" : workout.phase;
  const [background, text] = COLOURS[phase];
  ctx.fillStyle = background;
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = ctx.strokeStyle = text;
  const m = Math.min(w, h) * 0.04; // margin
  const fullW = w - 2 * m;
  const row = (string, top, height, { x = m, width = fullW, sizeAs } = {}) =>
    drawText(string, x, h * top, width, h * height, sizeAs);

  if (phase === "message") {
    row(message, 0.1, 0.8);
    return;
  }
  if (phase === "paused") {
    row("PAUSED", 0.04, 0.5);
    row("TAP to\nresume", 0.62, 0.34, { width: w * 0.6 });
    const q = quitBox(w, h);
    ctx.lineWidth = Math.max(3, h * 0.008);
    roundedRect(q.x, q.y, q.w, q.h, m);
    ctx.stroke();
    drawText("QUIT", q.x + m, q.y + m, q.w - 2 * m, q.h - 2 * m);
    return;
  }
  if (phase === "complete") {
    row("WORKOUT\nCOMPLETE!", 0.04, 0.92);
    return;
  }

  const exercise = workout.exercises[workout.index + (phase === "rest" ? 1 : 0)];
  const left = `${workout.exercises.length - workout.index} LEFT`;
  const nameRow = (top, height) =>
    row(bestWrap(exercise.name, fullW, h * height), top, height);
  const rightSide = { x: w * 0.6, width: w * 0.4 - m };

  if (phase === "rest") {
    row("NEXT", 0.03, 0.08);
    nameRow(0.14, 0.19);
    drawWeightsRow(exercise.heavy, m, h * 0.37, fullW, h * 0.19);
    row("REST", 0.6, 0.2, { width: w * 0.52 });
    row(String(Math.ceil(workout.restRemaining)), 0.6, 0.2, { ...rightSide, sizeAs: "00" });
    drawBar(w, h, m, workout.restRemaining / REST_SECONDS);
  } else if (phase === "ready") {
    nameRow(0.04, 0.26);
    drawWeightsRow(exercise.heavy, m, h * 0.34, fullW, h * 0.22);
    row("READY", 0.6, 0.2, { width: w * 0.52 });
    row(left, 0.62, 0.16, { ...rightSide, sizeAs: "10 LEFT" });
    drawBar(w, h, m, 1, workout.elapsed % 1 < 0.5); // pulses during the intro
  } else {
    nameRow(0.04, 0.34);
    if (phase === "stop") {
      row("STOP", 0.42, 0.38, { width: w * 0.66 });
    } else {
      row(String(Math.ceil(workout.remaining)), 0.42, 0.38, { width: w * 0.66, sizeAs: "00" });
    }
    row(left.replace(" ", "\n"), 0.42, 0.38,
      { x: w * 0.7, width: w * 0.3 - m, sizeAs: "10\nLEFT" });
    drawBar(w, h, m, workout.remaining / COUNTDOWN_SECONDS);
  }
}

function draw() {
  const scale = window.devicePixelRatio || 1;
  const w = Math.round(canvas.clientWidth * scale);
  const h = Math.round(canvas.clientHeight * scale);
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  drawScreen(w, h);
}

// ---- App ----

const sounds = new Sounds();
let routines = null; // exercises by file name, once loaded
let workout = null; // null while on the start screen
let message = "LOADING";
let soundsLoaded = false;
let last = 0;
let timer = null;
let wakeLock = null;

/** Loads anything missing and re-reads the exercise lists, which may have changed. */
async function load() {
  try {
    const files = [ODD_DAY_FILE, EVEN_DAY_FILE];
    const lists = await Promise.all(files.map(async (file) =>
      [file, parseExercises(await (await download(file)).text(), file)]));
    routines = Object.fromEntries(lists);
    if (!soundsLoaded) await sounds.load();
    soundsLoaded = true;
    message = "TAP TO\nSTART";
  } catch (error) {
    console.error(error);
    if (!(error instanceof TypeError && soundsLoaded)) { // offline: keep what we have
      routines = null;
      message = `${error.message}\nTap to try again`;
    }
  }
  if (!workout) draw();
}

/** Stops the screen blanking mid-workout. */
async function keepAwake() {
  try {
    const lock = await navigator.wakeLock.request("screen");
    if (workout) {
      wakeLock?.release();
      wakeLock = lock;
    } else {
      lock.release();
    }
  } catch (error) {
    console.warn("Can't keep the screen awake:", error);
  }
}

function goFullscreen() {
  const installed = matchMedia("(display-mode: fullscreen), (display-mode: standalone)").matches;
  if (!installed && !document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().catch(() => {});
  }
}

function start() {
  const exercises = shuffled(routines[exercisesFile(new Date())]).slice(0, NUM_EXERCISES);
  workout = new Workout(exercises, (name) => sounds.play(name));
  goFullscreen();
  keepAwake();
  last = performance.now();
  timer = setInterval(tick, 50);
  tick();
}

/** Leaves full screen and returns to the start screen. Pages can't close themselves. */
function finish() {
  clearInterval(timer);
  workout = null;
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  wakeLock?.release();
  wakeLock = null;
  draw();
  load();
}

function tick() {
  const now = performance.now();
  workout.advance((now - last) / 1000);
  last = now;
  if (workout.finished) finish();
  else draw();
}

function togglePause() {
  if (workout.complete) return;
  workout.paused = !workout.paused;
  draw();
}

function startOrPause() {
  sounds.unlock();
  if (workout) {
    togglePause();
  } else if (routines && soundsLoaded) {
    start();
  } else {
    message = "LOADING";
    draw();
    load();
  }
}

// "click" rather than "pointerdown": browsers only allow sound and fullscreen from it
canvas.addEventListener("click", (event) => {
  if (workout?.paused) {
    const q = quitBox(canvas.clientWidth, canvas.clientHeight);
    const { offsetX: x, offsetY: y } = event;
    if (x >= q.x && x <= q.x + q.w && y >= q.y && y <= q.y + q.h) {
      finish();
      return;
    }
  }
  startOrPause();
});

document.addEventListener("keydown", (event) => {
  if (event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === " ") {
    event.preventDefault();
    startOrPause();
  } else if (event.key.toLowerCase() === "q" && workout) {
    finish();
  }
});

// Browsers stall hidden pages, so switching away pauses the workout.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    if (workout && !workout.paused) togglePause();
  } else if (workout) {
    keepAwake(); // the lock is dropped whenever the page is hidden
  } else {
    load();
  }
});

window.addEventListener("resize", draw);

draw();
load();
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch((error) => console.warn("No offline copy:", error));
}
