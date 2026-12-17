# Huga Mouse

**Use head movement to point and switches or dwell time to click.** Huga Mouse (Icelandic *HugaMús*) is an independent desktop application for Windows and Linux/Xorg. Its name comes from *Hugi* and the Icelandic word *mús* (mouse).

[HeadMouse Nano setup](#headmouse-nano-and-smartcu) · [Leiðbeiningar á íslensku](LESTU-MIG.txt) · [Choose an input](#choose-an-input) · [Windows](#windows) · [Linux](#linux) · [Controls](#controls) · [Hardware notes](docs/hardware.md)

![Huga Mouse with linked horizontal and vertical speed controls, smoothing, a marker display and shortcuts](docs/movement.png)

*Windows control panel with simulated marker data in the optional SmartNAV compatibility mode.*

## Choose an input

**You can use Huga Mouse without installing the SmartNAV application on Windows or Linux.** Open **Devices → Input device** before starting. The available features depend on what the device reports.

| Input | What it does | Status |
| --- | --- | --- |
| **Direct USB · SmartNav 4** | Huga Mouse reads the camera and its two switch inputs through its own user-space USB driver. | Experimental on both platforms. USB descriptors checked against a physical camera. Initialization and frame processing tested with a simulated device. Live streaming needs hardware verification. |
| **System pointer · dwell clicks** | Adds optional dwell clicks to a mouse that already moves the desktop pointer, including the type of USB mouse emulated by HeadMouse Nano. | No camera, firmware or special driver required by Huga Mouse. No extra motion filter is active in this mode. |
| **HeadMouse Nano · SmartCU** | Optional Windows x64 controls for speed, smoothing, click assistance and sign-in. | Tested with a Nano on one Windows PC. See the [setup guide](#headmouse-nano-and-smartcu). |
| **SmartNAV compatibility** | Uses the installed camera library and existing NaturalPoint USB driver. Available on Windows with the matching installation and bridge. | The original Windows path used for physical SmartNav 4 tracking and switch tests. |

Direct USB supports **SmartNav 4 (131d:0106)**. The camera needs its own firmware data. The application, the USB driver and the firmware are separate components. No NaturalPoint files are included in this repository.

A standard USB mouse reports pointer movement that the device has already processed. In system pointer mode Huga Mouse observes the desktop pointer for dwell clicks. It does not apply a second motion filter, move the pointer, intercept physical switches or distinguish one HID mouse from another. Select the separate Nano option for motion controls.

TrackIR 5 and ordinary webcams require different capture and tracking code. They are not supported by the SmartNav 4 driver. Wayland is also unsupported.

## Windows

Use a regular Python 3.10 or newer installation with Tk from [python.org](https://www.python.org/downloads/windows/). [Download the source](https://github.com/runarbjorn/huga-mouse/archive/refs/heads/main.zip), extract it and open PowerShell in the project directory.

### System pointer

Run `python hugamus.py`, open **Devices → Input device**, choose **System pointer · dwell clicks**, then select **Start dwell controls**. Open **Dwell toolbar** from the sidebar if you want automatic clicks and select an action. No SmartNAV installation or USB packages are needed for this mode.

### HeadMouse Nano and SmartCU

This optional mode is for a HeadMouse Nano (USB 0A95:0003) on Windows x64. Use a regular Python installation with Tk. The Nano speed controls require the [Raw Accel 1.7.1 driver](https://github.com/a1xd/rawaccel/releases/tag/v1.7.1). The application does not install drivers. The Raw Accel window can stay closed.

**Building the GitHub download.** The source archive does not include executables or driver libraries. Extract Raw Accel separately. In PowerShell, open the Huga Mouse source directory and run the following with the folder containing `wrapper.dll`, `Newtonsoft.Json.dll` and `LICENSE`. Skip the build if you already have both `HugaMouse.exe` and `Nano movement\NanoMotion.exe`.

```powershell
.\build.ps1 -RawAccelDirectory "C:\Tools\RawAccel"
```

Keep the application folder in a stable location. Leave the Nano on its normal mouse driver. The SmartNav camera's WinUSB and firmware instructions do not apply to the Nano.

1. Open **HugaMouse.exe** and select **Devices → Input device → HeadMouse Nano · SmartCU**. Selecting a device does not apply a speed or start a filter. Camera lighting, dot tracking, camera switches and firmware controls are hidden.
2. Under **Movement**, set your own speed (50–300%) and SmartCU strength (10–120). **Turn on SmartCU** saves and applies the chosen speed and sets the driver's smoothing and damping to zero. Use **Apply movement settings** after changing the speed. Strength updates live. To use the driver's smoothing or small movement damping instead, turn off SmartCU first.
3. Under **Clicks**, set **Delay before dragging** from 0 to 500 ms. Zero disables assistance. With SmartCU active, small movements during the first part of a press are discarded. Release early to click or hold longer to drag. Nano dwell controls are under **Behavior**.
4. To restore these settings at Windows sign-in, enable **Start at Windows sign-in** under **Devices** after saving a speed. Disable it there before moving the folder. Open the tray icon to return to settings. **Use Windows movement** removes the Nano speed profile and stops the filter.

Speed is device-specific. SmartCU smoothing and click assistance can affect other mice. Windows handles monitor transitions. The filter operates on desktop movement, independently of the NaturalPoint camera software. Preferences are per Windows user. Camera profiles, device selection and Nano settings are stored separately.

#### Hold the right button to scroll

Turn on SmartCU, then enable **Clicks → Hold the right button to scroll**. This optional setting replaces right-button dragging while active. It can affect other mice. The left button is unchanged.

- Tap and release for a right click. Hold past **Hold time** (100–1000 ms, initially 200 ms), then move your head to scroll. The pointer stays in place. A release without a scroll step normally gives one right click. Releasing after scrolling stops the gesture without opening a menu.
- **Direction** offers both axes, vertical only or horizontal only. Use the separate reverse switches and **Scroll sensitivity** (1–10). Horizontal scrolling requires an application and content that support it.
- The hold time is independent of the drag delay. A left press, pause or inactivity timeout cancels the gesture. Disable the switch to restore normal right dragging. If another utility such as X-Mouse Button Control also maps a long right press, use one mapping at a time. Huga Mouse does not edit other utilities.

**Testing and recovery.** Use **Clicks → Test clicks on a blue screen** to check both switches. If a tap starts a drag, increase the delay a little. If a deliberate drag starts too late, shorten the delay. **Pause** suspends SmartCU and click assistance. Turn off SmartCU under **Movement** to leave the speed profile active. If the device selector is locked, use **Stop to change device** under **Devices**.

### Direct USB for SmartNav 4

This path uses the Windows **WinUSB** device driver and libusb. The application never changes the device driver. If the camera currently uses NaturalPoint's `npusbio`, a successful detection does not mean WinUSB can open it. Changing that binding can disable your existing SmartNAV setup. Keep another way to control the computer and use a separate test system for initial trials. See [Windows USB requirements and recovery](docs/hardware.md#windows-usb-binding).

1. Prepare the Python environment and install the USB packages.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-usb.txt
.\.venv\Scripts\python.exe hugamus.py
```

2. In **Devices**, choose **Direct USB · SmartNav 4** and use **Import firmware** to select your own `sn4.fw`. You can also supply a matching `cameradll.dll` as a data file. Huga Mouse reads the firmware bytes and verifies their hash. This route does not load the DLL as executable code.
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

The installer uses sudo for system packages and a udev rule limited to USB ID `131d:0106`. It installs the app for the current user. Launch **Huga Mouse** from the applications menu. Choose **System pointer** for dwell clicks with an existing mouse. For SmartNav 4, select **Devices → Import firmware** and choose your own `sn4.fw`.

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

- **Movement** with a camera lets you link both axes or tune them separately. Start with **Use SmartNAV 3.3 movement**, speed **11** and smoothing **120**. This filter is implemented in Huga Mouse and works independently of the SmartNAV software.
- **Dwell toolbar** lets you select a click action. To drag, dwell on the item and then dwell at the destination. Select **Off** to stop dwell clicks.
- **Devices** shows camera settings when a camera is selected. Green means the dot is within the size limits. Lower the light threshold if the marker is difficult to detect.
- **Save** keeps your profile for next time. Use **Settings** to create a profile or import a SmartNAV XML file.

## Language and startup options

English is the default. To use the Icelandic interface, set `HUGAMOUSE_LANG=is` before starting. The optional `HUGAMOUSE_INPUT` environment variable selects the initial input. Valid values are `usb`, `pointer`, `nano` (Windows) and, where available, `legacy`. Windows remembers the last choice made in Devices and prefers it over this initial value. Quit any running instance before changing startup options.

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
