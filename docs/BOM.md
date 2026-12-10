# Market Bot bill of materials

[Project](../README.md) | [Mechanical model](../hardware/README.md) | [Electronics and wiring](../hardware/electronics/README.md) | [Firmware / Pi software](../firmware/README.md) | [Operations guide](operations.md)

Hardware for the offline Raspberry Pi study robot, with microphone input, synthesized speech, two animated eye displays, a moving head, and two moving arms.

This reference combines my original shopping list (November 14, 2026), a revised electronics build plan (November 18, 2026), and the hardware configuration documented in this repository. The original shopping list and the final build use different display, servo, driver, and regulator parts; those revisions are noted in the table below. Prices are historical quotes, not current offers or an as-built cost.

## Actual build cost

The actual materials cost for this build was approximately **$75–100 USD, excluding 3D-printing filament**, compared with the earlier **$300+ projected cost**. The original shopping quote below is retained as a historical reference and does not represent the actual build cost.

## Current build reference

| Quantity | Component / specification | Usage | Revision / sourcing note |
| --- | --- | --- | --- |
| 1 | Raspberry Pi 3 Model B, 1 GB | Runs Vosk recognition, the Python response matcher, cached Piper speech, and animation | Original DigiKey reference: `2648-SC0022-ND` |
| 1 | Seeed ReSpeaker 2-Mics Pi HAT V2.0 | Microphone input and amplified speaker output | Original DigiKey reference: `1597-1513-ND`; use the V2.0 codec/driver |
| 1 | 8 ohm, 1 W speaker | Plays the spoken answers | Original specified part: Ole Wolff `OWS-131845W50A-8`, DigiKey `3949-OWS-131845W50A-8-ND` |
| 1 | Two-wire JST-PH speaker pigtail | Connects speaker pads to the HAT speaker jack | Original Adafruit 261, DigiKey `1528-261-ND` |
| 1 | microSD card | Stores OS, code, recognition/voice models, and speech cache | Original shopping list: SanDisk Ultra 64 GB, Amazon `B0B7NXBM6P` |
| 2 | SSD1306 I2C OLED, 128 x 32 | One animated eye display per side | Current repository uses two displays; the original list used one Adafruit 4440 for both eyes |
| As needed | Matching OLED / Grove I2C cables or insulated GPIO leads | Connects 3.3 V, ground, SDA, and SCL | Match the installed connector; the original Adafruit display used a JST-SH cable |
| 1 | 40-pin GPIO stacking header / breakout | Provides HAT clearance and signal access | Original Adafruit 2223, DigiKey `1528-1385-ND` |
| 3 | SG90 positional micro servos | Head, left arm, and right arm | Revised build uses SG90; original list specified TowerPro SG92R |
| 1 | PCA9685 16-channel I2C servo driver | Generates 50 Hz servo PWM | Revised build plan specifies HiLetgo; original list specified Adafruit 815 |
| 3 sets | Servo horns and mounting screws | Connects each joint to its servo | Normally supplied with the servos |
| 2 | Traco TSR 3-2450N, 5 V / 3 A regulator modules | Separate 5 V rails for Pi/HAT and servo power | Revised build-plan parts; original list used Pololu S13V30F5 |
| 1 | 12 V DC center-positive wall adapter | Wall-power input | Original list: Mean Well GST36U12-P1J, 3 A; revised build plan: 2.5 A adapter |
| 1 | Panel-mount 5.5 x 2.1 mm DC jack | Enclosure power input | Original Tensility 54-00063, DigiKey `839-54-00063-ND` |
| 1 | DPDT ON-OFF-ON selector switch | Selects wall power, off, or the battery pack | Original E-Switch reference: `EG2413-ND`; revised build plan also documents manually swapping input plugs |
| 1 | Six-AA series battery holder | Portable nominal 9 V input | Original MPD BH26AAW, DigiKey `BH26AAW-ND` |
| 6 | Matched 1.5 V alkaline AA cells | Supplies the battery pack | Battery runtime depends on load and cell condition |
| 1 | Inline ATO/ATC fuse holder | Holds input protection fuse | Original MPD BF353, DigiKey `BF353-ND` |
| 1 | 3 A ATO blade fuse | Input overcurrent protection | Original Littelfuse reference: `F11061-ND` |
| 1 | 10 microfarad output capacitor | Pi regulator output decoupling | Added in the revised build plan |
| 1 | Servo-rail bulk capacitor | Buffers servo load transients across V+ and ground | Original list and revised build plan specify 470 microfarads, 10 V; check what is already fitted on the driver |
| 1 | USB-A to micro-USB-B cable / power pigtail | Feeds regulated 5 V to the Pi micro-USB input | Original StarTech reference: `5214-UUSBHAUB1-ND` |
| As needed | Red and black 22 AWG stranded wire | DC supply and return wiring | Original references: `1568-08023-ND`, `1568-08867-ND` |
| As needed | Perfboard, insulated splices, heat shrink, strain relief | Mounts regulators and secures/insulates wiring | Perfboard is included in the revised build plan |
| 1 set | M2.5 hardware / standoffs | Supports the Pi and HAT | Original Adafruit nylon kit, DigiKey `1528-2339-ND` |
| 1 set | 3D-printed enclosure, eye/speaker mounts, servo mounts, and joint parts | Supports and encloses the complete robot | See [CAD and print exports](../hardware/README.md) |
| Optional | USB microSD reader | Flashes the OS if the computer lacks a reader | Original Olimex `1188-USB-CARD-READER-ND` |

