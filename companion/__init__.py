"""Saber's Python desktop companion."""
# Every part of Saber (the app and its helper processes started with `python -m companion.x`) imports this
# package first, so the library folders and certificate fix are set up here once for all of them.
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _folder in (_ROOT / 'Tools' / 'python_vendor', _ROOT / 'python_vendor'):   # Saber's own copy wins
    if _folder.is_dir() and str(_folder) not in _sys.path:
        _sys.path.insert(0, str(_folder))
try:   # trust the Windows certificate store (antivirus / network HTTPS scanning)
    import truststore as _truststore
    _truststore.inject_into_ssl()
except Exception:
    pass
