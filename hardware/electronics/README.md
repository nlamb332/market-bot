# Electronics

[Project](../../README.md) | [Mechanical model](../README.md) | [Firmware / Pi software](../../firmware/README.md)

Start with the [bill of materials](../../docs/BOM.md), then use the [wiring diagram and connection tables](wiring.md). The editable [SVG wiring drawing](wiring.svg) can be viewed or downloaded separately.

| Subsystem | Build reference | Interface |
| --- | --- | --- |
| Computer | Raspberry Pi 3 Model B, 1 GB | Raspberry Pi OS; regulated 5 V through micro-USB |
| Audio | ReSpeaker 2-Mics Pi HAT V2.0; 8 ohm, 1 W speaker | 40-pin header; I2S audio and I2C codec control; differential speaker pair |
| Eyes | Two SSD1306 OLEDs, 128 x 32 | Shared 3.3 V I2C; 0x3C mirrored or 0x3C/0x3D |
| Motion | PCA9685 plus three positional SG90 servos | 0x40 on I2C; 50 Hz PWM on channels 0, 1, 2 |
| Power | Two 5 V regulators | Separate Pi/HAT and servo positive rails; shared ground |
| Input selection | 12 V wall source or six-AA battery source | Source selector and input protection; actual contact arrangement must be verified |

## Build status and revisions

The wiring document is a connection-level reference reconstructed from the repository configuration, BOM/build-guide summary, and manufacturer pin information. It has not been checked by tracing the physical robot. CAD files describe component geometry and do not contain a verified circuit schematic.

The BOM records historical and revised parts separately. In particular, the current application expects 128 x 32 eyes, positional SG90 servos, and the V2.0 ReSpeaker codec. A vendor model bearing a similar name does not establish electrical compatibility. Verify regulator model, pinout, capacitors, and source-selection contacts on the installed assembly.

## Bring-up

1. With electronics disconnected, verify selector isolation, polarity, and both regulator outputs. Confirm the regulators' permitted input range with the actual wall/battery source.
2. Connect the Pi/HAT and I2C peripherals. Check the [pin table](wiring.md#signal-connections) before connecting the separate servo rail.
3. Run `.venv/bin/python -m market_bot --doctor` after [Pi setup](../../docs/operations.md#install-on-the-pi). An address marked `UU` can already be owned by the kernel driver.
4. Stop the service before testing one servo at a time; calibrate neutral, direction, pulse range, and mechanical limits before full animation.

The speaker connects across the HAT's two speaker outputs. Both are active outputs; neither speaker lead is circuit ground.
