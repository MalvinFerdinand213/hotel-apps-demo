import importlib


def load_adapter(module_path: str):
    mod = importlib.import_module(module_path)
    for fn in ("get_meta", "profile_hotel"):
        if not callable(getattr(mod, fn, None)):
            raise RuntimeError(f"Adapter {module_path} harus punya fungsi {fn}() (lihat app/adapters/base.py)")
    return mod
