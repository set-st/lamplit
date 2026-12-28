# shared/

What Movies (`media/`), Music (`music/`), Tube (`tube/`), the Books reader (`reader/`) and Links (`link-exchange/`) have
in common, so that they look the same. The folder is mounted read-only into each of the five containers (`media`,
`music`, `tube`, `book-reader`, `link-exchange`) at `/shared` (`docker-compose.yml`).

- `static/base.css`: the reset, the header (logo, search field, navigation buttons, avatar) with its breakpoints,
  avatars, the "who is watching / listening" picker, section tabs (pills), chips, buttons, text fields. Each app
  serves it as `static/base.css` under its own prefix (with a content hash in the URL, like its own files) and
  loads it before its own `app.css`, which adds the app's accent colour and its pages.
- `static/suggest.js`: search suggestions under the header's search field (ES5), used by Movies and Music. The field
  carries `data-sg="<URL of the suggestions>"`; the app's server answers the list.
- `templates/shared/ui.html`: Jinja2 macros `header()` and `avatar()`. Each app (the reader too) adds
  `shared/templates` as a second template folder and calls `{% import 'shared/ui.html' as ui %}`. Links uses the header
  (the base page: no avatar or search suggestions).

A change here applies to all five apps after a restart (`tools/manage.sh deploy` restarts all five when `shared/`
changes).
