"""Seasonal look of the search field: a background for the season (winter, spring, summer, autumn) and for the big
international holidays around their dates (New Year and Christmas, Valentine's Day, Women's Day, Easter, Halloween,
April Fools' Day), Ukrainian state holidays, and a profile's birthday. Pictures are small SVG tiles in the CSS
(nothing is loaded); some of them slowly move, and stop while the field has the focus."""
import datetime, urllib.parse

THEMES = ('newyear', 'valentine', 'women', 'easter', 'fools', 'halloween', 'ukraine', 'bday', 'winter', 'spring', 'summer', 'autumn')


def _easter(y, julian=False):
    """Easter Sunday: Gregorian (Western), or Julian (Orthodox) moved to the Gregorian calendar."""
    if julian:
        a, b, c = y % 4, y % 7, y % 19
        d = (19 * c + 15) % 30
        e = (2 * a + 4 * b - d + 34) % 7
        m, dd = divmod(d + e + 114, 31)
        return datetime.date(y, m, dd + 1) + datetime.timedelta(days=(y // 100 - y // 400 - 2))
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mo = (h + l - 7 * m + 114) // 31
    return datetime.date(y, mo, (h + l - 7 * m + 114) % 31 + 1)


def current(day=None, bday=''):
    """The theme for a date: the profile's birthday ('MM-DD'), a holiday around its date, else the season. Easter moves
    every year: it is computed (both the Western and the Orthodox one); the other holidays have fixed dates."""
    t = day or datetime.date.today()
    md = (t.month, t.day)
    if bday and bday == '%02d-%02d' % md:
        return 'bday'
    if md in ((6, 28), (8, 23), (8, 24), (10, 1)):      # Constitution, Flag, Independence, Defenders days of Ukraine
        return 'ukraine'
    if md >= (12, 20) or md <= (1, 8):
        return 'newyear'
    if (2, 10) <= md <= (2, 14):
        return 'valentine'
    if (3, 5) <= md <= (3, 8):
        return 'women'
    if md == (4, 1):
        return 'fools'
    for e in (_easter(t.year), _easter(t.year, True)):
        if -6 <= (t - e).days <= 1:
            return 'easter'
    if (10, 24) <= md <= (10, 31):
        return 'halloween'
    return {12: 'winter', 1: 'winter', 2: 'winter', 3: 'spring', 4: 'spring', 5: 'spring',
            6: 'summer', 7: 'summer', 8: 'summer'}.get(t.month, 'autumn')


def _svg(w, h, body):
    s = "<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d'>%s</svg>" % (w, h, body)
    return 'url("data:image/svg+xml,%s")' % urllib.parse.quote(s, safe=" ='/:,.-()")


def _flake(x, y, r, o):
    return ("<g transform='translate(%s %s)' stroke='#fff' stroke-width='.8' opacity='%s' stroke-linecap='round'>"
            "<path d='M0 -%s V%s M-%s -%s L%s %s M-%s %s L%s -%s'/></g>") % (
        x, y, o, r, r, r * .87, r / 2, r * .87, r / 2, r * .87, r / 2, r * .87, r / 2)


def _dots(lst, color='#fff'):
    return ''.join("<circle cx='%s' cy='%s' r='%s' fill='%s' opacity='%s'/>" % (x, y, r, color, o) for x, y, r, o in lst)


SNOW = _svg(64, 40, _dots([(6, 8, 1.5, .75), (22, 21, 1.1, .55), (40, 5, 1.3, .65), (31, 34, 1.6, .7), (12, 30, 1, .5), (55, 25, 1.2, .55),
                           (50, 13, .9, .45)]) + _flake(46, 31, 3.2, .7) + _flake(17, 13, 2.6, .55))
LIGHTS = _svg(112, 12, "<path d='M0 2 Q14 8 28 2 T56 2 T84 2 T112 2' stroke='#556' stroke-width='1' fill='none'/>" + ''.join(
    "<rect x='%s' y='4.4' width='2.4' height='2' fill='#333'/><ellipse cx='%s' cy='8.6' rx='2.4' ry='3.2' fill='%s'/>" % (x - 1.2, x, c)
    for x, c in ((14, '#ff4d4d'), (42, '#ffd24d'), (70, '#4dff88'), (98, '#4db8ff'))))


def _leaf(x, y, a, c):
    return ("<g transform='translate(%s %s) rotate(%s)'><path d='M0 -5.5C4 -3.5 4.5 1 0 5.5C-4.5 1 -4 -3.5 0 -5.5Z' fill='%s' opacity='.8'/>"
            "<path d='M0 -4V7' stroke='#3a1d08' stroke-width='.6'/></g>") % (x, y, a, c)


LEAVES = _svg(80, 40, _leaf(10, 10, 30, '#e8742a') + _leaf(38, 28, -40, '#d4452b') + _leaf(62, 9, 75, '#e9b13a') + _leaf(70, 32, 150, '#b8562a'))


def _blossom(x, y, c, s=1.0):
    p = ''.join("<circle cx='%.1f' cy='%.1f' r='%.1f' fill='%s'/>" % (x + 2.2 * s * dx, y + 2.2 * s * dy, 1.7 * s, c)
                for dx, dy in ((0, -1), (.95, -.31), (.59, .81), (-.59, .81), (-.95, -.31)))
    return "<g opacity='.8'>%s<circle cx='%s' cy='%s' r='%.1f' fill='#ffe066'/></g>" % (p, x, y, 1.1 * s)


BLOSSOMS = _svg(80, 40, _blossom(10, 11, '#ffc2d6') + _blossom(44, 29, '#ffffff', .85) + _blossom(66, 10, '#ff9ec0', .9) +
                _dots([(28, 8, 1, .6), (58, 33, 1, .5)], '#ffd6e5'))


def _star(x, y, r, c):
    return "<path transform='translate(%s %s) scale(%s)' d='M0 -3L.7 -.7 3 0 .7 .7 0 3 -.7 .7 -3 0 -.7 -.7Z' fill='%s' opacity='.85'/>" % (x, y, r, c)


GLINTS = _svg(90, 40, _star(12, 10, 1.1, '#ffe08a') + _star(52, 22, .8, '#fff3c4') + _star(78, 8, 1, '#ffd166') + _star(33, 30, .7, '#fff3c4'))
WAVES = _svg(40, 10, "<path d='M0 6 Q10 1 20 6 T40 6 V10 H0Z' fill='#2bb3c0' opacity='.45'/>")


def _bat(x, y, s):
    return ("<path transform='translate(%s %s) scale(%s)' fill='#c4b0e8' opacity='.75' d='M0 0C-1.5 -2 -5 -3 -8 -1C-6.5 -1 -5.5 0 -5.5 1.4"
            "C-4.5 .4 -3 .4 -2.2 1.4C-1.6 .6 -.8 .4 0 1.6C.8 .4 1.6 .6 2.2 1.4C3 .4 4.5 .4 5.5 1.4C5.5 0 6.5 -1 8 -1C5 -3 1.5 -2 0 0Z'/>") % (x, y, s)


def _pumpkin(x, y):
    return ("<g transform='translate(%s %s)' opacity='.9'><ellipse rx='4.2' ry='3.4' fill='#f07b16'/><ellipse rx='1.8' ry='3.4' fill='#d9650c'/>"
            "<path d='M0 -3.2 L.8 -5' stroke='#4a7a2a' stroke-width='1.2'/></g>") % (x, y)


BATS = _svg(120, 40, _bat(18, 11, 1) + _bat(70, 25, .75) + _bat(100, 9, .6) + _dots([(48, 6, .8, .7), (90, 32, .7, .6)], '#ffcf7a'))
PUMPKINS = _svg(150, 34, _pumpkin(40, 29) + _pumpkin(118, 30))


def _heart(x, y, s, c):
    return "<path transform='translate(%s %s) scale(%s)' d='M0 4C-7 -1 -4 -7 0 -3C4 -7 7 -1 0 4Z' fill='%s' opacity='.8'/>" % (x, y, s, c)


HEARTS = _svg(72, 40, _heart(12, 12, .8, '#ff4d6d') + _heart(42, 30, .6, '#ff8fa3') + _heart(60, 10, .5, '#ffb3c1') + _heart(26, 33, .4, '#ff4d6d'))


def _tulip(x, y, c):
    return ("<g transform='translate(%s %s)' opacity='.85'><path d='M0 0V9' stroke='#5cae4a' stroke-width='1'/>"
            "<path d='M0 6C2 4 3.5 4 4 3' stroke='#5cae4a' stroke-width='1' fill='none'/>"
            "<path d='M-3 -3C-3 2 3 2 3 -3L1.5 -1 0 -4 -1.5 -1Z' fill='%s'/></g>") % (x, y, c)


FLOWERS = _svg(84, 40, _tulip(12, 14, '#ff5a7a') + _tulip(50, 24, '#ff9f43') +
               _dots([(70, 10, 1.3, .9), (72.5, 8, 1.1, .9), (73, 11.5, 1.2, .9), (75.5, 9.5, 1, .9), (31, 30, 1.2, .85), (33.5, 28.5, 1, .85),
                      (33, 32, 1.1, .85)], '#ffd93b'))


def _egg(x, y, c, a):
    return ("<g transform='translate(%s %s) rotate(%s)' opacity='.85'><ellipse rx='3.3' ry='4.3' fill='%s'/>"
            "<path d='M-3.2 -.5 Q0 1.2 3.2 -.5' stroke='#fff' stroke-width='.8' fill='none'/>"
            "<path d='M-2.9 1.8 Q0 3.4 2.9 1.8' stroke='#fff' stroke-width='.6' fill='none' opacity='.7'/></g>") % (x, y, a, c)


EGGS = _svg(96, 40, _egg(14, 12, '#f28fb6', -15) + _egg(46, 28, '#8fc9f2', 10) + _egg(76, 11, '#f2d38f', 20) +
            _dots([(30, 7, 1, .6), (64, 33, 1, .6)], '#c8f29f'))
def _ear(x, y, a):
    g = ''.join("<ellipse cx='%.1f' cy='%.1f' rx='1.1' ry='2' fill='#ffd33d' transform='rotate(%d %.1f %.1f)'/>" % (x + dx, y + dy, r, x + dx, y + dy)
                for dx, dy, r in ((-1.2, -4, -25), (1.2, -4, 25), (-1.2, -1.2, -25), (1.2, -1.2, 25), (-1.2, 1.6, -25), (1.2, 1.6, 25), (0, -6.5, 0)))
    return "<g transform='rotate(%s %s %s)' opacity='.85'><path d='M%s %sV%s' stroke='#e0b52c' stroke-width='.7'/>%s</g>" % (a, x, y, x, y - 4, y + 8, g)


WHEAT = _svg(84, 40, _ear(12, 14, -12) + _ear(48, 24, 10) + _dots([(30, 8, 1.2, .8), (70, 30, 1.2, .8), (74, 10, .9, .7)], '#6db3ff'))


def _balloon(x, y, c):
    return ("<g opacity='.85'><path d='M%s %s q-2 4 1 8' stroke='#ddd' stroke-width='.5' fill='none'/>"
            "<ellipse cx='%s' cy='%s' rx='3.6' ry='4.6' fill='%s'/><ellipse cx='%.1f' cy='%.1f' rx='1' ry='1.5' fill='#fff' opacity='.5'/></g>") % (
        x, y + 4.6, x, y, c, x - 1.3, y - 1.6)


BALLOONS = _svg(96, 46, _balloon(12, 10, '#ff5a7a') + _balloon(44, 28, '#ffd23f') + _balloon(76, 12, '#4dc3ff') +
                _dots([(28, 6, .9, .8), (62, 38, .9, .8)], '#fff'))
CONFETTI = _svg(70, 40, ''.join("<rect x='%s' y='%s' width='3' height='1.6' fill='%s' transform='rotate(%s %s %s)' opacity='.8'/>" % (x, y, c, a, x, y)
                                for x, y, c, a in ((8, 8, '#ff5a5a', 30), (24, 26, '#ffd23f', -20), (44, 10, '#3fd2ff', 60), (60, 30, '#8aff5a', -45),
                                                   (34, 36, '#ff7ad9', 10), (54, 18, '#fff', 80))))

# theme: (gradient from, to, [(image, tile w, tile h, repeat, position, moves by (x, y) per loop)], seconds per loop, accent)
T = {
    'winter': ('#0f2034', '#1e3a58', [(SNOW, 64, 40, 'repeat', '0 0', (0, 40))], 9, None),
    'newyear': ('#0c2b20', '#16304d', [(SNOW, 64, 40, 'repeat', '0 0', (0, 40))], 9, 'lights'),
    'spring': ('#13281c', '#2c1f30', [(BLOSSOMS, 80, 40, 'repeat', '0 0', (80, 40))], 26, None),
    'summer': ('#0d3040', '#3b2c12', [(GLINTS, 90, 40, 'repeat', '0 0', (0, 0)), (WAVES, 40, 10, 'repeat-x', '0 100%', (40, 0))], 5, None),
    'autumn': ('#2b1708', '#3b210d', [(LEAVES, 80, 40, 'repeat', '0 0', (-80, 40))], 16, None),
    'halloween': ('#1b0f2c', '#341806', [(BATS, 120, 40, 'repeat', '0 0', (-120, 0)), (PUMPKINS, 150, 34, 'repeat-x', '0 100%', (0, 0))], 14, None),
    'valentine': ('#2c0f1b', '#401123', [(HEARTS, 72, 40, 'repeat', '0 0', (0, -40))], 10, None),
    'women': ('#2a1527', '#1d2b16', [(FLOWERS, 84, 40, 'repeat', '0 0', (84, 0))], 30, None),
    'easter': ('#1d2b18', '#2b2535', [(EGGS, 96, 40, 'repeat', '0 0', (0, 0))], 0, None),
    'ukraine': ('#0b2d63', '#5a4506', [(WHEAT, 84, 40, 'repeat', '0 0', (84, 0))], 30, None),
    'bday': ('#2a1838', '#123040', [(BALLOONS, 96, 46, 'repeat', '0 0', (0, -46))], 12, None),
    'fools': ('#1d1d2b', '#2b1d24', [(CONFETTI, 70, 40, 'repeat', '0 0', (0, 40))], 7, 'fools'),
}


def css(name):
    """CSS for the search field (#sf) in this theme; '' for none."""
    if name not in T:
        return ''
    a, b, layers, sec, accent = T[name]
    imgs = ','.join(x[0] for x in layers)
    out = ('#sf input{border-color:rgba(255,255,255,.16);background-color:%s;'
           'background-image:%s,-webkit-linear-gradient(left,%s,%s);background-image:%s,linear-gradient(to right,%s,%s);'
           'background-size:%s,100%% 100%%;background-repeat:%s,no-repeat;background-position:%s,0 0') % (
        a, imgs, a, b, imgs, a, b, ','.join('%dpx %dpx' % (x[1], x[2]) for x in layers), ','.join(x[3] for x in layers),
        ','.join(x[4] for x in layers))
    moves = [x for x in layers if x[5] != (0, 0)]
    if sec and moves:
        def pos(end):
            return ','.join(('%s' % x[4]) if not end or x[5] == (0, 0) else
                            ('%dpx %s' % (x[5][0], '100%') if x[4].endswith('100%') else '%dpx %dpx' % x[5]) for x in layers) + ',0 0'
        # a step per pixel moved, not 60 frames a second: the snow creeps a few pixels a second, so it looks the same,
        # and the field is painted 5-10 times a second instead of 60 (a slow tablet without a GPU, the desktop app)
        n = max(max(abs(x[5][0]), abs(x[5][1])) for x in moves)
        out += ';-webkit-animation:sfm %ds steps(%d) infinite;animation:sfm %ds steps(%d) infinite}' % (sec, n, sec, n)
        out += '@-webkit-keyframes sfm{from{background-position:%s}to{background-position:%s}}' % (pos(False), pos(True))
        out += '@keyframes sfm{from{background-position:%s}to{background-position:%s}}' % (pos(False), pos(True))
    else:
        out += '}'
    out += '#sf input:focus{-webkit-animation-play-state:paused;animation-play-state:paused}'   # still while typing
    out += '#sf input::-webkit-input-placeholder{color:rgba(255,255,255,.72)}#sf input::placeholder{color:rgba(255,255,255,.72)}'
    if accent == 'lights':     # a garland along the top edge of the field, its lights running
        out += ('#sf:before{content:"";position:absolute;left:16px;right:40px;top:-5px;height:12px;background:%s repeat-x;'
                'background-size:112px 12px;pointer-events:none;z-index:1;-webkit-animation:sfl 2.4s steps(4) infinite;animation:sfl 2.4s steps(4) infinite}'
                '@-webkit-keyframes sfl{from{background-position:0 0}to{background-position:112px 0}}'
                '@keyframes sfl{from{background-position:0 0}to{background-position:112px 0}}') % LIGHTS
    if accent == 'fools':      # the placeholder is written backwards and the field is a little tilted
        out += '#sf input{-webkit-transform:rotate(-1.2deg);transform:rotate(-1.2deg)}#sf input:focus{-webkit-transform:none;transform:none}'
    out += '.old #sf input{-webkit-animation:none!important;animation:none!important}'   # old iPads: still pictures
    out += '@media (prefers-reduced-motion:reduce){#sf input,#sf:before{-webkit-animation:none!important;animation:none!important}}'
    return out


# what the empty field says on some holidays (uk, en, ru); None: the usual "Search"
PH = {
    'newyear': ('Що подивимось на свята?', 'What shall we watch over the holidays?', 'Что посмотрим на праздники?'),
    'halloween': ('Знайти щось страшне…', 'Find something scary…', 'Найти что-нибудь страшное…'),
    'valentine': ('Щось романтичне?', 'Something romantic?', 'Что-нибудь романтичное?'),
    'bday': ('З днем народження! Що подивимось?', 'Happy birthday! What shall we watch?', 'С днём рождения! Что посмотрим?'),
}
# late in the evening (by the device's clock) the usual "Search" says this instead
NIGHT = ('Що подивимось перед сном?', 'Something before sleep?', 'Что посмотрим перед сном?')
