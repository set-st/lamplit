"""AirPlay outputs (Mac, Apple TV, HomePod, AirPlay speakers, Squeezelite-ESP32 in AirPlay mode) through pyatv:
found by mDNS (_raop._tcp), ffmpeg decodes the track from the position into WAV, pyatv streams it (RAOP).
Pausing stops the stream; resuming starts it again at the position. A Mac takes it only when System Settings →
General → AirDrop & Handoff → "Allow AirPlay for" is "Anyone on the same network" (or "Everyone")."""
import asyncio, logging, os, time
import pyatv
from pyatv import conf
from pyatv.storage.memory_storage import MemoryStorage
from pyatv.const import Protocol
from pyatv.interface import MediaMetadata
from zeroconf import ServiceBrowser
import outputs as O
import out_cast

from pyatv.support import rtsp as _rtsp
from pyatv.exceptions import ProtocolError as _ProtocolError

_info = _rtsp.RtspSession.info


async def _safe_info(self):
    """Older receivers (AirPlay 1: Squeezelite-ESP32, shairport) answer /info with something else than a binary
    plist and pyatv gives up; treat that as "no /info", as pyatv does when /info is not supported at all. Other
    failures (the connection) stay failures."""
    try:
        return await _info(self)
    except (ValueError, _ProtocolError) as e:        # plistlib's InvalidFileException is a ValueError
        logging.getLogger(__name__).debug('airplay: /info is not a plist (%r), taken as none', e)
        return {}
    except Exception as e:
        logging.getLogger(__name__).debug('airplay: /info failed: %r', e)
        raise
_rtsp.RtspSession.info = _safe_info


def _lenient_int(x=0, *a):
    """The same receivers send a non-numeric RTSP session id ("DEADBEEF"); pyatv only sends it back, so keep it as is."""
    try:
        return int(x, *a)
    except (TypeError, ValueError):
        return x
from pyatv.protocols.raop.protocols import airplayv1 as _ap1
_ap1.int = _lenient_int

LATENCY = 2.0        # the receiver's buffer: the sound starts about this much after the first packets
# The receiver sends timing and resend requests back to us over UDP: fixed ports (a pair per device, from 6000) so the
# firewall can let them in (ufw allow from <LAN> to any port 6000:6031 proto udp).
UDP_BASE = int(os.environ.get('AIRPLAY_UDP_BASE', '6000'))
_ports = {}


class AirPlay(O.PipeDevice):
    kind = 'airplay'

    def __init__(self, did, name, addr, port, props, sname):
        super().__init__(did, name)
        self.addr, self.port, self.props, self.sname = addr, port, props, sname
        self.atv = None

    def where(self):
        return self.addr

    def model_name(self):
        return self.props.get('am', '')

    async def connect(self):
        if self.atv is None:
            dev = conf.AppleTV(self.addr, self.name)
            dev.add_service(conf.ManualService(self.sname, Protocol.RAOP, self.port, self.props))
            storage = MemoryStorage()
            st = await storage.get_settings(dev)
            k = _ports.setdefault(self.id, len(_ports) % 16)
            st.protocols.raop.timing_port, st.protocols.raop.control_port = UDP_BASE + 2 * k, UDP_BASE + 2 * k + 1
            self.atv = await pyatv.connect(dev, O.LOOP, storage=storage)
        return self.atv

    def drop(self):
        if self.atv:
            try:
                self.atv.close()
            except Exception:
                pass
        self.atv = None

    async def halt(self):
        if self.atv and self.task and not self.task.done():
            try:
                await asyncio.wait_for(self.atv.remote_control.stop(), 3)
            except Exception:
                pass
        await super().halt()

    async def run(self, t, at, gen):
        proc = None
        tmp = None
        try:
            atv = await self.connect()
            await atv.audio.set_volume(self.vol)
            # pyatv cannot read a piped stream (its tag reader and decoder need a seekable file): ffmpeg writes the song
            # from the position into a temporary WAV first (a few seconds), pyatv plays that file
            if O.live(t):                         # a station: pyatv reads its MP3 stream by the URL itself
                source = t['src']
            else:
                tmp = source = '/tmp/%s-%d.wav' % (self.id, gen)
                args = O.ffmpeg_args(t, at, 'wav', out=tmp)
                args.insert(1, '-y')
                proc = self.proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.DEVNULL,
                                                                        stderr=asyncio.subprocess.PIPE)
                _, err = await proc.communicate()
                if proc.returncode != 0:
                    raise RuntimeError('ffmpeg: ' + (err.decode('utf-8', 'replace').strip().splitlines() or ['failed'])[-1])
            if gen != self.gen:
                return
            art = None
            cf = O.cover_file(t)
            if cf:
                with open(cf, 'rb') as f:
                    art = f.read()
            meta = MediaMetadata(title=t['title'], artist=t['artist'], album=O.lib.clean_album(t['album'] or ''), artwork=art,
                                 duration=float(t['dur'] or 0) or None)
            O.LOOP.call_later(LATENCY, lambda: gen == self.gen and self.state == 'load' and self.playing(at))
            await atv.stream.stream_file(source, metadata=meta)
            if gen == self.gen:
                self.finished(gen)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.drop()
            if gen == self.gen:
                msg = str(e) or e.__class__.__name__
                self.failed('AirPlay: ' + msg, 'refused' if 'authenticat' in msg.lower() else 'error')
        finally:
            if proc and proc.returncode is None:
                proc.kill()
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    async def _volume(self, v):
        if self.atv:
            await self.atv.audio.set_volume(v)


class Listener:
    def add_service(self, z, typ, name):
        info = z.get_service_info(typ, name, 3000)
        if not info or not info.parsed_addresses():
            return
        props = {k.decode(): (v.decode('utf-8', 'replace') if v else '') for k, v in info.properties.items()}
        sid, _, label = name.split('._raop')[0].partition('@')
        addr = next((a for a in info.parsed_addresses() if ':' not in a), info.parsed_addresses()[0])
        O.LOOP.call_soon_threadsafe(_add, 'ap-' + sid.lower(), label or sid, addr, info.port, props, sid)

    update_service = add_service

    def remove_service(self, z, typ, name):
        sid = name.split('._raop')[0].partition('@')[0]
        O.LOOP.call_soon_threadsafe(_gone, 'ap-' + sid.lower())


def _add(did, label, addr, port, props, sid):
    d = O.DEVICES.get(did)
    if d:
        if (d.addr, d.port) != (addr, port):
            d.drop()
        d.addr, d.port, d.props, d.alive = addr, port, props, True
    else:
        O.DEVICES[did] = AirPlay(did, label, addr, port, props, sid)
        O.log('airplay: found', label, props.get('am', ''), addr)
    sq = O.DEVICES.get('sq-' + sid.lower())          # a Squeezelite-ESP32 is both: give its Squeezebox side this name
    if sq is not None and not getattr(sq, 'named', True):
        sq.name = label


def _gone(did):
    d = O.DEVICES.get(did)
    if d:
        d.alive = False


async def start():
    for f in os.listdir('/tmp'):              # songs left by a previous run
        if f.startswith('ap-') and f.endswith('.wav'):
            try:
                os.unlink(os.path.join('/tmp', f))
            except OSError:
                pass
    ServiceBrowser(out_cast.zc(), '_raop._tcp.local.', Listener())
