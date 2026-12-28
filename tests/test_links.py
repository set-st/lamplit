"""Links (link-exchange/): users with their own collections, groups, the JSON store, the API, the pages, CORS."""
import http.cookiejar, io, json, os, sys, threading, urllib.error, urllib.parse, urllib.request, zipfile
import pytest
from conftest import ROOT, load


@pytest.fixture
def mods(tmp_path, monkeypatch):
    monkeypatch.setenv('LINKS_DATA', str(tmp_path / 'data'))
    monkeypatch.setenv('SHARED', os.path.join(ROOT, 'shared'))
    monkeypatch.setenv('EXTENSIONS_CHROME', os.path.join(ROOT, 'chrome-extension'))
    monkeypatch.setenv('EXTENSIONS_FIREFOX', os.path.join(ROOT, 'firefox-extension'))
    for m in ('store', 'texts', 'pages', 'app', 'extensions'):
        sys.modules.pop(m, None)
    store = load('link-exchange', 'store')
    pages = load('link-exchange', 'pages')
    app = load('link-exchange', 'app')
    return store, pages, app, tmp_path


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(self.jar))

    def req(self, method, path, body=None, headers=None):
        hd = {'Accept-Language': 'en-US,en;q=0.9'}
        hd.update(headers or {})
        data = None
        if body is not None:
            if isinstance(body, (dict, list)):
                data = json.dumps(body).encode('utf-8')
                hd.setdefault('Content-Type', 'application/json')
            elif isinstance(body, str):
                data = body.encode('utf-8')
            else:
                data = body
        r = urllib.request.Request(self.base + path, data=data, headers=hd, method=method)
        try:
            with self.opener.open(r, timeout=5) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def json(self, method, path, body=None, headers=None):
        code, hd, body = self.req(method, path, body, headers)
        return code, hd, (json.loads(body.decode('utf-8')) if body else None)

    def form(self, path, fields):
        return self.req('POST', path, urllib.parse.urlencode(fields),
                        {'Content-Type': 'application/x-www-form-urlencoded'})


@pytest.fixture
def server(mods):
    store, pages, app, tmp_path = mods
    srv = app.make_server('127.0.0.1', 0, str(tmp_path / 'data'))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    c = Client('http://127.0.0.1:%d' % srv.server_address[1])
    yield c, store, app
    srv.shutdown()
    srv.server_close()
    t.join(timeout=3)


# ---------------------------------------------------------------- the store
def test_store_default_user_and_v1_migration(mods):
    store_mod, _, _, tmp_path = mods
    d = tmp_path / 'data'
    st = store_mod.Store(str(d))
    users = st.users_list()
    assert len(users) == 1 and users[0]['id'] == 1 and users[0]['name'] == 'Me' and users[0]['link_count'] == 0
    assert st.stats() == {'links': 0, 'users': 1, 'groups': 0}
    assert not (d / 'links.json').exists()

    old = {
        'links': [
            {'id': 7, 'url': 'https://example.com/old', 'title': 'Old', 'domain': 'example.com',
             'source_device': 'Chrome', 'created_at': '2026-12-01T10:00:00.000Z'},
        ]
    }
    d.mkdir(parents=True, exist_ok=True)
    (d / 'links.json').write_text(json.dumps(old))
    migrated = store_mod.Store(str(d))
    links = migrated.all(1)
    assert len(links) == 1 and links[0]['id'] == 7 and links[0]['user_id'] == 1
    assert links[0]['group_id'] is None and links[0]['group_name'] == ''
    saved = json.loads((d / 'links.json').read_text())
    assert saved['version'] == 2 and saved['users'][0]['name'] == 'Me'

    (d / 'links.json').write_text('{broken')
    fresh = store_mod.Store(str(d))
    assert fresh.stats()['links'] == 0 and len(fresh.users_list()) == 1
    assert len(list(d.glob('links.json.corrupt-*'))) == 1


