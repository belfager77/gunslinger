import curses
import random
import time
import os
import sys

COUNTDOWN_SECONDS = 60
WARNING_TIME = 15
NUM_EXERCISES = 10

BIG_DIGITS = {
    '0': [
        " ███ ",
        "█   █",
        "█   █",
        "█   █",
        " ███ ",
    ],
    '1': [
        "  █  ",
        " ██  ",
        "  █  ",
        "  █  ",
        " ███ ",
    ],
    '2': [
        " ███ ",
        "    █",
        " ███ ",
        "█    ",
        "█████",
    ],
    '3': [
        "████ ",
        "    █",
        " ███ ",
        "    █",
        "████ ",
    ],
    '4': [
        "█   █",
        "█   █",
        "█████",
        "    █",
        "    █",
    ],
    '5': [
        "█████",
        "█    ",
        "████ ",
        "    █",
        "████ ",
    ],
    '6': [
        " ███ ",
        "█    ",
        "████ ",
        "█   █",
        " ███ ",
    ],
    '7': [
        "█████",
        "    █",
        "   █ ",
        "  █  ",
        "  █  ",
    ],
    '8': [
        " ███ ",
        "█   █",
        " ███ ",
        "█   █",
        " ███ ",
    ],
    '9': [
        " ███ ",
        "█   █",
        " ████",
        "    █",
        " ███ ",
    ],
}

DIGIT_HEIGHT = 5
DIGIT_WIDTH = 5
DIGIT_GAP = 2


def draw_big_number(stdscr, number, region_height, screen_width):
    digits = str(number)
    total_width = len(digits) * DIGIT_WIDTH + (len(digits) - 1) * DIGIT_GAP
    start_x = max(0, (screen_width - total_width) // 2)
    start_y = max(0, (region_height - DIGIT_HEIGHT) // 2)

    for row in range(DIGIT_HEIGHT):
        x = start_x
        for d in digits:
            try:
                stdscr.addstr(start_y + row, x, BIG_DIGITS[d][row], curses.color_pair(4) | curses.A_BOLD)
            except curses.error:
                pass
            x += DIGIT_WIDTH + DIGIT_GAP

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


QUIT_KEYS = (ord('q'), ord('Q'))


def show_paused_banner(stdscr):
    height, width = stdscr.getmaxyx()
    lines = ["PAUSED", "", "SPACE to resume   Q to quit"]
    box_width = min(width, max(len(l) for l in lines) + 8)
    box_height = min(height, len(lines) + 2)
    banner = curses.newwin(box_height, box_width,
                           max(0, (height - box_height) // 2),
                           max(0, (width - box_width) // 2))
    banner.bkgd(' ', curses.color_pair(5) | curses.A_BOLD)
    for i, line in enumerate(lines):
        try:
            banner.addstr(1 + i, max(0, (box_width - len(line)) // 2), line)
        except curses.error:
            pass
    banner.refresh()
    return banner


def wait_with_pause(stdscr, duration):
    elapsed = 0.0
    while elapsed < duration:
        ch = stdscr.getch()
        if ch in QUIT_KEYS:
            sys.exit(0)
        if ch == ord(' '):
            banner = show_paused_banner(stdscr)
            while True:
                ch2 = stdscr.getch()
                if ch2 in QUIT_KEYS:
                    sys.exit(0)
                if ch2 == ord(' '):
                    break
                time.sleep(0.05)
            # Remove the banner and restore the screen underneath it
            del banner
            stdscr.touchwin()
            stdscr.refresh()
        else:
            time.sleep(0.05)
            elapsed += 0.05


def run_flash_intro(stdscr, exercise_name, exercise_num):
    height, width = stdscr.getmaxyx()
    bar_width = width - 10
    top_region = height // 3
    lower_mid = top_region + (height - top_region) // 2

    stdscr.nodelay(True)
    for _ in range(5):
        stdscr.clear()
        draw_big_number(stdscr, exercise_num, top_region, width)
        stdscr.addstr(lower_mid - 1, (width // 2) - len(exercise_name) // 2,
                      exercise_name, curses.A_BOLD)
        draw_thermometer(stdscr, lower_mid, 4, bar_width,
                         COUNTDOWN_SECONDS, COUNTDOWN_SECONDS, 3, curses.A_BOLD)
        stdscr.refresh()
        play_sound(1000, 200)
        wait_with_pause(stdscr, 0.5)

        stdscr.clear()
        draw_big_number(stdscr, exercise_num, top_region, width)
        stdscr.addstr(lower_mid - 1, (width // 2) - len(exercise_name) // 2,
                      exercise_name, curses.A_BOLD)
        draw_thermometer(stdscr, lower_mid, 4, bar_width,
                         COUNTDOWN_SECONDS, COUNTDOWN_SECONDS, 3)
        stdscr.refresh()
        wait_with_pause(stdscr, 0.5)


def run_timer(stdscr, exercise_name, exercise_num):
    height, width = stdscr.getmaxyx()
    bar_width = width - 10
    top_region = height // 3
    lower_mid = top_region + (height - top_region) // 2

    warned = False
    stdscr.nodelay(True)

    for remaining in range(COUNTDOWN_SECONDS, -1, -1):
        stdscr.clear()

        draw_big_number(stdscr, exercise_num, top_region, width)

        stdscr.addstr(lower_mid - 2, (width // 2) - len(exercise_name) // 2,
                      exercise_name, curses.A_BOLD)

        stdscr.addstr(lower_mid - 1, (width // 2) - 5,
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
            lower_mid,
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
    sky_blue = 117 if curses.COLORS >= 256 else curses.COLOR_CYAN
    curses.init_pair(4, sky_blue, -1)
    curses.init_pair(5, curses.COLOR_BLACK, curses.COLOR_YELLOW)

    exercises = load_exercises()

    if len(exercises) < NUM_EXERCISES:
        raise ValueError("Not enough exercises in exercises.txt")

    selected = random.sample(exercises, NUM_EXERCISES)

    for i, exercise in enumerate(selected):
        exercise_num = NUM_EXERCISES - i
        run_flash_intro(stdscr, exercise, exercise_num)
        run_timer(stdscr, exercise, exercise_num)

    stdscr.clear()
    stdscr.addstr(0, 0, "Workout complete!", curses.A_BOLD)
    stdscr.refresh()
    time.sleep(3)


if __name__ == "__main__":
    curses.wrapper(main)
