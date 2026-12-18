"""SmartNav 4 USB transport. Packet format and startup based on Linuxtrack (see LICENSE-linuxtrack)."""
from language import tr
import hashlib
from functools import reduce
from operator import xor
from pathlib import Path
import os
import threading
import argparse
import tempfile
from contextlib import suppress
import struct
import time

FIRMWARE = '8add157e4080541586ed7099da23cbcf53ab0946ed323693514bf5a9ef750439'
WINDOWS = os.name == 'nt'
CONFIG = (Path(os.environ['LOCALAPPDATA'])/'HugaMus' if WINDOWS else
          Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'hugamus')
VENDOR, PRODUCT = 0x131d, 0x0106
COMMAND, STATUS, VIDEO = 0x02, 0x84, 0x86
INTERFACE = 0


def windows_binding():
    """Read the driver service for a present camera, never change its binding."""
    if not WINDOWS:
        return None
    import ctypes as c
    import winreg
    parent = r'USB\VID_131D&PID_0106'
    locate=c.WinDLL('cfgmgr32').CM_Locate_DevNodeW
    locate.argtypes=[c.POINTER(c.c_uint32),c.c_wchar_p,c.c_uint32]
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            'SYSTEM\\CurrentControlSet\\Enum\\'+parent) as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                name=winreg.EnumKey(root,index)
                node=c.c_uint32()
                if locate(c.byref(node),parent+'\\'+name,0)==0:
                    with winreg.OpenKey(root,name) as instance:
                        return winreg.QueryValueEx(instance,'Service')[0].lower()
    except OSError:
        return None
    return None


def require_compatible_binding():
    binding=windows_binding()
    if binding and binding!='winusb':
        raise RuntimeError(tr('Windows is using %s. Direct USB requires WinUSB. No driver was changed.')%binding)


def install_firmware(path, destination=None):
    """Import private firmware as data only. Never load an input DLL as code."""
    data = firmware(path)
    dest = Path(destination) if destination else CONFIG/'sn4.fw'
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if dest.read_bytes() == data:
            return dest
        raise FileExistsError(tr('A different file already exists at the firmware destination.'))
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
            temp = Path(f.name)
            f.write(data)
        firmware(temp)
        os.link(temp,dest)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return dest


def discover():
    """Read standard descriptors only. No interface claim, reset or vendor commands."""
    try:
        import usb.core
        import usb.util
        options = dict(idVendor=VENDOR,idProduct=PRODUCT,find_all=True)
        if WINDOWS:
            import libusb_package
            backend = libusb_package.get_libusb1_backend()
            if not backend:
                raise RuntimeError(tr('The libusb backend is unavailable.'))
            options['backend'] = backend
    except ImportError as e:
        raise RuntimeError(tr('USB packages missing. See the Direct USB setup guide.')) from e
    devices = list(usb.core.find(**options))
    if not devices:
        raise RuntimeError(tr('SmartNav 4 not found on USB'))
    if len(devices)!=1:
        raise RuntimeError(tr('Connect just one SmartNav 4 for direct USB.'))
    dev=devices[0]
    validate_device(dev)
    return usb,dev


def validate_device(dev):
    if (dev.idVendor,dev.idProduct)!=(VENDOR,PRODUCT):
        raise ValueError(tr('Unexpected USB device.'))
    for config in dev:
        if config.bConfigurationValue!=1:
            continue
        for interface in config:
            if interface.bInterfaceNumber!=INTERFACE or interface.bAlternateSetting!=0:
                continue
            bulk={ep.bEndpointAddress for ep in interface if (ep.bmAttributes&3)==2}
            if {COMMAND,STATUS,VIDEO} <= bulk:
                return
    raise ValueError(tr('Unsupported SmartNav USB interface or endpoints.'))


def firmware(path):
    data = Path(path).read_bytes()
    if len(data) == 4528640:
        data = data[364640:364640+169289]
    if hashlib.sha256(data).hexdigest() != FIRMWARE:
        raise ValueError(tr('The file does not contain a recognized SmartNav 4 firmware image.'))
    return data


