# shared/

What Movies (`media/`), Music (`music/`) and Tube (`tube/`) have in common, so that they look the same. The folder is
mounted read-only into each of the three containers at `/shared` (`docker-compose.yml`).

- `static/base.css`: the reset, the header (logo, search field, navigation buttons, avatar) with its breakpoints,
  avatars, the "who is watching / listening" picker, section tabs (pills), chips, buttons, text fields. Each app
  serves it as `static/base.css` under its own prefix (with a content hash in the URL, like its own files) and
  loads it before its own `app.css`, which adds the app's accent colour and its pages.
- `templates/shared/ui.html`: Jinja2 macros `header()` and `avatar()`. Each app adds `shared/templates` as a second
  template folder and calls `{% import 'shared/ui.html' as ui %}`.

A change here applies to all three apps after a restart (`tools/manage.sh deploy` does it).
