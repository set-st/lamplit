"""Squeezebox players (Squeezelite, Squeezelite-ESP32, piCorePlayer…): a small SlimProto server of our own, like the
Logitech Media Server's, on port 3483. Players find it by a broadcast or are pointed at it (the server address in their
settings). Each track is sent as 16-bit FLAC by ffmpeg (/music/api/out/s/<id>?f=flac&ss=…, through nginx), so seeking starts a stream at the
position and small players (ESP32) never get 24-bit/96 kHz files. The next track is sent when the player has decoded
the current one (STMd), so songs follow without gaps.
The protocol: player -> server: 4-byte opcode, 4-byte length, payload; server -> player: 2-byte length, 4-byte opcode,
payload."""
import asyncio, socket, struct, time
import outputs as O

SLIM_PORT = 3483
READ_TIMEOUT = 60       # a player answers keepalive()'s status request every 5 s: this long silent, it is gone


def gain(v):
    """Volume 0..100 as a 16.16 gain (about -60 dB at 1)."""
    if v <= 0:
        return 0
    return int(65536 * 10 ** ((v - 100) * 0.6 / 20))


class Squeeze(O.Device):
    kind = 'squeeze'

    def __init__(self, mac, name, writer, model):
        super().__init__('sq-' + mac.replace(':', ''), name)
        self.mac, self.w, self.model = mac, writer, model
        self.queued = None          # (index, gen) sent ahead for gapless playback
        self.started = False        # the current stream started playing (STMs seen)
        self.base = 0.0             # where the current stream started in the track
        self.ip = ''
        self.named = False          # the player told its name (else AirPlay's name of the same device is taken)

    def where(self):
        return self.ip

    def model_name(self):
        return self.model

    def send(self, op, payload=b''):
        if self.w is None or self.w.is_closing():
            raise ConnectionError('the player is not connected')
        self.w.write(struct.pack('>H', len(payload) + 4) + op + payload)

    def strm(self, cmd, fmt=b'f', gain_=0, req=b'', autostart=b'1', threshold=255):
        hdr = (cmd + autostart + fmt + b'????' + bytes([threshold, 0, 0]) + b'0' + bytes([0, 0, 0]) +
               struct.pack('>IHI', gain_, O.HTTP_PORT, 0))     # server ip 0: the address of this connection (nginx)
        self.send(b'strm', hdr + req)

    def stream(self, t, at):
        if O.live(t):                             # a station: its MP3 stream
            self.strm(b's', b'm', 0, ('GET /music/radio/%s/stream?fmt=mp3%s HTTP/1.0\r\n\r\n'
                                      % (t['id'], '&b=%d' % self.br if self.br else '')).encode(),
                      threshold=24)         # it comes in real time: start after 24 KB (~1 s), not 255 KB
            return
        ss = '&ss=%.1f' % at if at > 0.5 else ''
        if self.br:                               # a chosen bitrate: MP3 (lighter for weak Wi-Fi / small players)
            q = '%s/s/%s?f=mp3&b=%d%s' % (O.PREFIX, t['id'], self.br, ss)
            self.strm(b's', b'm', 0, ('GET %s HTTP/1.0\r\n\r\n' % q).encode())
        else:                                     # FLAC 16-bit / 44.1 kHz, lossless
            q = '%s/s/%s?f=flac%s' % (O.PREFIX, t['id'], ss)
            self.strm(b's', b'f', 0, ('GET %s HTTP/1.0\r\n\r\n' % q).encode())

    async def _play(self, t, at, gen):
        self.queued, self.started, self.base = None, False, at
        self.strm(b'q')                                     # stop and flush what plays now
        self.send(b'audg', self.audg(self.vol))
        self.stream(t, at)

    async def _pause(self):
        self.strm(b'p')

    async def _resume(self):
        if not self.started:
            return False
        self.strm(b'u')
        return True

    async def _stop(self):
        self.queued = None
        try:
            self.strm(b'q')
        except ConnectionError:
            pass

    async def _volume(self, v):
        self.send(b'audg', self.audg(v))

    def audg(self, v):
        g = gain(v)
        old = int(v * 128 / 100)
        return struct.pack('>IIBBII', old, old, 1, 255, g, g)

    # what the player says
    def stat(self, p):
        ev = p[:4]
        if ev != b'STMt' and O.os.environ.get('SQ_DEBUG'):
            O.log('squeeze:', self.name, ev, p[51:53].hex() if len(p) >= 53 else '')
        elapsed_ms = struct.unpack('>I', p[43:47])[0] if len(p) >= 47 else 0
        if ev == b'STMs':                                   # a stream started playing
            if self.started and self.queued:                # the one sent ahead: the next song
                n, g = self.queued
                self.queued = None
                if g == self.gen:
                    self.pos, self.base, self.reported = n, 0.0, ''
            self.started = True
            self.playing(self.base)
        elif ev == b'STMd':                                 # the current one is decoded: send the next one now
            if self.queued is None and self.state in ('play', 'load'):
                n = self.next_index(True)
                if n is not None:
                    t = O.track(self.ids[n])
                    if t:
                        self.queued = (n, self.gen)
                        self.stream(t, 0)
        elif ev == b'STMu':                                 # played out (nothing more in the buffers)
            if self.state == 'play' and self.queued is None:
                n = self.next_index(True)
                if n is not None:                           # the decoder never said "done" (an error): go on
                    O.spawn(self.go(n))
                else:
                    self.state, self.off, self.pos = 'stop', 0.0, 0
        elif ev == b'STMp':
            self.sync(self.base + elapsed_ms / 1000, False)
        elif ev == b'STMr':
            self.sync(self.base + elapsed_ms / 1000, True)
        elif ev == b'STMn':
            self.failed('the player cannot play this format', 'format')
        elif ev == b'STMt' and self.state == 'play' and self.started and elapsed_ms:
            self.sync(self.base + elapsed_ms / 1000, True)


