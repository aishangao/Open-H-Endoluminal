"""Shared, user-local installation defaults. No implicit writes."""
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml

KEYS = ("left_initial_angle_deg", "right_initial_angle_deg")


def user_file():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "openh_control" / "installation.yaml"


def load_defaults(path=None):
    path = user_file() if path is None else path
    if not path.exists():
        path = Path(__file__).resolve().parents[1] / "config" / "installation.yaml"
        if not path.is_file():
            from ament_index_python.packages import get_package_share_directory
            path = Path(get_package_share_directory("openh_control")) / "config/installation.yaml"
    try:
        params = yaml.safe_load(path.read_text(encoding="utf8"))["openh_control"]["ros__parameters"]
        angles = tuple(params[k] for k in KEYS)
        if not all(type(v) in (int, float) and math.isfinite(v) for v in angles):
            raise ValueError("invalid installation angles")
        return tuple(map(float, angles))
    except (TypeError, KeyError, yaml.YAMLError) as exc:
        raise ValueError(f"Invalid installation file {path}") from exc


def save_defaults(controller, path=None):
    """Only persist angles from an already validated controller."""
    path = user_file() if path is None else path
    values = dict(zip(KEYS, map(float, controller.initial), strict=True))
    data = {"openh_control": {"ros__parameters": values}}
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf8") as tmp:
        temp = Path(tmp.name)
        try:
            yaml.safe_dump(data, tmp, sort_keys=False)
            tmp.close()
            temp.replace(path)
        finally:
            tmp.close()
            temp.unlink(missing_ok=True)
