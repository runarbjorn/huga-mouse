from language import tr
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET
from motion import defaults, ACTIONS

BASE = (Path(os.environ['LOCALAPPDATA'])/'HugaMus' if os.name == 'nt'
        else Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'hugamus')
FILE = BASE/'profiles.json'


def import_xml(path):
    cfg = defaults()
    root = ET.parse(path).getroot()
    if root.tag != 'SmartNavSettings':
        raise ValueError(tr('Select a SmartNAV settings file'))
    cfg['classic'] = True
    fields = dict(xSpeed='speed_x', ySpeed='speed_y',linkXY='linked',xSmoothing='smooth',
                  invertX='invert_x',invertY='invert_y', CameraLEDs='ir',CameraThreshold='threshold',
                  mouseOverrideDelay='override',keyboardOverrideDelay='typing',clickOnRelease='release_click',
                  keyActivated='key_move',startAtCenter='start_center',doublClickAssist='assist',
                  useGravity='gravity',SnapTime='snap',StickTime='stick',minimizeToTray='tray')
    for field,key in fields.items():
        value = root.findtext('.//'+field)
        if value is not None:
            cfg[key] = type(cfg[key])(int(value))
    cfg['absolute'] = root.findtext('.//motionMode')=='absolute'
    cfg['rotation'] = {'ninety':90,'oneEighty':180,'twoSeventy':270}.get(root.findtext('.//rotationAngle'),0)
    for key in root.findall('.//Key'):
        number = int(key.text)
        if 0 <= number <= 6:
            i = [4,5,6,1,2,0,3][number]
            cfg['hotkeys'][i] = int(key.get('virtualKeyCode')) if key.get('enabled')=='1' else 0
            cfg['sticky'][i] = key.get('sticky')=='1'
    for switch in root.findall('.//Switch'):
        n = '1' if switch.get('number')=='one' else '2'
        cfg['sticky'+n] = switch.get('sticky')=='1'
        cfg['switch'+n] = {0:'left',1:'right',2:'middle',3:'center',4:'scroll',5:'pause',6:'precision'}.get(int(switch.get('hotKey')),'none')
    return clean(cfg)


def clean(values):
    cfg = defaults()
    for k,v in cfg.items():
        new = values.get(k,v)
        if type(new) is type(v):
            if isinstance(new,list) and (len(new)!=len(v) or not all(type(i)==type(v[0]) and 0<=i<256 for i in new)):
                continue
            if isinstance(new,str) and new not in ACTIONS:
                continue
            if type(new) is int and not 0<=new<=10000:
                continue
            cfg[k] = new
    for key, lo,hi in [('press_ms',0,500),('drag_px',0,30),('after_ms',0,500),
                       ('fine_gain',20,100),('travel_gain',100,300),('travel_speed',300,2400),
                       ('speed_x',1,80),('speed_y',1,80),('delay',350,4000),('radius',2,80),
                       ('threshold',30,253),('rotation',0,270),('smooth',0,300)]:
        cfg[key] = max(lo,min(hi,cfg[key]))
    if cfg['classic']:
        cfg['speed_x'] = min(20,cfg['speed_x'])
        cfg['speed_y'] = min(20,cfg['speed_y'])
        cfg['smooth'] = max(10,min(120,cfg['smooth']))
    return cfg


def read():
    try:
        obj = json.loads(FILE.read_text(encoding='utf-8'))
        profiles = {k:clean(v) for k,v in obj['profiles'].items()}
        if obj['current'] in profiles:
            return obj['current'], profiles
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        pass
    initial = dict(defaults(),classic=True)
    if os.name=='nt':
        try:
            initial = import_xml(Path(os.environ.get('ProgramFiles(x86)',os.environ['ProgramFiles']))/'NaturalPoint/SmartNav/Profiles/Default.xml')
        except (OSError,ET.ParseError,ValueError):
            pass
    return tr('My mouse'), {tr('My mouse'):initial}


def save(name,profiles):
    BASE.mkdir(parents=True,exist_ok=True)
    tmp = FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(current=name, profiles=profiles),ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(FILE)
