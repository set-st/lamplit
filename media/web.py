"""HTML pieces shared by every page: the Jinja2 environment (templates/), and the static files (static/: styles and
scripts, served under a content-hash URL, cached for a year, gzipped for browsers that ask).

How the HTML is made (pages move here from Python string building one area at a time):
- templates/base.html is the frame (header, page data, scripts). A page template extends it and fills its body:
  {% extends 'base.html' %}{% block body %}...{% endblock %}; Python renders it with ui.page_t(s, title, 'area/name.html',
  active, data, scripts, **values). Pages not moved yet still pass their body as HTML to ui.page().
  A page's own inline scripts go verbatim into {% block scripts %}{% raw %}...{% endraw %}{% endblock %} (after app.js).
- One folder per area for its pages (catalog/, files/, ...); an area's own macros go to <area>/macros.html.
  parts/*.html hold the macros shared by the pages: parts/cards.html (thumbnails, file/folder cards, grids),
  parts/common.html (tabs, crumbs, the avatar, the "more" button, notes).
- Globals in every template and macro: t(key) (the text in the visitor's language, by ui.REQ.s, set for every request),
  icon (the SVG icons), P (the URL prefix), static(name) (a static file's URL).
- Python computes (queries, sorting, which poster, percentages) and passes plain values, dicts and rows; templates make
  the markup. Autoescape is on: never pass pre-escaped text. |safe only for trusted HTML: icons, the JSON blob, texts
  holding markup, and HTML still made by Python helpers not moved yet.
- Python code that still builds strings calls the macros through thin wrappers in ui.py (file_card, grid, ...), which
  return Markup (macros(name).macro(...)). Careful there: str + Markup escapes the str; use % or str() to join them.
"""
import gzip, hashlib, os
import jinja2

HERE = os.path.dirname(os.path.abspath(__file__))
P = '/movies/'

STATIC = {}       # name -> (bytes, gzipped bytes, short hash)
for _n in sorted(os.listdir(os.path.join(HERE, 'static'))):
    _b = open(os.path.join(HERE, 'static', _n), 'rb').read()
    STATIC[_n] = (_b, gzip.compress(_b, 9), hashlib.sha1(_b).hexdigest()[:10])

CTYPE = {'.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8'}


def static_url(name):
    return '%sstatic/%s?v=%s' % (P, name, STATIC[name][2])


env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(HERE, 'templates')), autoescape=True,
                         trim_blocks=True, lstrip_blocks=True)
env.globals.update(P=P, static=static_url)


def render(name, /, **kw):
    return env.get_template(name).render(**kw)


def macros(name):
    """A template's macros as a module: macros('parts/cards.html').grid(cards) -> Markup."""
    return env.get_template(name).module
