#!/bin/sh
# Local, per-user installation for Ubuntu/Debian with an Xorg desktop.
set -eu
cd "$(dirname "$0")"
if [ "$(id -u)" = 0 ]; then
    echo "Run the installer as a regular user."
    exit 1
fi
if [ ! -f sn4.fw ]; then
    echo "Provide sn4.fw from your own SmartNav 4 installation. See README.md."
    exit 1
fi
python3 -B -c 'from smartnav_usb import firmware; firmware("sn4.fw")'
sudo apt-get install python3-tk python3-usb libusb-1.0-0 libxtst6
base="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$base/hugamus"
mkdir -p "$dest" "$base/applications"
for file in language.py hugamus.py panel.py controls.zip hugamus.png x11.py motion.py profiles.py smartnav_usb.py click_test.py LICENSE-linuxtrack; do
    install -m 644 "$file" "$dest/$file"
done
python3 -B smartnav_usb.py sn4.fw
settings="${XDG_CONFIG_HOME:-$HOME/.config}/hugamus/profiles.json"
if [ -f profiles.json ] && [ ! -e "$settings" ]; then
    install -m 600 profiles.json "$settings"
fi
printf '%s\n' '[Desktop Entry]' 'Name=Huga Mouse' 'Type=Application' "Icon=$dest/hugamus.png" \
    "Exec=/usr/bin/python3 -B \"$dest/hugamus.py\"" 'Terminal=false' 'Categories=Accessibility;Utility;' \
    > "$base/applications/hugamus.desktop"
sudo install -m 644 70-hugamus.rules /etc/udev/rules.d/70-hugamus.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --action=add --subsystem-match=usb --attr-match=idVendor=131d --attr-match=idProduct=0106
echo "Select Xorg at login and open Huga Mouse from the applications menu."