def test_store_users_groups_and_collections(mods):
    store_mod, _, _, tmp_path = mods
    st = store_mod.Store(str(tmp_path / 'data'))
    alice = st.add_user('Alice')
    bob = st.add_user('Bob')
    assert alice['id'] == 2 and bob['id'] == 3 and alice['color'].startswith('#')
    with pytest.raises(store_mod.StoreError) as e:
        st.add_user('  alice ')
    assert e.value.code == 'duplicate_user' and e.value.status == 409
    with pytest.raises(store_mod.StoreError) as e:
        st.add_user('   ')
    assert e.value.code == 'bad_name'
    renamed = st.rename_user(bob['id'], 'Bobby')
    assert renamed['name'] == 'Bobby'
    with pytest.raises(store_mod.StoreError) as e:
        st.rename_user(bob['id'], 'alice')
    assert e.value.code == 'duplicate_user'

    # groups are per user and keep their links when deleted
    work = st.add_group(alice['id'], 'Work')
    assert work['user_id'] == alice['id'] and work['count'] == 0
    with pytest.raises(store_mod.StoreError) as e:
        st.add_group(alice['id'], 'work')
    assert e.value.code == 'duplicate_group' and e.value.status == 409
    assert st.groups_list(bob['id']) == []
    g2 = st.add_group(bob['id'], 'Work')             # the same name for another user is fine
    assert g2['id'] != work['id']

    # links belong to one user; the same URL is kept once per collection
    la, created = st.add(alice['id'], 'example.com/page', title='A', device='Chrome', group_id=work['id'])
    assert created and la['user_id'] == alice['id'] and la['group_id'] == work['id'] and la['group_name'] == 'Work'
    lb, created = st.add(bob['id'], 'https://example.com/page', title='B', device='Firefox')
    assert created and lb['id'] != la['id'] and lb['user_id'] == bob['id'] and lb['group_id'] is None
    la2, created = st.add(alice['id'], 'https://example.com/page', title='A2', device='Firefox')
    assert not created and la2['id'] == la['id'] and la2['title'] == 'A2'
    assert la2['group_id'] == work['id'] and la2['source_device'] == 'Firefox'  # omitted group keeps the old one
    la3, created = st.add(alice['id'], 'https://example.com/page', group_id=None)
    assert not created and la3['group_id'] is None and la3['title'] == 'A2'
    st.update_link(alice['id'], la['id'], group_id=work['id'], title='Edited')
    assert st.all(alice['id'])[0]['group_name'] == 'Work'
    with pytest.raises(store_mod.StoreError) as e:
        st.add(alice['id'], 'https://example.com/x', group_id=g2['id'])   # another user's group
    assert e.value.code == 'no_group'
    with pytest.raises(store_mod.StoreError):
        st.update_link(bob['id'], la['id'], title='steal')                 # another user's link
    assert not st.delete_link(bob['id'], la['id'])
    with pytest.raises(store_mod.StoreError):
        st.rename_group(bob['id'], work['id'], 'Mine')
    with pytest.raises(store_mod.StoreError):
        st.delete_group(bob['id'], work['id'])

    # filtering, order, groups counts
    b2, _ = st.add(alice['id'], 'https://example.org/two', title='Two', device='Tablet')
    assert [l['id'] for l in st.all(alice['id'])] == [b2['id'], la['id']]
    assert [l['id'] for l in st.all(alice['id'], group=work['id'])] == [la['id']]
    assert [l['id'] for l in st.all(alice['id'], group='none')] == [b2['id']]
    assert [l['id'] for l in st.all(alice['id'], q='two')] == [b2['id']]
    assert [l['id'] for l in st.all(alice['id'], q='Work')] == [la['id']]
    assert [l['id'] for l in st.all(alice['id'], device='tablet')] == [b2['id']]
    assert st.all(alice['id'], limit=1)[0]['id'] == b2['id']
    assert [g['count'] for g in st.groups_list(alice['id'])] == [1]
    assert [l['id'] for l in st.all(bob['id'])] == [lb['id']]

    # deleting a group keeps its links without a group
    assert st.delete_group(alice['id'], work['id'])
    kept = next(l for l in st.all(alice['id']) if l['id'] == la['id'])
    assert kept['group_id'] is None and kept['group_name'] == ''

    # deleting a user removes their collection and groups
    assert st.delete_user(alice['id'])
    assert [u['id'] for u in st.users_list()] == [1, bob['id']]
    assert st.all(bob['id']) and all(not l['user_id'] == alice['id'] for l in st.links)
    with pytest.raises(store_mod.StoreError) as e:
        st.delete_user(bob['id'])
        st.delete_user(1)
    assert e.value.code == 'last_user'


