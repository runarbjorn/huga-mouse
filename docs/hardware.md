# Hardware and implementation notes

## Direct USB

The user-space SmartNav 4 driver runs on Windows and Linux. [Device selection](../devices.py) separates the camera transport from desktop pointer output. The driver uses PyUSB and libusb. The desktop uses Windows input APIs or XTest on Xorg.

The driver checks USB ID `131d:0106`, configuration 1, interface 0 and the three bulk endpoints it uses before sending initialization commands. The expected endpoints are 0x02 for commands, 0x84 for replies and 0x86 for video. No device is selected if more than one SmartNav 4 is detected. Other cameras need their own transport implementation.

### Camera firmware

A SmartNav 4 coming up from a cold start needs a configuration image. Supply your own `sn4.fw` or a matching camera library file. The application reads the file as data and checks the firmware digest before accessing the camera. It can load the image into volatile camera memory. It does not flash the camera's EEPROM. The following SHA-256 digest identifies the supported firmware.

```text
8add157e4080541586ed7099da23cbcf53ab0946ed323693514bf5a9ef750439
```

The firmware import command is `python smartnav_usb.py /path/to/sn4.fw`. It accepts the supported 3.3.0039.0 camera DLL as an alternative input. No Windows installation is needed to import the data on Linux. Keep the firmware private.

### Windows USB binding

Use a separate test machine or a spare device with independent backup input. In Device Manager, confirm the device hardware ID is `USB\VID_131D&PID_0106`. Check which driver is bound and make sure you have the original driver available before changing anything. Never replace a generic HID mouse, a hub or another device's driver.

