"""AirPlay outputs (Mac, Apple TV, HomePod, AirPlay speakers, Squeezelite-ESP32 in AirPlay mode) through pyatv:
found by mDNS (_raop._tcp), ffmpeg decodes the track from the position into WAV, pyatv streams it (RAOP).
Pausing stops the stream; resuming starts it again at the position. A Mac takes it only when System Settings →
General → AirDrop & Handoff → "Allow AirPlay for" is "Anyone on the same network" (or "Everyone")."""
import asyncio, os, time
import pyatv
from pyatv import conf
from pyatv.storage.memory_storage import MemoryStorage
from pyatv.const import Protocol
from pyatv.interface import MediaMetadata
from zeroconf import ServiceBrowser
import outputs as O
import out_cast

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
        try:
            atv = await self.connect()
            await atv.audio.set_volume(self.vol)
            proc = self.proc = await asyncio.create_subprocess_exec(*O.ffmpeg_args(t, at, 'wav'), stdout=asyncio.subprocess.PIPE,
                                                                    stderr=asyncio.subprocess.DEVNULL)
            art = None
            cf = O.cover_file(t)
            if cf:
                with open(cf, 'rb') as f:
                    art = f.read()
            meta = MediaMetadata(title=t['title'], artist=t['artist'], album=O.lib.clean_album(t['album']), artwork=art,
                                 duration=float(t['dur'] or 0) or None)
            O.LOOP.call_later(LATENCY, lambda: gen == self.gen and self.state == 'load' and self.playing(at))
            await atv.stream.stream_file(proc.stdout, metadata=meta)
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
    ServiceBrowser(out_cast.zc(), '_raop._tcp.local.', Listener())
