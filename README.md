# Market Bot

Market Bot is a small talking, dancing robot that teaches marketing. Say its wake phrase and a marketing topic, such as positioning, pricing or advertising, and it answers with a short lesson from my first-quarter marketing class at Kellogg, gesturing with its arms and head while it talks.

I built it as a fun way to share lessons learned at the end of the quarter, using a Raspberry Pi, a few inexpensive servos and a lot of 3D printing. It isn't meant to be a polished or especially robust robot, but if you're looking to build something similar, the code, CAD files and bill of materials are all here.

<a href="docs/media/market-bot-demo.mp4"><img src="docs/media/market-bot-preview.gif" alt="Market Bot moving its arms and head" width="300"></a>

[Watch the full demo video (MP4, 47 seconds)](docs/media/market-bot-demo.mp4)

## How it works

1. **Listen.** The ReSpeaker microphones feed [Vosk](https://alphacephei.com/vosk/), which recognizes speech offline on the Pi.
2. **Match.** Python listens for "Hello Market Bot" plus a topic and picks a lesson from that topic's bucket, favoring lessons it hasn't said recently.
3. **Speak.** [Piper](https://github.com/OHF-Voice/piper1-gpl) reads the lesson aloud with a neural voice. Answers are pre-generated and cached, so the robot runs without Wi-Fi.
4. **Move.** Three servos drive the head and arms, and two small OLED displays animate the eyes in time with the speech.

The robot knows 54 lessons across 15 topics: marketing fundamentals, strategy, goals, growth, customer value, segmentation, targeting, positioning, research, marketing math, pricing, branding, advertising, customer experience and customer lifetime value. Ask "Hello Market Bot, who are you?" to hear the full list.

Try saying:

- "Hello Market Bot, tell me about positioning."
- "Hello Market Bot, tell me about pricing."
- "Hello Market Bot, who are you?"

## Hardware

| Part | Role |
| --- | --- |
| Raspberry Pi 3 Model B | Runs speech recognition, lesson matching, speech and animation |
| Seeed ReSpeaker 2-Mics Pi HAT V2.0 and an 8 ohm speaker | Microphones and audio output |
| PCA9685 servo driver and three SG90 micro servos | Head and arm movement |
| Two SSD1306 128 x 32 OLED displays | Animated eyes |
| 5 V regulators and a 12 V wall adapter | Power for the Pi and servos |
| 3D-printed body, head, arms and base | Enclosure and moving parts |

Materials came to roughly $75–100, not counting 3D-printing filament. See the full [bill of materials](docs/BOM.md) for part numbers.

## Repository guide

| Area | Start here | Contents |
| --- | --- | --- |
| Mechanical | [CAD and printing guide](hardware/README.md) | SOLIDWORKS assembly, STEP/STL exports and 3MF print projects |
| Electronics | [Electronics guide](hardware/electronics/README.md) | Components, [wiring diagram](hardware/electronics/wiring.md), pin tables and power |
| Software | [Software guide](firmware/README.md) | Python application, configuration, setup scripts and boot service |
| Operations | [Operations guide](docs/operations.md) | Installation, servo calibration, voice and recognition tuning, editing lessons and development |
| Lessons | [Lessons workbook](docs/Market_Bot_Lessons_and_Buckets.xlsx) | The 54 lessons and the topics each one belongs to |

**Heads-up on size:** the full repository is about 600 MB because it includes the native CAD files. If you only want the software, use a shallow clone:

```bash
git clone --depth 1 https://github.com/nlamb332/market-bot.git
```

## Quick start

On a Raspberry Pi with the ReSpeaker V2.0 driver installed and I2C enabled:

```bash
git clone https://github.com/nlamb332/market-bot.git ~/market-bot
cd ~/market-bot
bash scripts/setup_pi.sh
.venv/bin/python -m market_bot --doctor
```

Calibrate the servos before running the full app; see [joint limits and physical validation](docs/operations.md#joint-limits-and-physical-validation). Then run one wake-and-answer cycle:

```bash
.venv/bin/python -m market_bot --once
```

To try it on a laptop without any hardware:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/market-bot --simulate --skip-startup --text "Hello Market Bot, tell me about positioning"
```

## Acknowledgments

Thanks to the Kellogg MMM program for making the engineering department's tools available for this build, and to my marketing professor for encouraging us to have fun with what we learned.

## License

- Software (everything outside `hardware/`) is released under the [MIT License](LICENSE).
- Hardware design files in `hardware/` are released under [Creative Commons Attribution 4.0](hardware/LICENSE).
- Third-party reference models in `hardware/cad`, such as the Raspberry Pi, ReSpeaker HAT, servo and connector models, remain the property of their original publishers and are included only for fit reference.
