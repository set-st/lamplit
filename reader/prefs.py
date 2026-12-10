"""Reading settings: fonts, themes, the allowed values (SPEC), the per-profile settings cookie and the CSS made of them."""
import re
from urllib.parse import parse_qsl, quote, unquote, urlencode

from texts import LANGS, accept_lang

FONTS = [
    ('georgia', 'Georgia', 'Georgia,"Times New Roman",serif'),
    ('times', 'Times', '"Times New Roman",Times,serif'),
    ('palatino', 'Palatino', 'Palatino,"Palatino Linotype","Book Antiqua",serif'),
    ('helvetica', 'Helvetica', '"Helvetica Neue",Helvetica,Arial,sans-serif'),
    ('verdana', 'Verdana', 'Verdana,Geneva,sans-serif'),
    ('courier', 'Courier', '"Courier New",Courier,monospace'),
]
FONT_CSS = dict((k, css) for k, _, css in FONTS)

# key, label, background, text, panel, accent
THEMES = [
    ('day', 'th_day', '#ffffff', '#1a1a1a', '#f0f0f0', '#0a64c8'),
    ('paper', 'th_paper', '#f4ecd8', '#3b2f22', '#e7d9bb', '#8a5a1c'),
    ('gray', 'th_gray', '#e4e4e4', '#202020', '#d2d2d2', '#245c9e'),
    ('green', 'th_green', '#dbe6d2', '#1f2b1c', '#c8d9bc', '#2f6b2a'),
    ('night', 'th_night', '#1c1c1c', '#a8a8a8', '#2b2b2b', '#7fa8d8'),
    ('blue', 'th_blue', '#0f1824', '#93a7bd', '#1b2838', '#6fa0d8'),
    ('black', 'th_black', '#000000', '#808080', '#161616', '#6f8fb8'),
]
THEME_KEYS = [t[0] for t in THEMES] + ['custom']
CUSTOM_BG = ['#ffffff', '#f7f3ea', '#f4ecd8', '#e8e8e8', '#dbe6d2', '#d9e4ee',
             '#333333', '#1c1c1c', '#101820', '#000000']
CUSTOM_FG = ['#000000', '#1a1a1a', '#3b2f22', '#1f2b1c', '#203040', '#555555',
             '#808080', '#a8a8a8', '#c8c8c8', '#e0d6c0']

# key: (kind, default, a, b, step)  kind: num | choice | color
SPEC = {
    'fs': ('num', 20, 12, 44, 1),          # font size, px
    'lh': ('num', 1.5, 1.0, 2.4, 0.05),    # line height
    'mh': ('num', 20, 0, 100, 4),          # side margins, px
    'mv': ('num', 8, 0, 80, 4),            # top/bottom margins, px
    'ind': ('num', 1.5, 0, 4, 0.5),        # paragraph indent, em
    'ps': ('num', 0.2, 0, 1.5, 0.1),       # space between paragraphs, em
    'nf': ('num', 22, 0, 23, 1),           # night from, hour
    'nto': ('num', 7, 0, 23, 1),           # night to, hour
    'dim': ('num', 0, 0, 80, 5),           # dimming overlay, %
    'ff': ('choice', 'georgia', [k for k, _, _ in FONTS]),
    'al': ('choice', 'justify', ['justify', 'left']),
    'hy': ('choice', '1', ['1', '0']),
    'md': ('choice', 'pages', ['pages', 'scroll']),
    'co': ('choice', 'auto', ['auto', '1', '2']),
    'st': ('choice', '1', ['1', '0']),
    'an': ('choice', 'slide', ['slide', 'none']),
    'tz': ('choice', 'lr', ['lr', 'fwd']),
    'dt': ('choice', 'paper', THEME_KEYS),
    'nt': ('choice', 'night', THEME_KEYS),
    'dn': ('choice', 'day', ['day', 'night', 'auto']),
    'fn': ('choice', 'pop', ['pop', 'page', 'link']),     # footnotes: pop-up layer / page bottom / follow the link
    'lv': ('choice', 'grid', ['grid', 'list']),            # library view
    'ls': ('choice', 'author', ['author', 'title', 'added', 'read']),  # library sort
    'lg': ('choice', 'uk', [k for k, _ in LANGS]),
    'cbg': ('color', '#f7f3ea'),
    'cfg': ('color', '#1a1a1a'),
}
NUM = dict((k, [v[2], v[3], v[4]]) for k, v in SPEC.items() if v[0] == 'num')


