# Head motion filming tests

The version 3 test script is standalone: it reads only the head calibration and PCA9685 address directly from robot.json. It does not import Market Bot configuration, ownership, or trajectory modules, so older or partially updated application installations are supported. Board drivers are imported only for a real hardware run; --list and --dry-run need only the Python standard library.

Run scripts/head_motion_test.py with the Market Bot service stopped. It uses one controller instance, enables only the configured head channel (normally channel 0), and keeps the arms off. There is no eye, microphone or speaker activity. Your configuration and calibration are unchanged.

Film the head against a stationary reference. Include the terminal, or say each trial ID aloud when its banner appears. TEST_START marks the trial; SETUP_ALIGNMENT, SETUP_HOLD and COUNTDOWN are preparation.

The quick suite has 15 trials:
- H90, H75, H105: eight-second static powered holds.
- P-direct, P-linear, P-cosine, P-minjerk: identical 75 to 105 to 75 degree paths with different profiles.
- D10, D90: 10-degree and 90-degree travel.
- S60, S150, S400: speed caps of 60, 150 and 400 deg/s, acceleration cap 20,000 deg/s squared.
- A600, A7500: acceleration caps of 600 and 7,500 deg/s squared, speed cap 150 deg/s.
- IDLE: production direct steps from 45 to 75 to 105 to 135 to 105 to 75 to 45, with fixed ten-second powered holds and no software speed/acceleration cap.

The full suite additionally tests holds at 45, 60, 120 and 135 degrees, distances 30 and 60 degrees, speed 90 deg/s, and acceleration caps 1,500 and 20,000 deg/s squared.

Movement trials hold each target for three seconds by default (the production IDLE case uses ten) and test both directions. All rates and distances are commanded values; there are no physical position or current sensors. Short moves may not attain the speed cap; planned peaks and duration are logged. Direct commands have no software speed or acceleration cap. Linear moves have unbounded acceleration at their corners. Cosine uses the application's TravelProfile. Minjerk uses a quintic position curve with zero endpoint velocity and acceleration.

Useful options:
- --pause-between: wait for Enter before each trial to record separate clips.
- --case P-cosine --case P-minjerk: select specific IDs.
- --hold 5 --cycles 2: longer powered holds and repeated out-and-back motion.
- --suite custom --start 75 --end 105 --profile minjerk --speed 150 --accel 600: one custom comparison.
- --suite full --list: review the full suite without hardware.
- --dry-run: exercise the logger instantly with simulated time and hardware.
- --include-release --case RELEASE: hold 90 degrees for eight seconds, then disable PWM for five seconds. Support the head if it can drift. This optional case runs last.

Calibrated angle limits always apply. Default cases outside them are skipped; an explicit invalid case is rejected. Experimental rates apply only to the trial and do not edit normal application rates. Initial positioning assumes neutral and can move quickly. Ctrl+C, SIGTERM or normal completion releases the output and closes logs.

The printed output directory is normally .cache/head-motion-tests/<timestamp>/. Send the video and these three files:
- manifest.json: trial settings, head calibration and simulation status.
- events.jsonl: case IDs, boundaries, elapsed seconds, holds, release events, planned peaks and duration.
- commands.csv: commanded angle, PCA count, pulse width, register-write flag and PWM-enabled status.

Holds are logged at 5 Hz without rewriting unchanged PWM. Motion commands run near 50 Hz without catch-up jumps after delayed frames. These logs do not measure actual shaft motion, voltage or current. Relative times use a monotonic clock even if the Pi's calendar clock is inaccurate. Never send dry-run logs as physical measurements.

After testing, restart the normal application with sudo systemctl start market-bot.

## Direct idle-step comparison

Replay the original selected direct-step comparison (five-second holds):

    .venv/bin/python scripts/head_motion_test.py --suite idle-compare --case IDLE-direct --hold 5 --cycles 2

It initially aligns to 75 degrees (15 degrees from the default 90-degree neutral), then commands 45, 75, 105, 135, 105, 75, repeating that closed path twice. Every test move is 30 degrees, and direction reverses only at 45 or 135. Each target is issued once and held with PWM enabled for five seconds, without interpolated ramp updates or an automatic return to neutral. The servo determines physical travel speed. The run takes about 67 seconds with default countdown and neutral settings.

For a matched comparison with the ramped version, use --suite idle-compare --hold 5 --cycles 2 --pause-between without selecting a case. Both cases use identical targets and holds. The quick/full suites retain their original trial numbers; their IDLE case now reproduces production direct steps with ten-second holds after halving idle movement frequency. Use --hold 10 with the comparison suite to match the updated production hold time. All other servo outputs remain off, and the normal application is not modified by running these tests.
