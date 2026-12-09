"""Bluetooth speakers and headphones through the server's own adapter. BlueZ and bluez-alsa run inside this container
(out_start.sh), the pairings are kept in /data/bluetooth. Paired audio devices are outputs; ffmpeg plays into
bluealsa's ALSA device. Pausing stops ffmpeg, resuming starts it again at the position. The device volume is bluealsa's
(0..127, passed to the speaker when it supports it).
Settings → Bluetooth: search for devices in pairing mode, pair, forget (/out/bt/*)."""
import asyncio, re
from aiohttp import web
import outputs as O

AUDIO_SINK = '0000110b-'
ADAPTER = {'ok': False}


async def sh(*args, timeout=30):
    """Runs a command; its output (stdout + stderr) as text, '' when it failed to start."""
    try:
        p = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    except OSError:
        return ''
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        out, _ = await p.communicate()
    return re.sub(r'\x1b\[[0-9;]*m|\r', '', out.decode('utf-8', 'replace'))


async def info(mac):
    txt = await sh('bluetoothctl', 'info', mac, timeout=8)
    d = {'mac': mac, 'name': mac, 'paired': False, 'connected': False, 'audio': False}
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith('Name:') or line.startswith('Alias:'):
            d['name'] = line.split(':', 1)[1].strip()
        elif line.startswith('Paired:'):
            d['paired'] = line.endswith('yes')
        elif line.startswith('Connected:'):
            d['connected'] = line.endswith('yes')
        elif line.startswith('Icon:') and line.split(':', 1)[1].strip().startswith('audio'):
            d['audio'] = True
        elif line.startswith('UUID:') and AUDIO_SINK in line.lower():
            d['audio'] = True
        elif line.startswith('Class:'):
            try:
                if (int(line.split()[1], 16) >> 8) & 0x1f == 4:      # the "audio/video" major class
                    d['audio'] = True
            except (IndexError, ValueError):
                pass
    return d


async def listed(which=()):
    txt = await sh('bluetoothctl', 'devices', *which, timeout=8)
    return re.findall(r'Device ([0-9A-F:]{17})', txt)


async def paired():
    return [d for d in [await info(m) for m in await listed(('Paired',))] if d['audio']]


class BT(O.PipeDevice):
    kind = 'bt'

    def __init__(self, mac, name):
        super().__init__('bt-' + mac.replace(':', '').lower(), name)
        self.mac = mac
        self.pcm = '/org/bluealsa/hci0/dev_%s/a2dpsrc/sink' % mac.replace(':', '_')

    def where(self):
        return self.mac

    async def ready(self):
        """Connects the device when needed and waits until bluealsa has its PCM."""
        if self.pcm in await sh('bluealsa-cli', 'list-pcms', timeout=5):
            return True
        await sh('bluetoothctl', 'connect', self.mac, timeout=20)
        for _ in range(20):
            if self.pcm in await sh('bluealsa-cli', 'list-pcms', timeout=5):
                return True
            await asyncio.sleep(0.5)
        return False

    async def run(self, t, at, gen):
        proc = None
        try:
            if not await self.ready():
                if gen == self.gen:
                    self.failed('Bluetooth: %s did not connect' % self.name, 'noconn')
                return
            await self._volume(self.vol)
            dev = 'bluealsa:DEV=%s,PROFILE=a2dp' % self.mac
            proc = self.proc = await asyncio.create_subprocess_exec(*O.ffmpeg_args(t, at, 'alsa', out=dev),
                                                                    stdout=asyncio.subprocess.DEVNULL,
                                                                    stderr=asyncio.subprocess.PIPE)
            O.LOOP.call_later(0.4, lambda: gen == self.gen and self.state == 'load' and self.playing(at))
            _, err = await proc.communicate()
            if gen != self.gen:
                return
            if proc.returncode == 0:
                self.finished(gen)
            else:
                self.failed('Bluetooth: ' + (err.decode('utf-8', 'replace').strip().splitlines() or ['playback stopped'])[-1])
        except asyncio.CancelledError:
            raise
        finally:
            if proc and proc.returncode is None:
                proc.kill()

    async def _volume(self, v):
        await sh('bluealsa-cli', 'volume', self.pcm, str(round(v * 127 / 100)), timeout=5)


async def refresh():
    """The paired audio devices are the outputs."""
    have = set()
    for d in await paired():
        did = 'bt-' + d['mac'].replace(':', '').lower()
        have.add(did)
        if did in O.DEVICES:
            O.DEVICES[did].name, O.DEVICES[did].alive = d['name'], True
        else:
            O.DEVICES[did] = BT(d['mac'], d['name'])
            O.log('bt: paired device', d['name'], d['mac'])
    for did, dv in list(O.DEVICES.items()):
        if dv.kind == 'bt' and did not in have:
            dv.alive = False
            if dv.state == 'stop':
                del O.DEVICES[did]


async def loop_refresh():
    while True:
        try:
            await refresh()
        except Exception as e:
            O.log('bt refresh:', e)
        await asyncio.sleep(30)


# ---------------------------------------------------------------- settings: search, pair, forget
async def h_list(req):
    return web.json_response({'adapter': ADAPTER['ok'], 'paired': await paired() if ADAPTER['ok'] else [], 'host': O.lan_ip()},
                             headers={'Cache-Control': 'no-store'})


async def h_scan(req):
    """Searches for 12 s; the audio devices found that are not paired yet."""
    if not ADAPTER['ok']:
        return web.json_response({'adapter': False, 'found': []})
    await sh('bluetoothctl', '--timeout', '12', 'scan', 'on', timeout=20)
    out = []
    for m in await listed():
        d = await info(m)
        if d['audio'] and not d['paired'] and d['name'] != m:
            out.append(d)
    return web.json_response({'adapter': True, 'found': out}, headers={'Cache-Control': 'no-store'})


def mac_of(f):
    m = (f.get('m') or '').upper()
    if not re.match(r'^([0-9A-F]{2}:){5}[0-9A-F]{2}$', m):
        raise web.HTTPBadRequest(text='bad address')
    return m


async def h_pair(req):
    m = mac_of(await req.post())
    txt = await sh('bluetoothctl', '--agent', 'NoInputNoOutput', '--timeout', '25', 'pair', m, timeout=35)
    ok = 'Pairing successful' in txt or 'AlreadyExists' in txt
    if ok:
        await sh('bluetoothctl', 'trust', m, timeout=8)
        await sh('bluetoothctl', 'connect', m, timeout=20)
        await refresh()
    return web.json_response({'ok': ok, 'msg': '' if ok else (txt.strip().splitlines() or ['failed'])[-1]})


async def h_forget(req):
    m = mac_of(await req.post())
    d = O.DEVICES.get('bt-' + m.replace(':', '').lower())
    if d:
        await d.cmd('stop', 0)
    await sh('bluetoothctl', 'remove', m, timeout=10)
    await refresh()
    return web.json_response({'ok': True})


def routes(app):
    app.router.add_get('/out/bt/list', h_list)
    app.router.add_get('/out/bt/scan', h_scan)
    app.router.add_post('/out/bt/pair', h_pair)
    app.router.add_post('/out/bt/forget', h_forget)


async def start():
    txt = await sh('bluetoothctl', 'show', timeout=8)
    ADAPTER['ok'] = 'Controller' in txt
    if ADAPTER['ok']:
        await sh('bluetoothctl', 'power', 'on', timeout=8)
        O.spawn(loop_refresh())
    else:
        O.log('bt: no adapter (or bluetoothd is not running)')
