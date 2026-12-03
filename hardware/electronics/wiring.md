# Market Bot wiring

[Electronics](README.md) | [BOM](../../docs/BOM.md) | [Software configuration](../../config/robot.example.json)

![Market Bot power, I2C, audio, and servo wiring](wiring.svg)

This is a connection-level build reference, not a verified as-built schematic. Component mappings follow the current repository configuration. Power selection follows the dual-regulator arrangement in the BOM; actual jack terminals, selector contacts, regulator pins, and capacitor requirements must be checked on the fitted parts.

## Power connections

| Net | Connect |
| --- | --- |
| Wall input | Center-positive 12 V adapter to the panel jack; jack positive through the documented inline fuse to the wall selector input |
| Battery input | Six-AA holder positive to the battery selector input; nominal 9 V with 1.5 V cells |
| Selected input | Selector common positive to VIN of both regulators; center position disconnects positive power |
| Returns | Wall/battery returns, both regulator grounds, Pi/HAT ground, PCA9685 ground, OLED grounds, and servo grounds form one common ground |
| PI_5V | Pi regulator output to Pi micro-USB 5 V input; HAT receives header power |
| SERVO_5V | Servo regulator output to PCA9685 V+; channel positive pins feed the three servos |
| LOGIC_3V3 | Pi header pin 1 or 17 to PCA9685 VCC and both OLED VCC pins |
| Decoupling | Pi-regulator output capacitor per regulator specification; servo bulk capacitor across V+ and GND near the driver, positive to V+ |

Keep the two regulated 5 V positive outputs separate. PCA9685 **VCC is logic power; V+ is servo power**. Neither 12 V nor battery voltage connects directly to the Pi, OLEDs, PCA9685 VCC, or servos. Check any VCC/V+ jumper before powering. Do not join an external PC/USB 5 V supply to a powered Pi rail.

The source selector is drawn by function rather than by numbered lugs. A six-terminal DPDT switch has two independent contact sets; its physical arrangement and actuator direction must be established by continuity testing. The drawing shows common source returns and switched positive input. If the fitted build also switches returns, route that pole consistently and preserve downstream common ground. The CAD `100SP1T1B1M1QEH` reference and the BOM switch reference have not been reconciled; do not infer contacts from either filename. The installed fuse protects the wall branch described by the BOM; it does not imply protection of a separate battery branch. Shut down the Pi before selecting OFF or changing sources.

The BOM's 10 microfarad Pi output capacitor and 470 microfarad servo bulk capacitor describe guide revisions, not a measurement of the installed board. The driver may already have bulk capacitance. Use the fitted regulator's required input/output capacitance, suitable voltage ratings, and correct electrolytic polarity.

## Signal connections

Pi pin numbers below are **physical 40-pin header positions**; GPIO numbers use BCM numbering. The stacked HAT carries the shared bus. A breakout or correctly mapped cable may expose the same signals.

| From | To | Function |
| --- | --- | --- |
| Pi pin 1 (3.3 V), or pin 17 | PCA9685 VCC and both OLED VCC | Logic supply |
| Pi pin 6 (GND), or another ground pin | PCA9685 GND and OLED GND | Common reference |
| Pi pin 3 (GPIO2/SDA1) | PCA9685 SDA and both OLED SDA | Shared I2C data |
| Pi pin 5 (GPIO3/SCL1) | PCA9685 SCL and both OLED SCL | Shared I2C clock |
| PCA9685 channel 0 signal / V+ / GND | Head servo signal / positive / ground | Head PWM and power |
| PCA9685 channel 1 signal / V+ / GND | Left-arm servo signal / positive / ground | Left-arm PWM and power |
| PCA9685 channel 2 signal / V+ / GND | Right-arm servo signal / positive / ground | Right-arm PWM and power |
| ReSpeaker 40-pin connector | Pi 40-pin connector | HAT power, I2C codec control, I2S audio, and other HAT functions |
| ReSpeaker J2 SPK+ and SPK- | Two terminals of the 8 ohm speaker | Differential amplified audio; no ground connection |

Use terminal labels rather than wire colors or assumed connector orientation. Grove-style connector power is not automatically 3.3 V: confirm the HAT connector rail, and take logic power from the Pi 3.3 V rail if needed. All I2C pull-ups on this bus must reference 3.3 V. No servo signal connects directly to GPIO12.

## Device addresses and software mapping

| Device | Address / channel | Configuration |
| --- | --- | --- |
| ReSpeaker V2.0 codec | I2C 0x18; may show `UU` | Managed by installed HAT driver |
| PCA9685 | I2C 0x40 | `pca_address: 64` |
| Eye displays | 0x3C and optionally 0x3D | `oled_addresses: [60, 61]`, `oled_height: 32` |
| Head | PWM channel 0 | `servos.head.channel` |
| Left arm | PWM channel 1 | `servos.left_arm.channel` |
| Right arm | PWM channel 2 | `servos.right_arm.channel` |

Two displays hardwired to 0x3C mirror the same eye image; the application also supports a display addressed at 0x3D. The PCA9685 can additionally acknowledge its all-call address (commonly 0x70); it is not another wired board. Default output frequency is 50 Hz. Confirm actual servo connector order and joint assignment before enabling animation.

## References and verification

- [Seeed ReSpeaker V2.0 schematic](https://files.seeedstudio.com/wiki/ReSpeaker_2_Mics_Pi_HAT/202004059_ReSpeaker-2-Mics-Pi-HAT-V2.0_SCH_PDF_241121.pdf), especially the header and audio sheets.
- [Seeed ReSpeaker V2.0 Raspberry Pi guide](https://wiki.seeedstudio.com/respeaker_2_mics_pi_hat_raspberry_v2/).
- [Raspberry Pi GPIO documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#gpio).
- [Adafruit PCA9685 power and wiring reference](https://learn.adafruit.com/16-channel-pwm-servo-driver/hooking-it-up), for VCC/V+ separation; check the actual clone board's labels and jumpers.
- [Project BOM and revision history](../../docs/BOM.md).

Transfer validation covers CAD byte integrity and documentation links. It does not verify physical wiring, regulator output voltage, source isolation, servo travel, or speaker operation.