@pytest.mark.parametrize('bad', ['', '   ', 'javascript:alert(1)', 'file:///etc/passwd', 'ftp://example.com/', 'http://', 'http://a b.com'])
def test_store_rejects_bad_urls(mods, bad):
    store_mod, _, _, tmp_path = mods
    st = store_mod.Store(str(tmp_path / 'data'))
    with pytest.raises(store_mod.StoreError) as e:
        st.add(1, bad)
    assert e.value.code == 'bad_url'


def test_store_trims_per_user(mods, monkeypatch):
    store_mod, _, _, tmp_path = mods
    st = store_mod.Store(str(tmp_path / 'data'))
    u2 = st.add_user('Second')
    monkeypatch.setattr(store_mod, 'MAX_LINKS', 3)
    for i in range(5):
        st.add(1, 'https://example.com/%d' % i)
    for i in range(2):
        st.add(u2['id'], 'https://second.test/%d' % i)
    assert [l['url'] for l in st.all(1)] == ['https://example.com/4', 'https://example.com/3', 'https://example.com/2']
    assert len(st.all(u2['id'])) == 2
    reopened = store_mod.Store(str(tmp_path / 'data'))
    assert len(reopened.all(1)) == 3 and len(reopened.all(u2['id'])) == 2


# ---------------------------------------------------------------- the API
def test_api_users_and_errors(server):
    c, _, _ = server
    code, hd, users = c.json('GET', '/links/api/users')
    assert code == 200 and len(users) == 1 and users[0]['name'] == 'Me' and users[0]['link_count'] == 0
    code, hd, alice = c.json('POST', '/links/api/users', {'name': 'Alice'})
    assert code == 201 and alice['name'] == 'Alice' and alice['id'] == 2
    code, _, out = c.json('POST', '/links/api/users', {'name': 'alice'})
    assert code == 409 and out['code'] == 'duplicate_user'
    code, _, out = c.json('POST', '/links/api/users', {'name': ' '})
    assert code == 400 and out['code'] == 'bad_name'
    code, _, renamed = c.json('PUT', '/links/api/users/%d' % alice['id'], {'name': 'Alice B'})
    assert code == 200 and renamed['name'] == 'Alice B' and renamed['link_count'] == 0
    code, _, out = c.json('DELETE', '/links/api/users/%d' % alice['id'])
    assert code == 200 and out == {'deleted': True}
    code, _, out = c.json('DELETE', '/links/api/users/1')
    assert code == 409 and out['code'] == 'last_user'
    code, _, out = c.json('DELETE', '/links/api/users/999')
    assert code == 400 and out['code'] == 'no_user'


