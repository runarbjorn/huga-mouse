# Huga Mouse

**Use head movement to point and switches or dwell time to click.** Huga Mouse (Icelandic *HugaMús*) is an independent desktop application for Windows and Linux/Xorg. Its name comes from *Hugi* and the Icelandic word *mús* (mouse).

[Choose an input](#choose-an-input) · [Windows](#windows) · [Linux](#linux) · [Controls](#controls) · [Hardware notes](docs/hardware.md)

![Huga Mouse with linked horizontal and vertical speed controls, smoothing, a marker display and shortcuts](docs/movement.png)

*Windows control panel with simulated marker data in the optional SmartNAV compatibility mode.*

## Choose an input

**You can use Huga Mouse without installing the SmartNAV application on Windows or Linux.** Open **Camera → Input device** before starting. The available features depend on what the device reports.

| Input | What it does | Status |
| --- | --- | --- |
| **Direct USB · SmartNav 4** | Huga Mouse reads the camera and its two switch inputs through its own user-space USB driver. | Experimental on both platforms. USB descriptors checked against a physical camera. Initialization and frame processing tested with a simulated device. Live streaming needs hardware verification. |
| **System pointer · dwell clicks** | Adds optional dwell clicks to a mouse that already moves the desktop pointer, including the type of USB mouse emulated by HeadMouse Nano. | No camera, firmware or special driver required by Huga Mouse. HeadMouse Nano hardware has not been tested. |
| **SmartNAV compatibility** | Uses the installed camera library and existing NaturalPoint USB driver. Available on Windows with the matching installation and bridge. | The original Windows path used for physical SmartNav 4 tracking and switch tests. |

Direct USB supports **SmartNav 4 (131d:0106)**. The camera needs its own firmware data. The application, the USB driver and the firmware are separate components. No NaturalPoint files are included in this repository.

A standard USB mouse reports pointer movement that the device has already processed. In system pointer mode Huga Mouse observes the desktop pointer for dwell clicks. It does not apply a second motion filter, move the pointer, intercept physical switches or distinguish one HID mouse from another. Camera settings and speed sliders apply to tracking inputs only.

TrackIR 5 and ordinary webcams require different capture and tracking code. They are not supported by the SmartNav 4 driver. Wayland is also unsupported.

## Windows

Use a regular Python 3.10 or newer installation with Tk from [python.org](https://www.python.org/downloads/windows/). [Download the source](https://github.com/runarbjorn/huga-mouse/archive/refs/heads/main.zip), extract it and open PowerShell in the project directory.

### System pointer

Run `python hugamus.py`, open **Camera → Input device**, choose **System pointer · dwell clicks**, then select **Start dwell controls**. The toolbar starts with automatic clicks off. Select an action to enable it. No SmartNAV installation or USB packages are needed for this mode.

### Direct USB for SmartNav 4

This path uses the Windows **WinUSB** device driver and libusb. The application never changes the device driver. If the camera currently uses NaturalPoint's `npusbio`, a successful detection does not mean WinUSB can open it. Changing that binding can disable your existing SmartNAV setup. Keep another way to control the computer and use a separate test system for initial trials. See [Windows USB requirements and recovery](docs/hardware.md#windows-usb-binding).

1. Prepare the Python environment and install the USB packages.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-usb.txt
.\.venv\Scripts\python.exe hugamus.py
```

2. In **Camera**, choose **Direct USB · SmartNav 4** and use **Import firmware** to select your own `sn4.fw`. You can also supply a matching `cameradll.dll` as a data file. Huga Mouse reads the firmware bytes and verifies their hash. This route does not load the DLL as executable code.
3. With a test camera already bound to WinUSB, follow the [first camera test](#first-camera-test). The firmware stays in your local user directory.

### Optional launcher and compatibility mode

Run `.\build.ps1` to build `HugaMouse.exe` and the optional `Camera.exe` bridge with the .NET Framework C# compiler. This build runs the unit tests without requiring SmartNAV. The launcher prefers the project's `.venv` when present. Running the Python interface directly does not require a build for Direct USB or system pointer mode.

If you already use SmartNAV and want to keep your current setup, leave the original driver and camera library in place. Run `.\build.ps1 -CheckSmartNav` to verify the supported library. When the original application, library and bridge are present, Huga Mouse defaults to compatibility mode unless it detects WinUSB. You can choose a different input before starting.

Save your SmartNAV settings first. In compatibility mode **Take over from SmartNAV** asks SmartNAV to close and can stop it after 1.4 seconds. If Huga Mouse took over from SmartNAV and sees no usable marker in the first 18 seconds, it attempts to restore SmartNAV. Direct USB does not stop SmartNAV for you.

**Minimize and X hide the window in the Windows system tray.** Click the green pointer icon by the clock or open `HugaMouse.exe` again. Right-click for quick controls. **Quit Huga Mouse** restores SmartNAV if the app took over from it. **Back to SmartNAV** is available in compatibility mode.

## Linux

**No Windows software, Wine or SmartNAV installation is required.** Use an Xorg desktop session. The desktop backend uses XTest. The optional SmartNav 4 driver uses the Linux USB stack through PyUSB and libusb.

On Ubuntu or Debian, open the extracted project directory and run the installer as your regular user.

```sh
sh install-linux.sh
```

The installer uses sudo for system packages and a udev rule limited to USB ID `131d:0106`. It installs the app for the current user. Launch **Huga Mouse** from the applications menu. Choose **System pointer** for dwell clicks with an existing mouse. For SmartNav 4, select **Camera → Import firmware** and choose your own `sn4.fw`.

If you already have that file, you can import it during installation instead.

```sh
sh install-linux.sh /path/to/sn4.fw
```

A matching camera DLL from your own files can also be used as a one-time data source. Neither a Windows runtime nor a DLL is needed to run the Linux driver. Reconnect the camera if the new USB permissions have not taken effect. The installer does not download firmware.

## First camera test

Keep a backup input device available. For Direct USB, close any other program using the test camera. Run these optional checks from the project directory using the Python interpreter with the USB packages installed.

```sh
python3 smartnav_usb.py --check
python3 smartnav_usb.py --sample
```

On Windows use `.\.venv\Scripts\python.exe` instead of `python3`. The first command checks USB descriptors and the local firmware without claiming the device. On Windows it also reports an incompatible driver binding if detected. The second opens the camera exclusively and counts frames, visible dots and switch transitions for five seconds. It does not move the pointer or send clicks.

1. Wear your reflective dot and choose **Test movement · 20 s**. This test disables clicks. Check that the pointer follows you and that you can hold it on a small target.
2. Open **Clicks** and select **Test clicks on a blue screen · 25 s**. Press Esc to finish early.
3. Select **Start tracking** or **Take over from SmartNAV** for normal use.

## Controls

| Action | Default camera control |
| --- | --- |
| Pause or resume | F9 |
| Center the pointer | F12 |
| Precision mode | Hold F8 |
| Vertical scrolling | Hold F11 |
| Left click | Switch 2 |
| Right click | Switch 1 |

On first launch Windows can import the installed `Default.xml` if available. Your switch assignments and shortcuts may differ. Global keys can also reach other applications.

- **Movement** lets you link both axes or tune them separately. Start with **Use SmartNAV 3.3 movement**, speed **11** and smoothing **120**. This filter is implemented in Huga Mouse and works independently of the SmartNAV software.
- **Dwell toolbar** lets you select a click action. To drag, dwell on the item and then dwell at the destination. Select **Off** to stop dwell clicks.
- **Camera** shows detected dots. Green means the dot is within the size limits. Lower the light threshold if the marker is difficult to detect.
- **Save** keeps your profile for next time. Use **Settings** to create a profile or import a SmartNAV XML file.

## Language and startup options

English is the default. To use the Icelandic interface, set `HUGAMOUSE_LANG=is` before starting. The optional `HUGAMOUSE_INPUT` environment variable selects the initial input. Valid values are `usb`, `pointer` and, where available, `legacy`. Quit any running instance before changing startup options.

```powershell
$env:HUGAMOUSE_LANG = 'is'
$env:HUGAMOUSE_INPUT = 'pointer'
python hugamus.py
```

```sh
HUGAMOUSE_LANG=is HUGAMOUSE_INPUT=usb python3 hugamus.py
```

## Local data and tests

Profiles, firmware and diagnostic summaries stay in `%LOCALAPPDATA%\HugaMus` on Windows or `$XDG_CONFIG_HOME/hugamus` on Linux (default `~/.config/hugamus`). The click test records button names and relative timestamps. Camera photos and typed text are not saved. The optional typing pause checks whether supported keys are down.

Run the unit tests with Python and Tk installed. The panel check needs an interactive desktop. Neither command opens the camera.

```sh
python -B -m unittest
python -B check_panel.py
```

The compatibility diagnostics `probe.py` and `check_minimize.py --desktop` can stop SmartNAV or move the actual pointer. Read the [test notes](docs/hardware.md) first. Runtime artwork is included in `controls.zip`. Only rebuilding the artwork with `make_skin.py` requires Pillow.

## Credits

Huga Mouse is independent of NaturalPoint. The cross-platform USB driver draws on [Linuxtrack](https://github.com/uglyDwarf/linuxtrack/tree/205f8d65107059061645f9c1a3c7a2c5828383d5/src). Its [MIT notice](LICENSE-linuxtrack) is included. Please keep personal profiles, logs, camera libraries and firmware out of issues and patches.
