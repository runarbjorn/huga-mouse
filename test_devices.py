"""USB contract tests using a simulated camera. No real interface is claimed."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

import devices
from motion import Controller, defaults
import smartnav_usb as driver


class Descriptor(list):
    idVendor, idProduct = driver.VENDOR, driver.PRODUCT
    bInterfaceNumber = bAlternateSetting = 0
    bConfigurationValue = 1


class SimulatedCamera:
    def __init__(self, data, cold=False):
        self.cold = cold
        self.upload = bytearray()
        self.expected = data
        self.writes = []
        self.command = None
        self.packets = iter([
            b'bad frame',
            bytes.fromhex('03 00 a8 00 00 00 00 01 2c 1c 1f 1c 2d 1c 1f 1c 00 00 00 10'),
            bytes.fromhex('01 00 a9 00 00 00 00 02 00 00 00 08'),
        ])

    def write(self, ep, data, timeout):
        assert ep == 2 and 0 < timeout <= 500
        self.command = data[0]
        self.writes.append(data)
        if data[0] == 0x1c:
            assert len(data) == data[1]+2 and data[1] <= 60
            self.upload.extend(data[2:])
        if data[0] == 0x20:
            self.cold = False
        return len(data)

    def read(self, ep, size, timeout):
        assert 0 < timeout <= 500
        if ep == 0x86:
            return next(self.packets)
        assert ep == 0x84
        if self.command == 0x17:
            return bytes([21,0x40])+bytes(19)
        if self.command == 0x1d:
            if self.cold and not self.upload:
                return bytes([7,32,0,0,0,0,0])
            ck = driver.checksum(self.upload if self.cold else self.expected)
            return bytes([7,32,0,1,ck>>8,ck&255,1 if self.cold else 2])
        raise TimeoutError()


class DriverTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        self.blob=bytes(range(191))
        self.fw=self.path/'sn4.fw'
        self.fw.write_bytes(self.blob)
        self.device=SimulatedCamera(self.blob)
        self.backend=SimpleNamespace(util=Mock(),core=SimpleNamespace(USBTimeoutError=TimeoutError))
        binding=patch.object(driver,'windows_binding',return_value=None)
        self.binding=binding.start()
        self.addCleanup(binding.stop)
        for name,value in [('CONFIG',self.path),('FIRMWARE',hashlib.sha256(self.blob).hexdigest()),
                           ('discover',Mock(return_value=(self.backend,self.device)))]:
            p=patch.object(driver,name,value)
            p.start()
            self.addCleanup(p.stop)

    def test_direct_without_smartnav(self):
        for windows in (True,False):
            with self.subTest(windows=windows),patch.object(driver,'WINDOWS',windows):
                self.device=SimulatedCamera(self.blob)
                driver.discover.return_value=(self.backend,self.device)
                source=devices.open_source('usb',SimpleNamespace())
                self.assertFalse(self.device.upload)
                source.command(75)
                source.command('off')
                stream=source.frames()
                self.assertEqual(next(stream),(12,[(270.75,300.5,4)]))
                self.assertEqual(next(stream),(8,[]))
                self.assertIn(bytes([0x15,75,1,0]),self.device.writes)
                self.assertIn(bytes([0x10,0x20,0x20]),self.device.writes)
                self.assertIn(bytes([0x10,0,128]),self.device.writes)
                source.close()
                source.close()
                self.backend.util.release_interface.assert_called_with(self.device,0)
                self.backend.util.dispose_resources.assert_called_with(self.device)
                self.assertEqual(self.device.writes[-1],b'\x13')

    def test_cold_camera_loads_verified_firmware_in_chunks(self):
        self.device.cold=True
        source=driver.Source()
        self.assertEqual(self.device.upload,self.blob)
        self.assertIn(b'\x20',self.device.writes)
        self.assertIn(b'\x14\x00',self.device.writes)
        source.close()

    def test_no_camera_writes_on_claim_failure(self):
        self.backend.util.claim_interface.side_effect=PermissionError()
        with self.assertRaises(RuntimeError):
            driver.Source()
        self.assertEqual(self.device.writes,[])
        self.backend.util.dispose_resources.assert_called_once()

    def test_incompatible_driver_is_left_alone(self):
        self.binding.return_value='npusbio'
        with self.assertRaisesRegex(RuntimeError,'npusbio'):
            driver.Source()
        driver.discover.assert_not_called()
        self.binding.return_value='winusb'
        with patch.dict('os.environ',{},clear=True):
            self.assertEqual(devices.preferred(True),'usb')

    def test_startup_failure_releases_device(self):
        self.device.write=Mock(return_value=0)
        with self.assertRaises(OSError):
            driver.Source()
        self.backend.util.release_interface.assert_called_once_with(self.device,0)
        self.backend.util.dispose_resources.assert_called_once()

    def test_missing_or_corrupt_firmware_never_opens_usb(self):
        self.fw.unlink()
        with self.assertRaises(RuntimeError):
            driver.Source()
        self.fw.write_bytes(b'not firmware')
        with self.assertRaises(ValueError):
            driver.Source()
        driver.discover.assert_not_called()

    def test_import_idempotent_no_overwrite(self):
        dest=self.path/'private'/'sn4.fw'
        for _ in range(2):
            self.assertEqual(driver.install_firmware(self.fw,dest),dest)
        dest.write_bytes(b'other')
        with self.assertRaises(FileExistsError):
            driver.install_firmware(self.fw,dest)
        self.assertEqual(dest.read_bytes(),b'other')

    def test_descriptor_contract(self):
        interface=Descriptor(SimpleNamespace(bEndpointAddress=ep,bmAttributes=2) for ep in (2,132,134,136))
        dev=Descriptor([Descriptor([interface])])
        driver.validate_device(dev)
        dev.idProduct=0x159
        with self.assertRaises(ValueError):
            driver.validate_device(dev)
        dev.idProduct=driver.PRODUCT
        interface[0].bmAttributes=3
        with self.assertRaises(ValueError):
            driver.validate_device(dev)

    def test_legacy_optional(self):
        with patch.dict('os.environ',{},clear=True):
            self.assertEqual(devices.preferred(False),'usb')
            self.assertEqual(devices.preferred(True),'legacy')
        with patch.dict('os.environ',{'HUGAMOUSE_INPUT':'usb'}):
            self.assertEqual(devices.preferred(True),'usb')
        self.assertNotIn('legacy',devices.choices(False))

    def test_pointer_uses_no_camera_or_motion_commands(self):
        mouse=Mock()
        mouse.pos.return_value=(240,140)
        source=devices.open_source('pointer',SimpleNamespace())
        self.assertEqual(next(source.frames()),(12,[]))
        c=Controller(mouse,dict(defaults(),dwell=True,delay=500))
        c.observe_pointer(0)
        c.observe_pointer(.6)
        c.observe_pointer(1.3)
        self.assertEqual(mouse.button.call_count,2)
        mouse.move.assert_not_called()
        mouse.relative.assert_not_called()
        driver.discover.assert_not_called()
        source.close()

    def test_pointer_assist_slows_aim_and_speeds_travel(self):
        from test_hugamus import Mouse
        m=Mouse()
        c=Controller(m,dict(defaults(),pointer_assist=True,fine_gain=50,travel_gain=180))
        c.observe_pointer(0)
        for i in range(1,11):
            m.move(m.pos()[0]+1,500)
            c.observe_pointer(i/100)
        self.assertEqual(m.pos(),(905,500))
        m.move(925,500)
        c.observe_pointer(.11)
        self.assertEqual(m.pos(),(941,500))
        for i in range(12,42):
            c.observe_pointer(i/100)
        self.assertEqual(m.pos(),(941,500))
        m.move(941,520)
        c.precision=True
        c.observe_pointer(.42)
        self.assertEqual(m.pos(),(941,510))

    def test_pointer_pause_resume_and_external_warp(self):
        from test_hugamus import Mouse
        m=Mouse()
        c=Controller(m,dict(defaults(),pointer_assist=True))
        c.observe_pointer(0)
        m.move(1450,900)
        c.observe_pointer(.01)
        self.assertEqual(m.pos(),(1450,900))
        c.paused=True
        m.move(1470,900)
        c.observe_pointer(.02)
        c.paused=False
        c.observe_pointer(.03)
        self.assertEqual(m.pos(),(1470,900))

    def test_pointer_assist_respects_desktop_edges(self):
        from test_hugamus import Mouse
        m=Mouse()
        m.move(1910,500)
        c=Controller(m,dict(defaults(),pointer_assist=True,travel_gain=260))
        c.observe_pointer(0)
        m.move(1919,500)
        c.observe_pointer(.008)
        self.assertEqual(m.pos(),(1919,500))
        m.move(1909,500)
        c.observe_pointer(.016)
        self.assertEqual(m.pos(),(1893,500))

    def test_pointer_assist_shortcuts_only_while_enabled(self):
        from test_hugamus import Mouse
        m=Mouse()
        c=Controller(m,defaults())
        c.keys(0,True)
        m.keys={119}
        c.keys(.01,True)
        self.assertFalse(c.precision)
        m.keys.clear()
        c.keys(.02,True)
        c.cfg['pointer_assist']=True
        m.keys={119}
        c.keys(.03,True)
        self.assertTrue(c.precision)
        m.keys={120}
        c.keys(.04,True)
        self.assertFalse(c.precision)
        self.assertTrue(c.paused)
        self.assertFalse(m.events)

    def test_pointer_does_not_fight_a_clipped_cursor(self):
        from test_hugamus import Mouse
        m=Mouse()
        c=Controller(m,dict(defaults(),pointer_assist=True))
        c.observe_pointer(0)
        m.move(920,500)
        original=m.move
        m.move=lambda x,y:original(min(x,925),y)
        c.observe_pointer(.01)
        self.assertEqual(m.pos(),(925,500))
        c.observe_pointer(.02)
        self.assertEqual(m.pos(),(925,500))

    def test_pointer_profile_migration_and_limits(self):
        import profiles
        self.assertFalse(profiles.clean({'classic':True})['pointer_assist'])
        cfg=profiles.clean(dict(pointer_assist=True,fine_gain=3,travel_gain=400,travel_speed=50))
        self.assertTrue(cfg['pointer_assist'])
        self.assertEqual((cfg['fine_gain'],cfg['travel_gain'],cfg['travel_speed']),(20,300,300))

    def test_pointer_assist_yields_to_newer_input(self):
        mouse=Mock(bounds=(0,0,1920,1080))
        mouse.pos.side_effect=[(200,100),(220,100),(230,100)]
        c=Controller(mouse,dict(defaults(),pointer_assist=True))
        c.observe_pointer(0)
        c.observe_pointer(.01)
        mouse.move.assert_not_called()

    def test_usb_switches_reach_click_controller_without_marker(self):
        from test_hugamus import Mouse
        from functools import reduce
        from operator import xor
        mouse=Mouse()
        c=Controller(mouse,defaults())
        for i,state in enumerate([3,2,3,1,3]):
            packet=bytearray([state,0,0,0,0,0,0,i,0,0,0,8])
            packet[2]=reduce(xor,packet[:8])^0xaa
            c.update(i*.01,*driver.decode(packet))
        self.assertEqual(mouse.events,[('left',True),('left',False),('right',True),('right',False)])

    def test_usb_switch_numbers_match_bridge_even_with_custom_actions(self):
        from test_hugamus import Mouse
        from functools import reduce
        from operator import xor
        mouse=Mouse()
        c=Controller(mouse,dict(defaults(),switch1='middle',switch2='right'))
        for i,(state,expected) in enumerate([(3,12),(2,4),(0,0),(1,8),(3,12)]):
            packet=bytearray([state,0,0,0,0,0,0,i,0,0,0,8])
            packet[2]=reduce(xor,packet[:8])^0xaa
            switches,points=driver.decode(packet)
            self.assertEqual(switches,expected)
            c.update(i*.01,switches,points)
        self.assertEqual(mouse.events,[('right',True),('middle',True),('right',False),('middle',False)])
