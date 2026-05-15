import curses
import random
import time
import os
import sys

COUNTDOWN_SECONDS = 60
WARNING_TIME = 15
NUM_EXERCISES = 10

def play_sound(freq=1000, duration=300):
    """
    Cross-platform simple sound.
    On Windows uses winsound.
    On Unix uses terminal bell.
    """
    try:
        if sys.platform.startswith("win"):
            import winsound
            winsound.Beep(freq, duration)
        else:
            # Terminal bell
            print("\a", end="", flush=True)
    except Exception:
        pass


def load_exercises(filename="exercises.txt"):
    with open(filename, "r") as f:
        exercises = [line.strip() for line in f if line.strip()]
    return exercises


def draw_thermometer(stdscr, y, x, width, seconds_left, total_seconds, color_pair, extra_attr=0):
    fill_width = int((seconds_left / total_seconds) * width)

    stdscr.addstr(y, x, "[")
    stdscr.addstr(y, x + width + 1, "]")

    bar = " " * fill_width
    stdscr.addstr(y, x + 1, bar, curses.color_pair(color_pair) | curses.A_REVERSE | extra_attr)

    empty = " " * (width - fill_width)
    stdscr.addstr(y, x + 1 + fill_width, empty)


def wait_with_pause(stdscr, duration):
    elapsed = 0.0
    while elapsed < duration:
        ch = stdscr.getch()
        if ch == ord(' '):
            while True:
                ch2 = stdscr.getch()
                if ch2 == ord(' '):
                    break
                time.sleep(0.05)
        else:
            time.sleep(0.05)
            elapsed += 0.05


def run_flash_intro(stdscr, exercise_name):
    height, width = stdscr.getmaxyx()
    bar_width = width - 10
    start_y = height // 2

    stdscr.nodelay(True)
    for _ in range(5):
        stdscr.clear()
        stdscr.addstr(start_y - 2, (width // 2) - len(exercise_name) // 2,
                      exercise_name, curses.A_BOLD)
        draw_thermometer(stdscr, start_y, 4, bar_width,
                         COUNTDOWN_SECONDS, COUNTDOWN_SECONDS, 3, curses.A_BOLD)
        stdscr.refresh()
        play_sound(1000, 200)
        wait_with_pause(stdscr, 0.5)

        stdscr.clear()
        stdscr.addstr(start_y - 2, (width // 2) - len(exercise_name) // 2,
                      exercise_name, curses.A_BOLD)
        draw_thermometer(stdscr, start_y, 4, bar_width,
                         COUNTDOWN_SECONDS, COUNTDOWN_SECONDS, 3)
        stdscr.refresh()
        wait_with_pause(stdscr, 0.5)


def run_timer(stdscr, exercise_name):
    height, width = stdscr.getmaxyx()
    bar_width = width - 10
    start_y = height // 2

    warned = False
    stdscr.nodelay(True)

    for remaining in range(COUNTDOWN_SECONDS, -1, -1):
        stdscr.clear()

        stdscr.addstr(start_y - 2, (width // 2) - len(exercise_name)//2,
                      exercise_name, curses.A_BOLD)

        stdscr.addstr(start_y - 1, (width // 2) - 5,
                      f"{remaining:2d} sec")

        if remaining <= WARNING_TIME:
            color = 2  # Green
            if not warned:
                play_sound(1200, 400)
                warned = True
        else:
            color = 1  # Blue

        draw_thermometer(
            stdscr,
            start_y,
            4,
            bar_width,
            remaining,
            COUNTDOWN_SECONDS,
            color
        )

        stdscr.refresh()
        wait_with_pause(stdscr, 1.0)

    play_sound(800, 600)
    wait_with_pause(stdscr, 1.0)


def main(stdscr):
    curses.curs_set(0)
    curses.start_color()
    curses.use_default_colors()

    curses.init_pair(1, curses.COLOR_BLUE, curses.COLOR_BLUE)
    curses.init_pair(2, curses.COLOR_GREEN, curses.COLOR_GREEN)
    curses.init_pair(3, curses.COLOR_YELLOW, curses.COLOR_YELLOW)

    exercises = load_exercises()

    if len(exercises) < NUM_EXERCISES:
        raise ValueError("Not enough exercises in exercises.txt")

    selected = random.sample(exercises, NUM_EXERCISES)

    for exercise in selected:
        run_flash_intro(stdscr, exercise)
        run_timer(stdscr, exercise)

    stdscr.clear()
    stdscr.addstr(0, 0, "Workout complete!", curses.A_BOLD)
    stdscr.refresh()
    time.sleep(3)


if __name__ == "__main__":
    curses.wrapper(main)
