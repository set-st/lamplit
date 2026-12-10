"""Shared test helpers. Each service is a folder of top-level modules (no package), so a test puts the
service folder on sys.path and points the service's data paths at a temporary folder before importing."""
import importlib, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(service, module, **env):
    """Import <service>/<module>.py fresh, with environment variables set first (data folders etc.)."""
    os.environ.update({k: str(v) for k, v in env.items()})
    path = os.path.join(ROOT, service)
    sys.path[:] = [p for p in sys.path if p != path]
    sys.path.insert(0, path)                 # this service's folder wins over any other service's
    for name in list(sys.modules):           # services share module names (app, lib, texts): drop the other's
        mod = sys.modules[name]
        f = getattr(mod, '__file__', None) or ''
        if f.startswith(ROOT + os.sep) and not f.startswith(path + os.sep) and '/tests/' not in f:
            del sys.modules[name]
    if module in sys.modules:
        del sys.modules[module]
    return importlib.import_module(module)