def test_api_groups_links_collections_and_cors(server):
    c, _, _ = server
    _, _, alice = c.json('POST', '/links/api/users', {'name': 'Alice'})
    _, _, bob = c.json('POST', '/links/api/users', {'name': 'Bob'})
    ah = {'X-Links-User': str(alice['id'])}
    bh = {'X-Links-User': str(bob['id'])}
    ext = {'Origin': 'chrome-extension://abcdefghijklmnop'}

    # user context is required
    code, _, out = c.json('GET', '/links/api/links')
    assert code == 400 and out['code'] == 'no_user'
    code, _, out = c.json('GET', '/links/api/groups')
    assert code == 400 and out['code'] == 'no_user'

    # groups
    code, hd, work = c.json('POST', '/links/api/groups', {'name': 'Work'}, dict(ah, **ext))
    assert code == 201 and work['name'] == 'Work' and work['user_id'] == alice['id'] and work['count'] == 0
    assert hd.get('Access-Control-Allow-Origin') == ext['Origin']
    assert 'X-Links-User' in hd.get('Access-Control-Allow-Headers', '')
    assert 'PUT' in hd.get('Access-Control-Allow-Methods', '')
    code, _, out = c.json('POST', '/links/api/groups', {'name': 'WORK'}, ah)
    assert code == 409 and out['code'] == 'duplicate_group'
    code, _, out = c.json('GET', '/links/api/groups', headers=bh)
    assert code == 200 and out == []
    code, _, out = c.json('GET', '/links/api/groups?user=%d' % alice['id'])
    assert code == 200 and len(out) == 1 and out[0]['id'] == work['id']
    code, _, renamed = c.json('PUT', '/links/api/groups/%d' % work['id'], {'name': 'Reading'}, ah)
    assert code == 200 and renamed['name'] == 'Reading'

    # links: group, dedupe, per-user isolation, headers
    code, hd, la = c.json('POST', '/links/api/links',
                          {'url': 'example.com/article', 'title': 'Article', 'device': 'Chrome', 'group_id': work['id']},
                          dict(ah, **ext))
    assert code == 201 and la['url'] == 'https://example.com/article' and la['user_id'] == alice['id']
    assert la['group_id'] == work['id'] and la['group_name'] == 'Reading'
    assert hd.get('Access-Control-Allow-Origin') == ext['Origin']
    code, _, lb = c.json('POST', '/links/api/links', {'url': 'https://example.com/second', 'title': 'Second'}, bh)
    assert code == 201 and lb['id'] != la['id'] and lb['group_id'] is None
    code, _, same = c.json('POST', '/links/api/links',
                           {'url': 'https://example.com/article', 'title': 'Again'}, dict(ah, **{'X-Device': 'Firefox'}))
    assert code == 200 and same['id'] == la['id'] and same['title'] == 'Again'
    assert same['source_device'] == 'Firefox' and same['group_id'] == work['id']
    code, _, al = c.json('GET', '/links/api/links', headers=ah)
    assert [l['id'] for l in al] == [la['id']]
    code, _, bl = c.json('GET', '/links/api/links', headers=bh)
    assert [l['id'] for l in bl] == [lb['id']]
    code, _, bl2 = c.json('POST', '/links/api/links', {'url': 'https://example.com/article', 'title': 'Bob copy'}, bh)
    assert code == 201 and bl2['id'] != la['id'] and bl2['user_id'] == bob['id']

    # filtering and limit
    code, _, two = c.json('POST', '/links/api/links',
                          {'url': 'https://example.org/two', 'title': 'Two', 'group_id': work['id']}, ah)
    assert code == 201
    code, _, out = c.json('GET', '/links/api/links?group=%d' % work['id'], headers=ah)
    assert [l['id'] for l in out] == [two['id'], la['id']]
    code, _, out = c.json('GET', '/links/api/links?group=none', headers=ah)
    assert out == []
    code, _, out = c.json('GET', '/links/api/links?limit=1', headers=ah)
    assert len(out) == 1 and out[0]['id'] == two['id']
    code, _, out = c.json('GET', '/links/api/links?group=999', headers=ah)
    assert code == 400 and out['code'] == 'no_group'
    code, _, out = c.json('GET', '/links/api/links?limit=nope', headers=ah)
    assert code == 400

    # moving/editing a link; another user cannot
    code, _, moved = c.json('PUT', '/links/api/links/%d' % two['id'], {'group_id': None, 'title': 'Moved'}, ah)
    assert code == 200 and moved['group_id'] is None and moved['group_name'] == '' and moved['title'] == 'Moved'
    code, _, out = c.json('PUT', '/links/api/links/%d' % la['id'], {'title': 'Stolen'}, bh)
    assert code == 404 and out['code'] == 'not_found'
    code, _, out = c.json('DELETE', '/links/api/links/%d' % la['id'], headers=bh)
    assert code == 404 and out['code'] == 'not_found'

    # delete a group: its links stay ungrouped; delete a link
    code, _, out = c.json('DELETE', '/links/api/groups/%d' % work['id'], headers=ah)
    assert code == 200 and out == {'deleted': True}
    code, _, out = c.json('GET', '/links/api/links', headers=ah)
    assert all(l['group_id'] is None for l in out) and len(out) == 2
    code, _, out = c.json('DELETE', '/links/api/links/%d' % la['id'], headers=ah)
    assert code == 200 and out == {'deleted': True}
    code, _, out = c.json('DELETE', '/links/api/links/%d' % la['id'], headers=ah)
    assert code == 404 and out['code'] == 'not_found'
    code, _, out = c.json('GET', '/links/api/links?user=%d' % alice['id'])
    assert len(out) == 1 and out[0]['id'] == two['id']

    # validation and cross-site protection
    code, _, out = c.json('POST', '/links/api/links', {'url': 'javascript:alert(1)'}, ah)
    assert code == 400 and out['code'] == 'bad_url'
    code, _, out = c.json('POST', '/links/api/links', {'url': 'https://x.test', 'title': 5}, ah)
    assert code == 400 and out['code'] == 'bad_request'
    code, _, out = c.json('POST', '/links/api/links', {'url': 'https://x.test', 'group_id': 999}, ah)
    assert code == 400 and out['code'] == 'no_group'
    code, _, out = c.json('POST', '/links/api/links', {'url': 'https://x.test'}, {'Origin': 'https://evil.example'})
    assert code == 403
    code, _, out = c.json('PUT', '/links/api/links/1', {'title': 'x'}, {'Origin': 'https://evil.example'})
    assert code == 403
    code, hd, _ = c.json('OPTIONS', '/links/api/links',
                         headers={'Origin': 'moz-extension://1234', 'Access-Control-Request-Method': 'PUT'})
    assert code == 204 and hd.get('Access-Control-Allow-Origin') == 'moz-extension://1234'
    assert 'X-Links-User' in hd.get('Access-Control-Allow-Headers', '')
    code, _, body = c.req('POST', '/links/api/links', b'{not json', {'Content-Type': 'application/json'})
    assert code == 400 and json.loads(body)['code'] == 'bad_request'
    code, _, health = c.json('GET', '/links/health')
    assert code == 200 and health['status'] == 'ok' and health['users'] == 3
    assert health['links'] == 3 and health['groups'] == 0