## Original shopping quote

These are the original November 14 line totals in USD, retained for traceability. They describe the earlier shopping configuration, including **one OLED, SG92R servos, an Adafruit driver, and Pololu regulators**. The current-build substitutions above were not priced in that quote.

| Quantity | Original item | Order reference | Quoted line total (USD) |
| --- | --- | --- | ---: |
| 1 | Raspberry Pi 3 Model B | `2648-SC0022-ND` | 35.00 |
| 1 | ReSpeaker 2-Mics Pi HAT V2.0 | `1597-1513-ND` | 12.90 |
| 1 | Ole Wolff 8 ohm / 1 W speaker | `3949-OWS-131845W50A-8-ND` | 1.75 |
| 1 | Adafruit 261 JST-PH pigtail | `1528-261-ND` | 0.75 |
| 1 | Adafruit 4440 OLED | `1528-4440-ND` | 12.50 |
| 1 | Adafruit 4209 JST-SH cable | `1528-4209-ND` | 0.95 |
| 1 | Adafruit 2223 stacking header | `1528-1385-ND` | 2.95 |
| 3 | TowerPro SG92R servos | `1528-1076-ND` | 20.88 |
| 1 | Adafruit 815 PCA9685 driver | `1528-815-ND` | 14.95 |
| 1 | Panasonic 470 microfarad / 10 V capacitor | `P124219-ND` | 0.71 |
| 1 | Mean Well GST36U12-P1J adapter | `1866-2135-ND` | 15.20 |
| 1 | Tensility 54-00063 panel jack | `839-54-00063-ND` | 2.46 |
| 1 | E-Switch DPDT ON-OFF-ON switch | `EG2413-ND` | 5.16 |
| 1 | MPD BH26AAW battery holder | `BH26AAW-ND` | 2.91 |
| 2 | Pololu S13V30F5 regulators | `2183-4082-ND` | 35.90 |
| 1 | MPD BF353 fuse holder | `BF353-ND` | 4.14 |
| 1 | Littelfuse 3 A ATO fuse | `F11061-ND` | 0.50 |
| 1 | StarTech micro-USB cable | `5214-UUSBHAUB1-ND` | 9.76 |
| 1 | Red 22 AWG stranded wire | `1568-08023-ND` | 5.59 |
| 1 | Black 22 AWG stranded wire | `1568-08867-ND` | 5.59 |
| 1 | Heat-shrink assortment | `1528-1649AD-ND` | 4.95 |
| 1 | M2.5 nylon mounting kit | `1528-2339-ND` | 16.95 |
| | **Original DigiKey subtotal** | | **212.45** |
| 1 | SanDisk Ultra 64 GB microSD | Amazon `B0B7NXBM6P` | 23.95 |
| | **Original combined estimate** | | **236.40** |

AA cells, printed parts, optional card reader, shipping, tariffs, and tax were not included. Servo horns/screws were listed as included with the servos. The original quote marked the two regulator modules as Marketplace items that could ship separately.

## Wiring summary

- Pi/HAT and servo power use separate regulated 5 V positive rails with a common ground. Power the Pi through its micro-USB input.
- OLED VCC and PCA9685 logic VCC use the Pi's 3.3 V rail. The driver servo terminal V+ uses the dedicated servo 5 V rail.
- SDA and SCL are shared. The PCA9685 normally appears at `0x40`; the eyes use `0x3C` and optionally `0x3D`. Two displays at `0x3C` mirror each other.
- PCA9685 channel 0 is the head, channel 1 is the left arm, and channel 2 is the right arm.
- Connect the speaker across HAT J2 SPK+ and SPK-. Neither speaker lead connects to circuit ground.
- Meter the actual jack and selector contacts before wiring; verify both regulator outputs and polarity before connecting electronics. Shut down the Pi before changing sources.

See the [wiring diagram and pin tables](../hardware/electronics/wiring.md) for connections, and the [operations guide](operations.md#joint-limits-and-physical-validation) for calibration and commissioning. The original shopping list and the revised build plan used different power-selection layouts; follow the wiring diagram, which matches the finished robot.