def set_value(s, k, v):
    spec = SPEC.get(k)
    if not spec:
        return
    if spec[0] == 'num':
        try:
            x = float(v)
        except ValueError:
            return
        _, _, a, b, step = spec
        x = min(b, max(a, round(x / step) * step))
        s[k] = int(round(x)) if float(step).is_integer() else round(x, 2)
    elif spec[0] == 'choice':
        if v in spec[2]:
            s[k] = v
    elif re.match(r'^#[0-9a-fA-F]{6}$', v):
        s[k] = v.lower()


def settings(handler):
    """Reading settings of this device and profile (a cookie per profile; the one from before profiles as the start)."""
    s = dict((k, v[1]) for k, v in SPEC.items())
    s['lg'] = accept_lang(handler)
    ck = cookies(handler)
    for k, v in parse_qsl(unquote(ck.get(scookie(handler.uid), ck.get('rs', '')))):
        set_value(s, k, v)
    return s


def scookie(uid):
    return 'rs_' + uid


def settings_cookie(s, uid):
    return '%s=%s; Path=/; Max-Age=31536000' % (scookie(uid), quote(urlencode(s), safe=''))


def cookies(handler):
    out = {}
    for part in (handler.headers.get('Cookie') or '').split(';'):
        name, _, val = part.strip().partition('=')
        if name:
            out[name] = val
    return out


def dyn_css(s):
    """Settings-dependent CSS; READER_JS has the same function (dynCss) for live changes."""
    h = 'auto' if s['hy'] == '1' else 'manual'
    return ('.text{font-family:%s;font-size:%spx;line-height:%s;-webkit-hyphens:%s;hyphens:%s}'
            '.text p{text-indent:%sem;margin:0 0 %sem;text-align:%s}'
            '.wrap{padding-left:%spx;padding-right:%spx}'
            'html.t-custom body{background:%s;color:%s}html.t-custom .pnl{background-color:%s;color:%s}'
            'html.t-custom #fnl{background:%s;color:%s}#fnl{font-family:%s;font-size:%dpx}'
            % (FONT_CSS[s['ff']], s['fs'], s['lh'], h, h, s['ind'], s['ps'], s['al'],
               s['mh'], s['mh'], s['cbg'], s['cfg'], s['cbg'], s['cfg'], rgba(s['cbg'], .94), s['cfg'],
               FONT_CSS[s['ff']], max(14, round(s['fs'] * .85))))


def rgba(hexcolor, a):
    h = hexcolor.lstrip('#')
    return 'rgba(%d,%d,%d,%s)' % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def theme_css():
    out = []
    for k, _, bg, fg, pn, ac in THEMES:
        out.append('html.t-%s body{background:%s;color:%s}html.t-%s a{color:%s}'
                   'html.t-%s .pnl{background:%s;color:%s}html.t-%s .o.on{background:%s;color:%s}'
                   'html.t-%s #pbf{background:%s}html.t-%s .pnl a{color:%s}'
                   'html.t-%s #fnl{background:%s;color:%s}'
                   % (k, bg, fg, k, ac, k, pn, fg, k, ac, bg, k, ac, k, fg, k, rgba(bg, .94), fg))
    ac = '#3d7cc9'
    out.append('html.t-custom a{color:%s}html.t-custom .pnl{background-image:linear-gradient('
               'rgba(128,128,128,.14),rgba(128,128,128,.14))}html.t-custom .o.on{background:%s;color:#fff}'
               'html.t-custom #pbf{background:%s}html.t-custom .pnl a{color:inherit}' % (ac, ac, ac))
    return ''.join(out)


THEME_CSS = theme_css()
