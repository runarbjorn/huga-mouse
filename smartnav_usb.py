"""SmartNav 4 USB transport. Packet format and startup based on Linuxtrack (see LICENSE-linuxtrack)."""
from language import tr
import hashlib
from functools import reduce
from operator import xor
from pathlib import Path
import os
import struct
import time

FIRMWARE = '8add157e4080541586ed7099da23cbcf53ab0946ed323693514bf5a9ef750439'
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'hugamus'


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
    return (data[0]&3)<<2, [(x/n,y/n,n/2) for x,y,n in totals.values()]


class Source:
    def __init__(self):
        import usb.core
        import usb.util
        self.usb = usb
        self.closed = False
        self.ir, self.level = True,100
        fw = firmware(CONFIG/'sn4.fw')
        self.dev = usb.core.find(idVendor=0x131d,idProduct=0x0106)
        if not self.dev:
            raise RuntimeError(tr('SmartNav 4 not found on USB'))
        usb.util.claim_interface(self.dev,0)
        try:
            self.start(fw)
        except Exception:
            self.close()
            raise

    def send(self, *payload):
        if self.dev.write(2,bytes(payload),timeout=500) != len(payload):
            raise IOError(tr('Incomplete USB transfer'))

    def request(self, code, tag):
        for _ in range(8):
            self.send(code)
            try:
                reply = self.dev.read(0x84,512,timeout=250)
                if len(reply)>=7 and reply[1]==tag:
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
                self.dev.read(0x84,512,timeout=100)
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

    def command(self, msg):
        if msg in ('on','off'):
            self.ir = msg=='on'
        else:
            self.level = max(30,min(253,int(msg)))

    def frames(self):
        previous = None
        while not self.closed:
            current = self.ir, self.level
            if previous != current:
                self.send(0x10,0x80 if self.ir else 0,0x80)
                self.send(0x15,self.level,1,0)
                previous = current
            try:
                data = self.dev.read(0x86,16384,timeout=150)
            except self.usb.core.USBTimeoutError:
                continue
            try:
                yield decode(bytes(data))
            except ValueError:
                continue

    def close(self):
        self.closed = True
        try:
            self.stop_video()
        finally:
            self.usb.util.dispose_resources(self.dev)


if __name__ == '__main__':
    import sys
    data = firmware(sys.argv[1])
    dest = Path(sys.argv[2]) if len(sys.argv)>2 else CONFIG/'sn4.fw'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(data)
    print(dest, hashlib.sha256(firmware(dest)).hexdigest())
