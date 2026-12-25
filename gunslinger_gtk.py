#!/usr/bin/env python3
"""Gunslinger: a workout timer with very large text and spoken cues.

Odd dates use the exercises in exercises_a.txt, even dates exercises_b.txt.
Each line is one exercise. Marks at the end of a line, in any order:
  +  use the heavier dumbbells
  *  swap sides halfway through ("And switch!")

Keys: SPACE pauses and resumes, Q quits.
"""
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from collections import namedtuple
from datetime import date
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

# ---- Settings you may want to change ----
COUNTDOWN_SECONDS = 60
WARNING_TIME = 15
NUM_EXERCISES = 10
INTRO_SECONDS = 5
STOP_SECONDS = 2        # how long STOP stays up
REST_SECONDS = 20       # rest between exercises, after STOP
COMPLETE_SECONDS = 3

# Spoken phrases are recorded once with Piper and kept in SOUNDS_DIR. New
# wording is recorded automatically; delete the folder to re-record everything,
# for example after changing the voice.
VOICE = Path.home() / ".local/share/piper-voices/en_US-ljspeech-high.onnx"
SOUNDS_DIR = Path(__file__).resolve().parent / "sounds"
SAY_START = "Push it!"
SAY_WARNING = f"{WARNING_TIME} seconds to go"
SAY_STOP = "And stop!"
SAY_SWITCH = "And switch!"   # halfway through exercises marked "*"

ODD_DAY_FILE = Path(__file__).resolve().parent / "exercises_a.txt"
EVEN_DAY_FILE = Path(__file__).resolve().parent / "exercises_b.txt"
FONT = "Sans Bold"

# phase: (background, text)
COLOURS = {
    "ready": ("#ffd500", "#000000"),
    "work": ("#00245c", "#ffffff"),
    "warning": ("#35e06f", "#000000"),
    "stop": ("#b00000", "#ffffff"),
    "rest": ("#c8a2c8", "#000000"),  # lilac
    "paused": ("#000000", "#ffd500"),
    "complete": ("#000000", "#ffffff"),
}


Exercise = namedtuple("Exercise", "name heavy switch", defaults=(False, False))


def parse_exercise(line):
    name = line.rstrip("+* \t")
    marks = line[len(name):]
    return Exercise(" ".join(name.split()), "+" in marks, "*" in marks)


def exercises_file(day):
    """Choose the routine from the day of the month, so nothing is stored."""
    return ODD_DAY_FILE if day.day % 2 else EVEN_DAY_FILE


def load_exercises(path):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        sys.exit(f"Can't read the exercise list: {e}")
    exercises = [e for e in map(parse_exercise, lines) if e.name]
    if len(exercises) < NUM_EXERCISES:
        sys.exit(f"{path} needs at least {NUM_EXERCISES} exercises, "
                 f"but has {len(exercises)}.")
    return exercises


def add_silence(path, seconds=0.4):
    """Add silence to the end of a recording so its last sound isn't cut off."""
    with wave.open(str(path), "rb") as r:
        params, frames = r.getparams(), r.readframes(r.getnframes())
    padding = bytes(int(params.framerate * seconds) * params.sampwidth * params.nchannels)
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(frames + padding)