# ---------------------------------------------------------------- the pages
def test_page_users_groups_links(server):
    c, _, _ = server
    code, hd, body = c.req('GET', '/links/')
    html = body.decode('utf-8')
    assert code == 200 and 'id="hd"' in html and 'links.css' in html and 'Me' in html
    # add a user through /links/who
    code, _, body = c.req('GET', '/links/who')
    assert code == 200 and 'Who is this?' in body.decode('utf-8')
    code, hd, body = c.form('/links/who/add', {'name': 'Alice'})
    assert code == 303 and hd['Location'] == '/links/?u=2'
    code, _, body = c.req('GET', hd['Location'])
    html = body.decode('utf-8')
    assert code == 200 and 'Alice' in html and 'Collection' in html
    # groups are managed on their own page; the main page has the link and no creation form
    code, _, body = c.req('GET', '/links/')
    html = body.decode('utf-8')
    assert '/links/groups' in html and 'action="/links/groups/add"' not in html
    code, _, body = c.req('GET', '/links/groups')
    html = body.decode('utf-8')
    assert code == 200 and 'Link groups' in html and 'No groups yet' in html and 'links.css' in html
    code, hd, _ = c.form('/links/groups/add', {'name': 'Work'})
    assert code == 303 and hd['Location'] == '/links/groups?ok=group_added'
    code, _, body = c.req('GET', hd['Location'])
    html = body.decode('utf-8')
    assert code == 200 and 'Group created' in html and 'Work' in html
    gid = c.json('GET', '/links/api/groups', headers={'X-Links-User': '2'})[2][0]['id']
    # duplicate group -> 409 page error
    code, _, body = c.form('/links/groups/add', {'name': 'work'})
    assert code == 409 and 'already exists' in body.decode('utf-8')
    # rename the group
    code, hd, _ = c.form('/links/groups/rename', {'id': gid, 'name': 'Reading'})
    assert code == 303 and hd['Location'] == '/links/groups?ok=group_renamed'
    code, _, body = c.req('GET', hd['Location'])
    assert 'Group renamed' in body.decode('utf-8') and 'Reading' in body.decode('utf-8')
    # add a link into the group
    code, hd, _ = c.form('/links/add', {'url': 'example.com/article', 'title': 'An article',
                                        'group_id': gid, 'g': gid})
    assert code == 303 and hd['Location'] == '/links/?ok=added&g=%d' % gid
    code, _, body = c.req('GET', hd['Location'])
    html = body.decode('utf-8')
    assert 'An article' in html and 'example.com/article' in html and 'Reading' in html and 'Link added' in html
    # add an ungrouped link, then search inside a group keeps g
    code, hd, _ = c.form('/links/add', {'url': 'example.org/other', 'title': 'Other', 'group_id': '', 'g': ''})
    assert code == 303 and hd['Location'] == '/links/?ok=added'
    code, _, body = c.req('GET', '/links/')
    html = body.decode('utf-8')
    assert 'Other' in html and 'An article' in html and 'Links: 2' in html
    code, _, body = c.req('GET', '/links/?g=%d&q=article' % gid)
    html = body.decode('utf-8')
    assert 'Found: 1' in html and 'An article' in html and 'name="g" value="%d"' % gid in html
    # move the ungrouped link into the group through the select form
    code, hd, _ = c.form('/links/move', {'id': 2, 'group_id': gid, 'g': ''})
    assert code == 303 and hd['Location'] == '/links/?ok=moved'
    code, _, body = c.req('GET', '/links/?g=%d' % gid)
    assert 'Other' in body.decode('utf-8') and 'An article' in body.decode('utf-8')
    # bad URL shows the page again with the error and the typed values
    code, _, body = c.form('/links/add', {'url': 'javascript:1', 'title': 'Bad', 'group_id': gid, 'g': gid})
    html = body.decode('utf-8')
    assert code == 400 and 'http://' in html and 'Bad' in html and 'javascript:1' in html
    # delete group on the groups page -> its links stay ungrouped on the main page
    code, hd, _ = c.form('/links/groups/delete', {'id': gid})
    assert code == 303 and hd['Location'] == '/links/groups?ok=group_deleted'
    code, _, body = c.req('GET', hd['Location'])
    html = body.decode('utf-8')
    assert 'Group deleted' in html and 'No groups yet' in html
    code, _, body = c.req('GET', '/links/')
    html = body.decode('utf-8')
    assert 'An article' in html and 'Other' in html and 'No group' in html
    # delete a link
    code, hd, _ = c.form('/links/delete', {'id': 1, 'g': ''})
    assert code == 303 and hd['Location'] == '/links/?ok=deleted'
    code, _, body = c.req('GET', '/links/?ok=deleted')
    html = body.decode('utf-8')
    assert 'Link deleted' in html and 'An article' not in html and 'Other' in html
    code, _, body = c.form('/links/delete', {'id': 999})
    assert code == 404 and 'Link not found' in body.decode('utf-8')