The [libusb Windows guide](https://github.com/libusb/libusb/wiki/Windows#driver-installation) describes binding WinUSB using [Zadig](https://zadig.akeo.ie/). A device using the NaturalPoint driver may still be visible to libusb for descriptor inspection. Only proceed to streaming tests on Windows when the intended SmartNav 4 is bound to WinUSB. If you need to return to SmartNAV, restore the original driver for that same device and verify it with the original application. A driver change can interrupt pointer access. The Huga Mouse installer and diagnostics do not perform this change.

### Diagnostics

- `python smartnav_usb.py --check` reads descriptors and verifies the local firmware. It does not claim the interface or prove streaming capability.
- `python smartnav_usb.py --sample` opens the camera, initializes it and counts valid frames, dots and button state changes. The five-second capture starts after initialization. No pointer or click commands are issued.
- A simulated camera covers cold and warm startup, transfer boundaries, marker parsing and resource cleanup. Startup from an unpowered camera and physical Linux USB streaming still need verification.

### Windows tracking and click test

On 12 December 2026, a physical SmartNav 4 ran for 25 seconds through WinUSB using the Direct USB code at `9b0ab03`. The camera was already powered. Before switching drivers the compatibility panel showed one marker at 100 frames/s. SmartNAV and the compatibility bridge were closed during the test. Dwell clicks were off.

| Measurement | Result |
| --- | --- |
| Valid frames | 2,502 (about 100 frames/s) |
| Frames with a tracked marker | 2,500 (99.92%) |
| Pointer moves confirmed by reading the Windows cursor position | 1,488 |
| Switch 1 | 6 presses, 6 completed right clicks |
| Switch 2 | 6 presses, 6 completed left clicks |

The test window counted button presses and releases separately from the switch states in the USB stream. Both switches finished released. After restoring the original driver, the compatibility panel again showed one tracked marker.

The operator reported that the two physical controls were reversed in that run. Equal totals for each button could not reveal the reversal. Direct USB now maps active-low bit 0 to switch 2 and bit 1 to switch 1 before applying the profile. The Windows compatibility bridge and saved switch assignments are unchanged. When testing, press the physical left control first and check that the **Left** counter increases before trying the right control.

Two earlier runs recorded 88 of 1,299 frames with a dot and zero of 2,503 respectively. Neither recorded switch changes. Confirm that the marker is visible and the operator is ready before starting a timed test. This short run did not test sustained use or startup after a power cycle.

### Follow-up after correcting switch order

The guided test requested the left control first, then the right. The target recorded a left press and release at 3.03–3.09 seconds, then a right press and release at 4.05 seconds. Switch 2 and switch 1 each registered once. A separate three-minute desktop trial then received 18,011 frames and confirmed 7,775 cursor moves. The controller tracked a marker in 10,821 frames (60.08%). Tracking dropped out, resumed, then dropped out again while frames continued to arrive. The compatibility panel also showed zero markers just after the original driver was restored. The test did not establish why tracking stopped or whether the marker remained in view.

## Optional Windows camera bridge

The supported device is a NaturalPoint SmartNav 4 with USB ID `131d:0106`. The Windows bridge in [Camera.cs](../Camera.cs) runs as a separate x86 process using the installed NaturalPoint driver and camera library. The graphical application processes marker coordinates and switch states.

The bridge was developed against SmartNAV **3.3.0039.0** and verifies the following SHA-256 digest of the installed `cameradll.dll` before loading it.

```text
DEA6430364543B38383AD92D6F7E3C3A76AB84378F65C40BFAFD7F47EA803989
```

This is a version-specific native interface. Other library builds can have different function signatures, object sizes and frame layouts. Supporting a new build requires checking all three and testing it on hardware. The application does not install a replacement Windows driver or change system mouse settings.

## Movement

System pointer mode optionally scales desktop movement. The speed curve interpolates between fine and travel gains, retaining fractional pixels across small steps. Precision mode uses only the fine gain. The first sample, long delays and large cursor jumps establish a new reference. Pause disables corrections and dwell clicks. As this operates on the desktop cursor, it can affect any mouse and some applications may reposition the cursor independently. This feature cannot alter a sensor's resolution.

For camera inputs, the SmartNAV-style profile implements independent adaptive filters for the two axes. The input is the change in marker position measured in a 640 × 480 coordinate system. The controller converts this to logical display units, applies the selected speed and filters each axis separately.

[SmartAxis and SmartMotion](../motion.py) implement the position estimate. For smoothing values from 10 to 120, the filter divides the absolute position error by the selected smoothing value minus nine and caps the result at one. The regularized incomplete beta function with parameters 3 and 0.5 sets the process variance for the next prediction. Relative mode sends whole-unit differences to the operating system. Windows pointer speed and acceleration still apply.

The alternative movement mode uses a different scale and a jitter filter. Speed values are not interchangeable between the two modes. Exact frame-by-frame equivalence with the manufacturer's software has not been established.

## Switches and background operation

A dedicated input thread handles movement and switch releases independently of Tk. This lets a release reach Windows even while the title bar is waiting for the button to come up. When frames stop arriving, the controller releases held buttons after a short timeout.

The click test counts physical switch presses separately from completed clicks received by the test window. A successful movement test does not verify clicks. Keep a backup input device available when testing changes to this code.

## Linux

[smartnav_usb.py](../smartnav_usb.py) implements the USB transport and decodes scan lines into marker coordinates. It verifies the local firmware image before attempting to configure the device. The shared driver uses the [Linuxtrack hardware protocol](https://github.com/uglyDwarf/linuxtrack/blob/205f8d65107059061645f9c1a3c7a2c5828383d5/src/tir_hw.c) and [image format](https://github.com/uglyDwarf/linuxtrack/blob/205f8d65107059061645f9c1a3c7a2c5828383d5/src/tir_img.c). See the [upstream license](../LICENSE-linuxtrack).

Testing on a virtual X server exercises the interface, XTest output and simulated input. It does not validate USB initialization, hardware switch polarity or tracking quality on a physical Linux machine.

## Interactive diagnostics

- `check_panel.py` opens a temporary panel using a demo profile. It does not take over the camera.
- `probe.py` is a Windows camera diagnostic. It closes the running SmartNAV instance and attempts to restore it afterwards. The default run reads frames for five seconds. Adding `--move` lets the camera move the actual pointer. Console output can contain coordinates.
- `check_minimize.py --desktop` is an opt-in Windows regression check. It requires SmartNAV to be running. It moves the real pointer and clicks the test window's minimize button using a simulated switch. Save your work and do not use another mouse during the test.

Quit Huga Mouse before running either hardware diagnostic. To recover manually, the original Windows application is usually at `C:\Program Files (x86)\NaturalPoint\SmartNav\SmartNAV.exe`.