class Sounds:
    """Prepares every sound up front so each one plays without delay."""

    def __init__(self):
        if not shutil.which("pw-play"):
            sys.exit("pw-play is needed for sound but isn't installed.")
        self._tmp = tempfile.TemporaryDirectory(prefix="gunslinger-")
        beep = Path(self._tmp.name) / "beep.wav"
        self._write_beep(beep)
        self.files = {
            "beep": beep,
            "start": self._speech(SAY_START),
            "switch": self._speech(SAY_SWITCH),
            "warning": self._speech(SAY_WARNING),
            "stop": self._speech(SAY_STOP, slowness=1.3),
        }

    def _speech(self, text, slowness=1.0):
        """Return the recording of text, making it first if necessary."""
        path = SOUNDS_DIR / f"{text.replace('/', '-')}.wav"
        if path.exists():
            return path
        SOUNDS_DIR.mkdir(exist_ok=True)
        unfinished = Path(self._tmp.name) / "speech.wav"
        try:
            subprocess.run(["/usr/bin/python3", "-m", "piper", "-m", str(VOICE),
                            "--length-scale", str(slowness),
                            "-f", str(unfinished), "--", text], check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            sys.exit(f"Couldn't record {text!r} with Piper: {e}")
        add_silence(unfinished)
        shutil.move(unfinished, path)
        return path

    def _write_beep(self, path, freq=1000, seconds=0.2, rate=44100):
        n = int(rate * seconds)
        fade = rate // 100  # fade the ends to avoid clicks
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(
                struct.pack("<h", int(12000 * min(1, i / fade, (n - i) / fade)
                                      * math.sin(2 * math.pi * freq * i / rate)))
                for i in range(n)))

    def play(self, name):
        subprocess.Popen(["pw-play", str(self.files[name])],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Workout:
    """Tracks where we are in the workout. Knows nothing about the display."""

    def __init__(self, exercises, play):
        self.exercises = exercises
        self.play = play
        self.index = 0
        self.elapsed = 0.0  # seconds into the current exercise
        self.paused = False
        self.finished = False
        self.work_end = INTRO_SECONDS + COUNTDOWN_SECONDS
        self._load_cues()

    def _load_cues(self):
        self._cues = [(s, "beep") for s in range(INTRO_SECONDS)] + [
            (INTRO_SECONDS, "start"),
            (self.work_end - WARNING_TIME, "warning"),
            (self.work_end, "stop"),
        ]
        if not self.complete and self.exercises[self.index].switch:
            self._cues.append((INTRO_SECONDS + COUNTDOWN_SECONDS / 2, "switch"))
            self._cues.sort(key=lambda cue: cue[0])

    @property
    def complete(self):
        return self.index >= len(self.exercises)

    @property
    def phase(self):
        if self.complete:
            return "complete"
        if self.elapsed < INTRO_SECONDS:
            return "ready"
        if self.elapsed >= self.work_end + STOP_SECONDS:
            return "rest"
        if self.elapsed >= self.work_end:
            return "stop"
        return "warning" if self.remaining <= WARNING_TIME else "work"

    @property
    def remaining(self):
        """Exact seconds left, held at the full time during the intro."""
        return min(COUNTDOWN_SECONDS, max(0.0, self.work_end - self.elapsed))

    @property
    def rest_remaining(self):
        return max(0.0, self.work_end + STOP_SECONDS + REST_SECONDS - self.elapsed)

    def advance(self, seconds):
        if self.paused or self.finished:
            return
        self.elapsed += seconds
        if self.complete:
            self.finished = self.elapsed >= COMPLETE_SECONDS
            return
        while self._cues and self._cues[0][0] <= self.elapsed:
            self.play(self._cues.pop(0)[1])
        length = self.work_end + STOP_SECONDS
        if self.index < len(self.exercises) - 1:  # no rest after the last one
            length += REST_SECONDS
        if self.elapsed >= length:
            self.elapsed -= length
            self.index += 1
            self._load_cues()


# ---- Drawing: all text is scaled to fill the space it is given ----

def set_colour(cr, colour):
    rgba = Gdk.RGBA()
    rgba.parse(colour)
    cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)


def make_layout(cr, text, size):
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription(FONT)
    font.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_line_spacing(0.85)
    layout.set_text(text, -1)
    return layout


def fit_size(cr, text, w, h):
    ink, _ = make_layout(cr, text, 100).get_pixel_extents()
    return 100 * min(w / max(1, ink.width), h / max(1, ink.height))


def draw_text(cr, text, x, y, w, h, size_as=None):
    """Draw text centred in a box, as large as fits.

    size_as sizes the text as if it were that string, so that a changing
    number keeps a constant size.
    """
    layout = make_layout(cr, text, fit_size(cr, size_as or text, w, h) * 0.98)
    ink, _ = layout.get_pixel_extents()
    cr.move_to(x + (w - ink.width) / 2 - ink.x, y + (h - ink.height) / 2 - ink.y)
    PangoCairo.show_layout(cr, layout)


def best_wrap(cr, text, w, h):
    """Break text over one or two lines, whichever allows larger letters."""
    words = text.split()
    choices = [text] + [" ".join(words[:i]) + "\n" + " ".join(words[i:])
                        for i in range(1, len(words))]
    return max(choices, key=lambda c: fit_size(cr, c, w, h))


def rounded_rect(cr, x, y, w, h, radius):
    radius = min(radius, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - radius, y + radius, radius, -math.pi / 2, 0)
    cr.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
    cr.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
    cr.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    cr.close_path()


def draw_dumbbell(cr, heavy, x, y, w, h):
    """Draw a dumbbell centred in a box: big and chunky, or small and slim."""
    unit = min(w / 200, h / 100)  # the picture is designed on a 200 x 100 grid
    if heavy:
        handle = (100, 22)                              # length, thickness
        plates = [(34, 24, 100), (61, 20, 80), (84, 12, 48)]
    else:
        handle = (100, 10)
        plates = [(40, 14, 50), (56, 10, 34)]
    # Each plate: distance from the middle to its inner edge, width, height
    cr.save()
    cr.translate(x + w / 2, y + h / 2)
    cr.scale(unit, unit)
    length, thickness = handle
    cr.rectangle(-length / 2, -thickness / 2, length, thickness)
    cr.fill()
    for inner, width, height in plates:
        for left in (inner, -inner - width):
            rounded_rect(cr, left, -height / 2, width, height, 5)
            cr.fill()
    cr.restore()


