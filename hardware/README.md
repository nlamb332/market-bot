# Mechanical model and printable parts

[Project](../README.md) | [Electronics and wiring](electronics/README.md) | [Firmware / Pi software](../firmware/README.md)

The CAD snapshot contains 434 files imported on December 3, 2026. Original names, folder structure, and file bytes are preserved under [`cad/`](cad/). The [manifest](cad-manifest.json) records every file's size, SHA-256, and Git blob hash.

## Start with these files

| Purpose | File or folder |
| --- | --- |
| Main robot assembly | [`Assem.SLDASM`](cad/Assem.SLDASM) |
| Electronics assembly | [`Talking_Robot_Electronics.SLDASM`](cad/Talking_Robot_Electronics.SLDASM) |
| Master reference parts | [`Market_Bot_Master.SLDPRT`](cad/Market_Bot_Master.SLDPRT), [`Talking_Robot_Electronics_Master.SLDPRT`](cad/Talking_Robot_Electronics_Master.SLDPRT) |
| STEP print exports | [`Print_Package/`](cad/Print_Package/) |
| Arm mesh and project | [`ARM.STL`](cad/ARM.STL), [`ARM.3mf`](cad/ARM.3mf) |
| Base with power openings | [`Base_W_Power.STEP`](cad/Base_W_Power.STEP), [`Base_W_Power.3mf`](cad/Base_W_Power.3mf) |
| Split electronics insert | [`electronics insert_left.STEP`](<cad/electronics insert_left.STEP>), [`electronics insert_Right.STEP`](<cad/electronics insert_Right.STEP>) |
| Raspberry Pi reference dependencies | [`Rpi components/`](<cad/Rpi components/>) |

## Open the native assembly

1. Clone or download the entire repository. Keep the complete `hardware/cad` tree together; downloading only the top-level assembly omits its referenced parts.
2. Open `hardware/cad/Assem.SLDASM` in a compatible SOLIDWORKS installation. The supplied ReSpeaker STEP header identifies SOLIDWORKS 2026; compatibility of every native file has not been established.
3. If SOLIDWORKS asks for missing references, search `hardware/cad` and its subdirectories. Imported native files can retain absolute paths to their original workspace.
4. Rebuild, inspect suppressed/missing components, and verify the intended configuration before editing or fabrication. This publication verifies transfer integrity; it does not establish a successful CAD rebuild or reference completeness.

## Printing and assembly

The print package includes STEP exports of the base, body, electronics insert, head/panel, eye mask/holder, motor adapters, and motor mount. The arm STL is in the CAD root. STEP exports are the portable geometry entry point for tools without native SOLIDWORKS support. A generic STEP in the root can be an electronics reference rather than a printable part.

`Print_Package/Arm_Body_Head.gcode.3mf` is a sliced printer project. The other 3MFs also contain slicer project data. Check printer, material, scale/units, orientation, supports, and machine instructions in your own slicer before printing. These files do not establish a universal printer setup, print quantity, or verified fit. Confirm part counts against the assembly.

Center the three servos using the [software commissioning instructions](../docs/operations.md#joint-limits-and-physical-validation) before installing horns. Check mechanical clearance throughout the calibrated joint range. Match component dimensions and connector openings to the installed electronics.

## Reference-model differences

The folder contains alternate vendor models, including both an Ole Wolff speaker STEP and a Same Sky speaker part, plus an Adafruit `815` driver model alongside a generic PCA9685 model. CAD reference geometry does not select the installed electrical part. Use the [BOM](../docs/BOM.md) and [electronics guide](electronics/README.md) for the electrical build.

The tiny root `ReSpeaker 2-Mics Pi HAT.STEP` contains product metadata without a geometric representation; use the supplied native/STL reference instead. The root `Talking_Robot_Electronics.step` is retained as supplied and is not claimed to be a complete neutral export of the full robot.

SOLIDWORKS lock files (`~$...`), macOS metadata (`._...`), and the five original vendor ZIP downloads were excluded. Expanded reference directories are retained, including the Pi's component library. Vendor-model attribution and license terms remain with their original owners; no additional license is asserted by this import.
