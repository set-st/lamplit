"""HTML pieces shared by every page: the Jinja2 environment (templates/), and the static files (static/: styles and
scripts, served under a content-hash URL, cached for a year, gzipped for browsers that ask).

How the HTML is made (every page comes from templates; Python builds no page markup):
- templates/base.html is the frame (header, page data, scripts). A page template extends it and fills its body:
  {% extends 'base.html' %}{% block body %}...{% endblock %}; Python renders it with ui.page_t(s, title, 'area/name.html',
  active, data, **values). A page's own inline scripts go verbatim into
  {% block scripts %}{% raw %}...{% endraw %}{% endblock %} (after app.js).
- One folder per area for its pages (catalog/, files/, collections/, persons/, ...); an area's own macros go to
  <area>/macros.html. parts/*.html hold the macros shared by the pages: parts/cards.html (thumbnails, file/folder/
  collection cards, grids, the "more" button), parts/common.html (tabs, crumbs, choices, messages, notes, the avatar).
  The header and the avatar come from shared/ui.html and the common styles from static/base.css, both in shared/
  (mounted at /shared): the same files for Movies, Music and Tube.
- Globals in every template and macro: t(key) (the text in the visitor's language, by ui.REQ.s, set for every request),
  icon (the SVG icons), P (the URL prefix), static(name) (a static file's URL).
- Python computes (queries, sorting, which poster, percentages) and passes plain values, dicts and rows; templates make
  the markup. Autoescape is on: never pass pre-escaped text. |safe only for trusted HTML: icons, the JSON blob, the
  theme's CSS, texts holding markup (t('find_btn')|safe).
- Parts of pages sent alone (the next cards of a grid, the activity list, the transcoding block) come from a macro:
  web.macros(name).macro(...) returns Markup. Careful when joining it with text: str + Markup escapes the str.
"""
import gzip, hashlib, os
import jinja2

HERE = os.path.dirname(os.path.abspath(__file__))
P = '/movies/'

# shared/ (the same for Movies, Music and Tube): base.css and the header / avatar macros (shared/ui.html)
SHARED = os.environ.get('SHARED', '/shared')

STATIC = {}       # name -> (bytes, gzipped bytes, short hash)
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):
    for _n in sorted(os.listdir(_d)):
        _b = open(os.path.join(_d, _n), 'rb').read()
        STATIC[_n] = (_b, gzip.compress(_b, 9), hashlib.sha1(_b).hexdigest()[:10])

CTYPE = {'.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8'}


def static_url(name):
    return '%sstatic/%s?v=%s' % (P, name, STATIC[name][2])


env = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]), autoescape=True,
                         trim_blocks=True, lstrip_blocks=True)
env.globals.update(P=P, static=static_url)


def render(name, /, **kw):
    return env.get_template(name).render(**kw)


def macros(name):
    """A template's macros as a module: macros('parts/cards.html').grid(cards) -> Markup."""
    return env.get_template(name).module