def draw_weights_row(cr, heavy, x, y, w, h):
    """Draw the dumbbell with HEAVY or LIGHT beside it."""
    draw_dumbbell(cr, heavy, x, y, w * 0.42, h)
    draw_text(cr, "HEAVY" if heavy else "LIGHT", x + w * 0.46, y, w * 0.54, h,
              size_as="HEAVY")


def draw_bar(cr, w, h, m, fraction, filled=True):
    """Draw the time bar along the bottom."""
    bar_y, bar_h = h * 0.84, h * 0.16 - m
    line = max(3, h * 0.008)
    cr.set_line_width(line)
    cr.rectangle(m + line / 2, bar_y + line / 2, w - 2 * m - line, bar_h - line)
    cr.stroke()
    if filled:
        cr.rectangle(m, bar_y, (w - 2 * m) * fraction, bar_h)
        cr.fill()


def draw_workout(cr, w, h, workout):
    phase = "paused" if workout.paused else workout.phase
    background, text = COLOURS[phase]
    set_colour(cr, background)
    cr.paint()
    set_colour(cr, text)
    m = min(w, h) * 0.04  # margin
    full_w = w - 2 * m

    def text_row(string, top, height, x=m, width=full_w, **kwargs):
        draw_text(cr, string, x, h * top, width, h * height, **kwargs)

    if phase == "paused":
        text_row("PAUSED", 0.04, 0.46)
        text_row("SPACE to resume\nQ to quit", 0.56, 0.40)
        return
    if phase == "complete":
        text_row("WORKOUT\nCOMPLETE!", 0.04, 0.92)
        return

    exercise = workout.exercises[workout.index + (phase == "rest")]
    left = f"{len(workout.exercises) - workout.index} LEFT"

    def name_row(top, height):
        text_row(best_wrap(cr, exercise.name, full_w, h * height), top, height)

    if phase == "rest":
        text_row("NEXT", 0.03, 0.08)
        name_row(0.14, 0.19)
        draw_weights_row(cr, exercise.heavy, m, h * 0.37, full_w, h * 0.19)
        text_row("REST", 0.60, 0.20, width=w * 0.52)
        text_row(str(math.ceil(workout.rest_remaining)), 0.60, 0.20,
                 x=w * 0.60, width=w * 0.40 - m, size_as="00")
        draw_bar(cr, w, h, m, workout.rest_remaining / REST_SECONDS)
    elif phase == "ready":
        name_row(0.04, 0.26)
        draw_weights_row(cr, exercise.heavy, m, h * 0.34, full_w, h * 0.22)
        text_row("READY", 0.60, 0.20, width=w * 0.52)
        text_row(left, 0.62, 0.16, x=w * 0.60, width=w * 0.40 - m, size_as="10 LEFT")
        # The bar pulses during the intro
        draw_bar(cr, w, h, m, 1, filled=workout.elapsed % 1 < 0.5)
    else:
        name_row(0.04, 0.34)
        if phase == "stop":
            text_row("STOP", 0.42, 0.38, width=w * 0.66)
        else:
            text_row(str(math.ceil(workout.remaining)), 0.42, 0.38,
                     width=w * 0.66, size_as="00")
        text_row(left.replace(" ", "\n"), 0.42, 0.38, x=w * 0.70,
                 width=w * 0.30 - m, size_as="10\nLEFT")
        draw_bar(cr, w, h, m, workout.remaining / COUNTDOWN_SECONDS)


class App(Gtk.Application):
    def __init__(self, workout):
        super().__init__(application_id="local.gunslinger")
        self.workout = workout

    def do_activate(self):
        if self.get_active_window():
            self.get_active_window().present()
            return
        window = Gtk.ApplicationWindow(application=self, title="Gunslinger")
        window.set_default_size(1200, 750)
        self.area = Gtk.DrawingArea()
        self.area.set_draw_func(
            lambda _area, cr, w, h: draw_workout(cr, w, h, self.workout))
        window.set_child(self.area)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        window.add_controller(keys)
        window.set_cursor_from_name("none")
        window.fullscreen()
        window.present()
        # Stop the screen blanking mid-workout
        self.inhibit(window, Gtk.ApplicationInhibitFlags.IDLE, "Workout in progress")
        self.last = time.monotonic()
        GLib.timeout_add(50, self.on_tick)

    def on_key(self, _controller, keyval, _keycode, _state):
        if keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.quit()
        elif keyval == Gdk.KEY_space and not self.workout.complete:
            self.workout.paused = not self.workout.paused
            self.area.queue_draw()
        else:
            return False
        return True

    def on_tick(self):
        now = time.monotonic()
        self.workout.advance(now - self.last)
        self.last = now
        if self.workout.finished:
            self.quit()
            return GLib.SOURCE_REMOVE
        self.area.queue_draw()
        return GLib.SOURCE_CONTINUE


def main():
    exercises = random.sample(load_exercises(exercises_file(date.today())), NUM_EXERCISES)
    sounds = Sounds()
    return App(Workout(exercises, sounds.play)).run()


if __name__ == "__main__":
    sys.exit(main())