def test_page_profiles_isolation_and_locales(server):
    c, _, _ = server
    # Alice's collection is separate from the default user's
    c.form('/links/who/add', {'name': 'Alice'})
    c.req('GET', '/links/?u=2')
    c.form('/links/add', {'url': 'https://alice.test/a', 'title': 'Alice link', 'group_id': '', 'g': ''})
    code, _, body = c.req('GET', '/links/')
    assert 'Alice link' in body.decode('utf-8')
    # switch back to Me: Alice's link is not in this collection
    code, _, body = c.req('GET', '/links/?u=1')
    html = body.decode('utf-8')
    assert 'Alice link' not in html and 'Me' in html
    # another user cannot be renamed to an existing name; rename works via the profiles page
    code, _, body = c.form('/links/who/rename', {'id': 2, 'name': 'me'})
    assert code == 409 and 'already exists' in body.decode('utf-8')
    code, hd, _ = c.form('/links/who/rename', {'id': 2, 'name': 'Alice B'})
    assert code == 303 and hd['Location'] == '/links/who?ok=user_renamed'
    code, _, body = c.req('GET', hd['Location'])
    html = body.decode('utf-8')
    assert 'Alice B' in html and 'Name changed' in html
    # delete Alice: her collection goes away; then the last user cannot be deleted
    code, hd, _ = c.form('/links/who/delete', {'id': 2})
    assert code == 303 and hd['Location'] == '/links/who?ok=user_deleted'
    # create one more user, switch to them, delete them, then only Me is left
    code, hd, _ = c.form('/links/who/add', {'name': 'Bob'})
    assert code == 303 and hd['Location'] == '/links/?u=3'
    c.req('GET', hd['Location'])
    code, hd, _ = c.form('/links/who/delete', {'id': 3})
    assert code == 303
    # single user now (Me): deleting is refused with a page error
    users_count = len(c.json('GET', '/links/api/users')[2])
    assert users_count == 1
    code, _, body = c.form('/links/who/delete', {'id': 1})
    assert code == 409 and 'cannot be deleted' in body.decode('utf-8')

    # localization and language cookie, empty state, CSS/icon
    code, _, body = c.req('GET', '/links/?l=ru')
    html = body.decode('utf-8')
    assert code == 200 and 'Ссылки' in html and 'Коллекция' in html
    code, _, body = c.req('GET', '/links/?l=uk')
    assert 'Колекція' in body.decode('utf-8')
    code, _, body = c.req('GET', '/links/')
    assert 'Колекція' in body.decode('utf-8')     # cookie keeps the picked language
    code, _, body = c.req('GET', '/links/favicon.png')
    assert code == 200 and body[:8] == b'\x89PNG\r\n\x1a\n'
    code, _, body = c.req('GET', '/links/static/links.css')
    assert code == 200 and b'.uchip' in body and b'.gchip' in body
    code, _, _ = c.req('GET', '/links/nope')
    assert code == 404
    code, _, body = c.req('GET', '/links/?l=en')
    assert 'No links yet' in body.decode('utf-8')