def checksum(data):
    value = 0
    for b in data:
        value = ((value+b) ^ (b << 4)) & 65535
    return value


def decode(data):
    if (len(data)<12 or len(data)%4 or data[1] != 0 or reduce(xor,data[:8])!=0xaa
            or int.from_bytes(data[-4:],'big') != len(data)-4):
        raise ValueError(tr('Invalid USB frame'))
    runs = []
    for y,x,end,b in struct.iter_unpack('BBBB',data[8:-4]):
        y |= ((b&4)<<6) | ((b&32)<<4)
        x |= ((b&2)<<7) | ((b&16)<<5) | ((b&128)<<3)
        end |= ((b&1)<<8) | ((b&8)<<6) | ((b&64)<<4)
        if end < x or y >= 480 or end >= 1280:
            continue
        runs.append((y,x,end))
    # Join touching scan lines into connected components. X has two samples per pixel.
    parents = list(range(len(runs)))
    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    runs.sort()
    first = 0
    for i,(y,x,end) in enumerate(runs):
        while runs[first][0] < y-1:
            first += 1
        for j in range(first,i):
            _, left,right = runs[j]
            if right+1 >= x and end+1 >= left:
                parents[root(j)] = root(i)
    totals = {}
    for i,(y,x,end) in enumerate(runs):
        n = end-x+1
        p = totals.setdefault(root(i), [0,0,0])
        p[0] += n*(x+end)/4
        p[1] += n*y
        p[2] += n
    # Active-low USB bit 0 is the bridge's switch 2, bit 1 is switch 1.
    switches = ((data[0] & 1) << 3) | ((data[0] & 2) << 1)
    return switches, [(x/n,y/n,n/2) for x,y,n in totals.values()]