def default_name(mac, kv):
    """A player that does not tell its name (Squeezelite-ESP32 does not answer "setd 0"): the name it has in AirPlay
    (the same device, the same MAC), else its model and the end of the MAC."""
    ap = O.DEVICES.get('ap-' + mac.replace(':', ''))
    if ap:
        return ap.name
    return '%s %s' % (kv.get('ModelName') or 'Squeezelite', mac[-5:].replace(':', ''))



async def client(reader, writer):
    peer = writer.get_extra_info('peername')
    dev = None
    try:
        while True:
            head = await asyncio.wait_for(reader.readexactly(8), READ_TIMEOUT)
            op, n = head[:4], struct.unpack('>I', head[4:])[0]
            p = await asyncio.wait_for(reader.readexactly(n), READ_TIMEOUT) if n else b''
            if op == b'HELO':
                mac = ':'.join('%02x' % b for b in p[2:8])
                caps = p[36:].decode('latin-1', 'replace') if len(p) > 36 else ''
                kv = dict(x.split('=', 1) for x in caps.split(',') if '=' in x)
                did = 'sq-' + mac.replace(':', '')
                dev = O.DEVICES.get(did)
                name = kv.get('Name') or (dev.name if dev else default_name(mac, kv))
                if dev:
                    if dev.w is not None and dev.w is not writer:     # the old connection (dead or not) is closed
                        dev.w.close()
                    dev.w, dev.alive, dev.started, dev.queued = writer, True, False, None
                    if dev.state in ('play', 'load'):           # it reconnected while playing: carry on from where it was
                        O.spawn(dev.go(dev.pos, dev.at()))
                else:
                    dev = O.DEVICES[did] = Squeeze(mac, name, writer, kv.get('ModelName') or kv.get('Model') or '')
                dev.ip = peer[0]
                O.log('squeeze: connected', name, mac, peer[0], caps[:160])
                dev.send(b'aude', b'\x01\x01')
                dev.send(b'audg', dev.audg(dev.vol))
                dev.send(b'setd', b'\x00')                  # ask the player for its name
            elif dev is None:
                continue
            elif op == b'STAT':
                dev.stat(p)
            elif op == b'SETD' and p[:1] == b'\x00' and len(p) > 1:
                nm = p[1:].split(b'\x00')[0].decode('utf-8', 'replace').strip()
                if nm:
                    dev.name, dev.named = nm, True
            elif op in (b'DSCO', b'RESP') and O.os.environ.get('SQ_DEBUG'):
                O.log('squeeze:', op, p[:120])
            elif op == b'BYE!':
                break
    except asyncio.TimeoutError:
        O.log('squeeze: no word for %d s from' % READ_TIMEOUT, dev.name if dev else peer)
    except (asyncio.IncompleteReadError, ConnectionError, OSError):
        pass
    finally:
        if dev and dev.w is writer:
            dev.alive, dev.w = False, None
            O.log('squeeze: disconnected', dev.name)
        writer.close()


async def keepalive():
    """Every 5 s: a status request (keeps the connection, brings the elapsed time)."""
    while True:
        await asyncio.sleep(5)
        for d in list(O.DEVICES.values()):
            if isinstance(d, Squeeze) and d.w is not None:
                try:
                    d.strm(b't', gain_=int(time.monotonic() * 1000) & 0xffffffff)
                except ConnectionError:
                    pass


class Discovery(asyncio.DatagramProtocol):
    """Answers the players' broadcast ("e" + wanted fields) with our name: they then connect to this address."""

    def connection_made(self, tr):
        self.tr = tr

    def datagram_received(self, data, addr):
        if data[:1] == b'e':
            name = socket.gethostname().encode()[:60]
            self.tr.sendto(b'E' + b'NAME' + bytes([len(name)]) + name + b'VERS' + b'\x058.5.0', addr)
        elif data[:1] == b'd':                              # the old SqueezeBox discovery
            self.tr.sendto(b'D' + socket.gethostname().encode()[:16].ljust(17, b'\x00'), addr)


async def start():
    await asyncio.start_server(client, '0.0.0.0', SLIM_PORT)
    await O.LOOP.create_datagram_endpoint(Discovery, local_addr=('0.0.0.0', SLIM_PORT), allow_broadcast=True)
    O.spawn(keepalive())