def test_extensions_page_and_downloads(server, monkeypatch, tmp_path):
    c, _, _ = server
    code, _, body = c.req('GET', '/links/extensions')
    html = body.decode('utf-8')
    assert code == 200 and 'Extensions for Chrome and Firefox' in html and 'links.css' in html
    assert '/links/extensions/chrome.zip' in html and '/links/extensions/firefox.xpi' in html
    assert 'Version 1.0.0' in html and 'http://127.0.0.1:' in html and 'After installing' in html
    assert '/links/groups' in html and 'Phone (Chrome for Android)' in html
    assert '<link rel="manifest" href="/links/manifest.webmanifest">' in html
    assert "/links/static/pwa.js" in html
    code, hd, chrome = c.req('GET', '/links/extensions/chrome.zip')
    assert code == 200 and hd.get('Content-Type') == 'application/zip'
    assert 'lamplit-links-chrome.zip' in hd.get('Content-Disposition', '')
    with zipfile.ZipFile(io.BytesIO(chrome)) as zf:
        names = set(zf.namelist())
        assert {'manifest.json', 'popup.html', 'popup.css', 'popup.js', 'icons/icon16.png',
                'icons/icon48.png', 'icons/icon128.png'} <= names
        man = json.loads(zf.read('manifest.json').decode('utf-8'))
        assert man['name'] == 'Lamplit Links' and man['manifest_version'] == 3
        assert 'browser_specific_settings' not in man
    code, hd, ff = c.req('GET', '/links/extensions/firefox.xpi')
    assert code == 200 and 'lamplit-links-firefox.xpi' in hd.get('Content-Disposition', '')
    with zipfile.ZipFile(io.BytesIO(ff)) as zf:
        man = json.loads(zf.read('manifest.json').decode('utf-8'))
        assert man['browser_specific_settings']['gecko']['id'].startswith('lamplit-links@')
        assert man['manifest_version'] == 3
    assert c.req('GET', '/links/extensions/firefox.zip')[0] == 200
    code, hd, _ = c.req('HEAD', '/links/extensions/chrome.zip')
    assert code == 200 and hd.get('Content-Type') == 'application/zip'
    # a missing mount shows the page with the unavailable note and answers 404 on download
    monkeypatch.setenv('EXTENSIONS_CHROME', str(tmp_path / 'missing'))
    code, _, body = c.req('GET', '/links/extensions?l=en')
    assert code == 200 and 'not available' in body.decode('utf-8')
    assert c.req('GET', '/links/extensions/chrome.zip')[0] == 404
    # Russian/Ukrainian pages render too
    code, _, body = c.req('GET', '/links/extensions/?l=ru')
    assert code == 200 and 'Расширения для Chrome и Firefox' in body.decode('utf-8')
    code, _, body = c.req('GET', '/links/groups?l=uk')
    assert code == 200 and 'Групи посилань' in body.decode('utf-8')