class Source:
    def __init__(self):
        try:
            fw = firmware(CONFIG/'sn4.fw')
        except FileNotFoundError as e:
            raise RuntimeError(tr('Import sn4.fw in the Devices panel before starting Direct USB.')) from e
        require_compatible_binding()
        self.usb,self.dev = discover()
        self.io_lock = threading.Lock()
        self.closed = False
        self.ir, self.level = True,100
        try:
            self.usb.util.claim_interface(self.dev,INTERFACE)
        except (OSError,NotImplementedError) as e:
            self.usb.util.dispose_resources(self.dev)
            msg = (tr('Cannot open SmartNav 4. Direct USB needs WinUSB and exclusive access.')
                   if WINDOWS else tr('Cannot open SmartNav 4. Check USB permissions and close other camera apps.'))
            raise RuntimeError(msg) from e
        try:
            self.start(fw)
        except Exception:
            with suppress(Exception):
                self.close()
            raise

    def send(self, *payload):
        if self.dev.write(COMMAND,bytes(payload),timeout=500) != len(payload):
            raise IOError(tr('Incomplete USB transfer'))

    def request(self, code, tag):
        for _ in range(8):
            self.send(code)
            try:
                reply = self.dev.read(STATUS,512,timeout=250)
                if len(reply)>=7 and reply[1]==tag and (tag!=0x20 or reply[0]==7):
                    return reply
            except self.usb.core.USBTimeoutError:
                pass
        raise TimeoutError(tr('Camera did not respond'))

    def stop_video(self):
        self.send(0x14,1)
        self.send(0x10,0,0xf0)
        self.send(0x13)
        time.sleep(.05)

    def start(self, fw):
        self.stop_video()
        for _ in range(16):
            try:
                self.dev.read(STATUS,512,timeout=100)
            except self.usb.core.USBTimeoutError:
                break
        self.request(0x17,0x40)
        status = self.request(0x1d,0x20)
        check = checksum(fw)
        if status[3]!=1 or (status[4]<<8 | status[5]) != check:
            # Volatile FPGA configuration only, no EEPROM programming.
            self.send(0x1b)
            for offset in range(0,len(fw),60):
                block = fw[offset:offset+60]
                self.send(0x1c,len(block),*block)
            self.send(0x19,5,16,16,0)
            self.send(0x1f,32)
            status = self.request(0x1d,0x20)
        if (status[4]<<8 | status[5]) != check:
            raise IOError(tr('Firmware verification failed'))
        if status[6]==1:
            self.send(0x20)
            for _ in range(20):
                status = self.request(0x1d,0x20)
                if status[6]==2:
                    break
            if status[6]==2:
                self.send(0x19,4,15,0,15)
                self.send(0x19,20,16,0,1)
                self.send(0x23,144,11,0,1,60)
                self.send(0x23,144,240,50,1,60)
                self.send(0x19,20,16,0,0)
        if status[6]!=2:
            raise IOError(tr('Camera is not ready'))
        self.send(0x19,3,15,0,0)
        self.send(0x14,0)
        # Green status indicator. The IR setting is controlled independently.
        self.send(0x10,0x20,0x20)

    def command(self, msg):
        if msg in ('on','off'):
            self.ir = msg=='on'
        else:
            self.level = max(30,min(253,int(msg)))

    def frames(self,deadline=None):
        previous = None
        while not self.closed and (deadline is None or time.monotonic()<deadline):
            with self.io_lock:
                if self.closed:
                    return
                current = self.ir, self.level
                if previous != current:
                    self.send(0x10,0x80 if current[0] else 0,0x80)
                    self.send(0x15,current[1],1,0)
                    previous = current
                try:
                    data = self.dev.read(VIDEO,16384,timeout=150)
                except self.usb.core.USBTimeoutError:
                    continue
            try:
                frame=decode(bytes(data))
            except ValueError:
                continue
            if not self.closed:
                yield frame

    def close(self):
        if self.closed:
            return
        self.closed = True
        with self.io_lock:
            try:
                with suppress(OSError):
                    self.stop_video()
            finally:
                try:
                    self.usb.util.release_interface(self.dev,INTERFACE)
                finally:
                    self.usb.util.dispose_resources(self.dev)


def sample(seconds=5):
    """Exercise the camera without importing the desktop or injecting pointer events."""
    camera=Source()
    count=seen=changes=0
    last=None
    try:
        for state,points in camera.frames(time.monotonic()+seconds):
            count+=1
            seen+=bool(points)
            changes+=last is not None and state!=last
            last=state
    finally:
        camera.close()
    print(f'Valid frames: {count}. Frames with dots: {seen}. Switch transitions: {changes}.')
    if not count:
        raise RuntimeError('No valid frames received.')


def main():
    parser=argparse.ArgumentParser(description='Huga Mouse SmartNav 4 USB driver')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--check',action='store_true',help='Read USB descriptors and verify local firmware without claiming the device')
    mode.add_argument('--sample',action='store_true',help='Open the camera exclusively for five seconds without controlling the pointer')
    parser.add_argument('source',nargs='?',help='Your sn4.fw or matching cameradll.dll')
    parser.add_argument('destination',nargs='?',help='Optional output filename')
    args=parser.parse_args()
    try:
        if (args.check or args.sample) and args.source:
            parser.error('Use a separate command to import firmware.')
        if args.sample:
            sample()
        elif args.check:
            usb,device=discover()
            usb.util.dispose_resources(device)
            print('SmartNav 4 131d:0106: matching interface and bulk endpoints. Streaming not tested.')
            firmware(CONFIG/'sn4.fw')
            print('Local sn4.fw matches the supported SHA-256 digest.')
            require_compatible_binding()
        elif args.source:
            print('Firmware verified:',install_firmware(args.source,args.destination))
        else:
            parser.print_help()
    except (OSError,RuntimeError,ValueError,NotImplementedError) as exc:
        parser.exit(1,str(exc)+'\n')


if __name__ == '__main__':
    main()
