# Huga Mouse

**Control your pointer with head movement using a NaturalPoint SmartNav 4.** Wear a reflective dot, move your head to point, and click with a connected switch or by holding the pointer still.

Huga Mouse is an independent desktop app for people who want to keep using their SmartNav hardware. Its Icelandic name, **HugaMús**, comes from the name *Hugi* and the word *mús* (mouse).

[Windows setup](#windows) · [Linux setup](#linux) · [Controls](#controls) · [Testing](#testing) · [Icelandic interface](#language)

![Huga Mouse movement controls, with linked horizontal and vertical speed, smoothing, a marker display and quick controls](docs/movement.png)

*Windows control panel with a demonstration profile and simulated marker data.*

## Compatibility

| Platform | Status | Requirements |
| --- | --- | --- |
| Windows 11 | Head tracking and left and right switch clicks tested on a physical SmartNav 4 | Installed SmartNAV 3.3.0039.0 camera library and NaturalPoint USB driver |
| Linux on Xorg | Experimental. The control panel and pointer movement have been tested on a virtual X display. Physical USB tracking still needs verification. | Python 3.10+, Tk, PyUSB, libusb, XTest and a matching firmware image from your own installation |
| Wayland | Unsupported | Use an Xorg session |

The supported USB device is **131d:0106**. The app does not bundle NaturalPoint software, drivers or firmware.

## Windows

Keep your current mouse or another input method available for the first test. Save any unsaved SmartNAV settings before switching. Huga Mouse asks SmartNAV to exit and can stop it if it does not respond within 1.4 seconds.

1. Keep the original SmartNAV installation in its default location. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/windows/) with Tk and the Windows registry entries enabled.
2. [Download the source](https://github.com/runarbjorn/huga-mouse/archive/refs/heads/main.zip) and extract it, or clone this repository.
3. From PowerShell in the extracted directory, build the two local executables. The script uses the .NET Framework C# compiler, checks the camera library and runs the test suite.

```powershell
.\build.ps1
.\HugaMouse.exe
```

4. Wear your reflective dot and select **Test movement · 20 s**. The test disables clicks. Watch for a green dot in the camera panel. If SmartNAV was running, it resumes at the end of the trial.
5. Open **Clicks** and select **Test clicks on a blue screen · 25 s** to check your switches. Press Esc to finish early.
6. Choose **Take over from SmartNAV** for everyday use. If no usable marker appears within 18 seconds during a normal handoff, the app attempts to restore SmartNAV.

**Minimize and X hide the window in the Windows system tray.** Tracking continues. Click the green pointer icon by the clock or open `HugaMouse.exe` again. Right-click the icon for quick controls. **Back to SmartNAV** closes Huga Mouse and starts SmartNAV. **Quit Huga Mouse** also restores SmartNAV if it was running when Huga Mouse took over.

The Windows bridge validates a specific 32-bit camera library before opening the device. An unknown version stops the handoff. Keep the version check in place. See [hardware and implementation notes](docs/hardware.md).

## Linux

The Linux backend talks directly to the camera over USB. Run the app under your regular desktop account in an Xorg session. Keep a second input method available while testing.

On Ubuntu or Debian, extract the source, open the project directory and supply the matching firmware from your own SmartNAV installation. The helper checks the SHA-256 digest and writes a local file. Keep both the DLL and firmware out of Git.

```sh
python3 smartnav_usb.py /path/to/your/cameradll.dll sn4.fw
sh install-linux.sh
```

The installer uses `sudo` for package installation and a udev rule limited to this USB device. It places the application in the current user's data directory, copies the firmware to the user's configuration directory and creates a **Huga Mouse** desktop entry. Start the app from the applications menu and try the movement test first. If the camera is unavailable, reconnect it after installing the rule.

## Controls

| Action | Default control |
| --- | --- |
| Pause or resume | F9 |
| Center the pointer | F12 |
| Precision mode | Hold F8 |
| Vertical scrolling | Hold F11 |
| Left click | Switch 2 |
| Right click | Switch 1 |

On first launch, Windows imports available settings from the installed SmartNAV `Default.xml`. Your switch assignments and shortcuts may differ. Global keys can also reach other applications.

- **Movement** lets you link the two axes or tune them separately. For a starting point, enable **Use SmartNAV 3.3 movement**, set both speeds to **11** and smoothing to **120**. Display size and operating system mouse acceleration affect the result.
- **Clicks** lets you assign the two switches. For hands-free clicks, open the **Dwell toolbar** and select an action. To drag, dwell on the item, move to the destination and dwell again. Select **Off** to stop dwell clicks.
- **Camera** shows detected dots. Green means the dot is within the configured size limits. Lower the light threshold if the marker is difficult to detect.
- **Save** keeps your profile for next time. Use **Settings** to create a profile or import a SmartNAV XML file.

## Language

English is the default. To use the Icelandic interface, quit any running instance first and start it with `HUGAMOUSE_LANG=is`.

```powershell
$env:HUGAMOUSE_LANG = 'is'
.\HugaMouse.exe
```

```sh
HUGAMOUSE_LANG=is python3 hugamus.py
```

## Local data

Profiles and the latest diagnostic summaries live in `%LOCALAPPDATA%\HugaMus` on Windows or `$XDG_CONFIG_HOME/hugamus` on Linux, which defaults to `~/.config/hugamus`. The click test records button names and relative timestamps. The app processes marker coordinates locally. It does not save camera photos or typed text. The optional typing pause checks whether supported keys are down.

## Testing

Run the unit tests with Python and Tk installed. The panel check needs an interactive desktop. Neither command opens the camera.

```sh
python -B -m unittest
python -B check_panel.py
```

The separate Windows tools `probe.py` and `check_minimize.py --desktop` temporarily take over the device or move the system pointer. Read the [test notes](docs/hardware.md) before using them. Runtime artwork is included in `controls.zip`. Only rebuilding the artwork with `make_skin.py` requires Pillow.

## Credits

Huga Mouse is independent of NaturalPoint. The Linux USB backend draws on [Linuxtrack](https://github.com/uglyDwarf/linuxtrack/tree/205f8d65107059061645f9c1a3c7a2c5828383d5/src). Its original [MIT notice](LICENSE-linuxtrack) is included. Please leave personal profiles, logs, camera libraries and device firmware out of issues and patches.