def test_pwa_manifest_share_target_and_sw(server):
    c, _, _ = server
    code, hd, body = c.req('GET', '/links/manifest.webmanifest')
    assert code == 200 and hd.get('Content-Type') == 'application/manifest+json'
    man = json.loads(body)
    assert man['start_url'] == '/links/' and man['scope'] == '/links/' and man['display'] == 'standalone'
    assert [i['src'] for i in man['icons']] == ['/links/icon-192.png', '/links/icon-512.png']
    assert man['share_target'] == {
        'action': '/links/share', 'method': 'GET', 'enctype': 'application/x-www-form-urlencoded',
        'params': {'title': 'title', 'text': 'text', 'url': 'url'},
    }
    for icon in ('/links/icon-192.png', '/links/icon-512.png'):
        code, _, data = c.req('GET', icon)
        assert code == 200 and data[:8] == b'\x89PNG\r\n\x1a\n'
    code, hd, body = c.req('GET', '/links/sw.js')
    assert code == 200 and 'javascript' in hd.get('Content-Type', '') and b"addEventListener('fetch'" in body
    code, hd, body = c.req('GET', '/links/static/pwa.js')
    assert code == 200 and 'javascript' in hd.get('Content-Type', '') and b'serviceWorker' in body
    # share target: url + title
    code, hd, _ = c.req('GET', '/links/share?title=Shared%20page&url=https%3A%2F%2Fexample.com%2Farticle')
    assert code == 303 and hd['Location'].startswith('/links/?su=https%3A%2F%2Fexample.com%2Farticle')
    code, _, body = c.req('GET', hd['Location'])
    html = body.decode('utf-8')
    assert 'The link is filled in' in html
    assert 'value="https://example.com/article"' in html and 'value="Shared page"' in html
    # share target: a URL inside the shared text, title from the remaining text
    code, hd, _ = c.req('GET', '/links/share?text=' + urllib.parse.quote('Read this https://example.org/b later'))
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(hd['Location']).query)
    assert q['su'] == ['https://example.org/b'] and q['st'] == ['Read this later']
    # share target without a URL just fills the title
    code, hd, _ = c.req('GET', '/links/share?text=' + urllib.parse.quote('Just a note'))
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(hd['Location']).query)
    assert q.get('su', ['']) == [''] and q['st'] == ['Just a note']
    # the links page advertises the manifest and registers the service worker
    code, _, body = c.req('GET', '/links/?su=https%3A%2F%2Fexample.com%2Fz&st=Z')
    html = body.decode('utf-8')
    assert 'manifest.webmanifest' in html and "/links/static/pwa.js" in html
    assert 'value="https://example.com/z"' in html and 'value="Z"' in html
