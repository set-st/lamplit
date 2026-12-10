"""Google Cast outputs (Chromecast, Android TV / Google TV, Cast speakers and speaker groups) through pychromecast.
The default media receiver fetches the file from us itself (with ranges, so it seeks on its own); formats Cast cannot
play (ALAC, WMA, APE…) are sent as ffmpeg's mp3, and seeking in those starts the stream again at the position.
pychromecast works in its own threads; everything it reports is handed to the asyncio loop."""
import asyncio, os, threading
import pychromecast
from pychromecast.discovery import CastBrowser, SimpleCastListener
import zeroconf
import outputs as O

ZC = None
BROWSER = None
CTYPE = {'.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.m4a': 'audio/mp4', '.mp4': 'audio/mp4', '.aac': 'audio/aac',
         '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.opus': 'audio/ogg', '.wav': 'audio/wav'}


def zc():
    global ZC
    if ZC is None:
        ZC = zeroconf.Zeroconf()
    return ZC


class Cast(O.Device):
    kind = 'cast'

    def __init__(self, info):
        super().__init__('cc-' + str(info.uuid), info.friendly_name)
        self.info = info
        self.cc = None
        self.base = 0.0          # where an ffmpeg stream started (its own clock starts at 0)
        self.url = ''
        self.piped = False
        self.mine = False        # the media on the device is ours (not something someone else cast)
        self.clock = threading.Lock()

    def where(self):
        return self.info.host

    def model_name(self):
        return self.info.model_name or ''

    # -- the connection (blocking: in a thread)
    def connect(self):
        with self.clock:
            if self.cc is not None and self.cc.socket_client.is_connected:
                return self.cc
            old, self.cc = self.cc, None
            if old is not None:                 # its threads and socket go (else every reconnect leaves one running)
                self.drop(old)
            cc = pychromecast.get_chromecast_from_cast_info(self.info, zc())
            cc.wait(timeout=15)                 # returns after the timeout without raising
            if not cc.socket_client.is_connected:
                self.drop(cc)
                raise ConnectionError('Cast: %s did not answer' % self.name)
            cc.media_controller.register_status_listener(self)
            cc.register_status_listener(self)
            self.cc = cc
            return cc

    def drop(self, cc):
        try:
            cc.disconnect(timeout=5)
        except Exception as e:
            O.log(self.name, 'cast: disconnect failed:', repr(e))

    # pychromecast listeners (its threads)
    def new_media_status(self, st):
        O.LOOP.call_soon_threadsafe(self.on_media, st)

    def load_media_failed(self, item, code):
        O.LOOP.call_soon_threadsafe(self.failed, 'Cast: load failed (%s)' % code, 'format')

    def new_cast_status(self, st):
        if st is not None and st.volume_level is not None:
            v = round(st.volume_level * 100)
            O.LOOP.call_soon_threadsafe(setattr, self, 'vol', v)

    def on_media(self, st):
        if not self.mine or not self.url or (st.content_id and st.content_id != self.url):
            return
        ps = st.player_state
        if ps == 'PLAYING':
            self.sync(self.base + (st.adjusted_current_time or 0), True)
        elif ps == 'PAUSED':
            self.sync(self.base + (st.adjusted_current_time or 0), False)
        elif ps == 'IDLE':
            if st.idle_reason == 'FINISHED' and self.state in ('play', 'load'):
                self.finished(self.gen)
            elif st.idle_reason == 'ERROR':
                self.failed('Cast: the device could not play the file', 'format')
            elif st.idle_reason == 'CANCELLED' and self.state == 'play':
                self.off, self.state = self.at(), 'stop'       # stopped on the TV itself

    # -- the driver
    async def _play(self, t, at, gen):
        host = O.lan_ip(self.info.host)
        ext = os.path.splitext(t['path'])[1].lower()
        self.piped = ext not in CTYPE or t['codec'] == 'alac' or self.br > 0      # a chosen bitrate: MP3 made by ffmpeg
        stype = 'BUFFERED'
        if O.live(t):                             # a station: its MP3 stream, live
            self.url, self.base, ctype, start, stype, self.piped = O.live_url(t, host, self.br), 0.0, 'audio/mpeg', 0, 'LIVE', False
        elif self.piped:
            self.url = '%s/s/%s?f=mp3%s%s' % (O.base_url(host), t['id'], '&b=%d' % self.br if self.br else '', '&ss=%d' % at if at else '')
            self.base, ctype, start = float(int(at)), 'audio/mpeg', 0
        else:
            self.url = '%s/s/%s' % (O.base_url(host), t['id'])
            self.base, ctype, start = 0.0, CTYPE[ext], at
        thumb = O.cover_url(t, host)
        meta = {'metadataType': 3, 'title': t['title'], 'artist': t['artist'], 'albumName': O.lib.clean_album(t['album']),
                'images': [{'url': thumb}] if thumb else []}
        self.mine = True

        def run():
            cc = self.connect()          # the volume stays the device's own (it is the TV's / speaker's volume)
            cc.media_controller.play_media(self.url, ctype, title=t['title'], thumb=thumb or None, current_time=start,
                                           metadata=meta, stream_type=stype)
        await asyncio.to_thread(run)

    async def _pause(self):
        if self.cc:
            await asyncio.to_thread(self.cc.media_controller.pause)

    async def _resume(self):
        if not self.cc or not self.mine:
            return False
        await asyncio.to_thread(self.cc.media_controller.play)
        return True

    async def _seek(self, at):
        if self.piped or not self.cc or O.live(self.cur()):
            return False
        await asyncio.to_thread(self.cc.media_controller.seek, at)
        return True

    async def _stop(self):
        self.mine = False
        if self.cc:
            await asyncio.to_thread(self.cc.quit_app)

    async def _volume(self, v):
        def run():
            self.connect().set_volume(v / 100)
        await asyncio.to_thread(run)


def _add(uuid, service=None):
    info = BROWSER.devices.get(uuid)
    if not info:
        return
    did = 'cc-' + str(uuid)
    d = O.DEVICES.get(did)
    if d:
        d.info, d.name, d.alive = info, info.friendly_name, True
    else:
        O.DEVICES[did] = Cast(info)
        O.log('cast: found', info.friendly_name, info.model_name, info.host)


def _remove(uuid, service, info):
    d = O.DEVICES.get('cc-' + str(uuid))
    if d:
        d.alive = False


async def start():
    global BROWSER
    loop = O.LOOP

    def add(uuid, service):
        loop.call_soon_threadsafe(_add, uuid, service)

    def remove(uuid, service, info):
        loop.call_soon_threadsafe(_remove, uuid, service, info)
    BROWSER = CastBrowser(SimpleCastListener(add, remove, add), zc())
    BROWSER.start_discovery()
