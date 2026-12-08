"""HTML pieces shared by every page: the Jinja2 environment (templates/), and the static files (static/: styles and
scripts, served under a content-hash URL, cached for a year, gzipped for browsers that ask)."""
import gzip, hashlib, os
import jinja2
from markupsafe import Markup, escape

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


def render(name, **kw):
    return env.get_template(name).render(**kw)
