"""MCP server exposing NVIDIA driver profile settings (NVAPI DRS) as tools."""

from __future__ import annotations

import ctypes
from functools import lru_cache

from mcp.server.mcpserver import MCPServer

from . import __version__
from .known_values import describe_value, known_values_for
from .nvapi import Nvapi, Session

mcp = MCPServer(
    "nvapi-profile",
    version=__version__,
    instructions=(
        "Read and change NVIDIA driver per-application settings (the NVIDIA Control Panel "
        "'Manage 3D settings' database). Targets are an executable name like "
        "'League of Legends.exe', 'global' for the base/global profile, or 'profile:<name>'. "
        "Look settings up with search_settings first; write only named settings. "
        "Writes usually require running the server as Administrator."
    ),
)


@lru_cache(maxsize=1)
def _nv() -> Nvapi:
    return Nvapi()


def _resolve_profile(s: Session, target: str, create_if_missing: bool = False) -> tuple[ctypes.c_void_p, str]:
    t = target.strip()
    if t.lower() in ("global", "base", "base profile"):
        return s.base_profile(), "base profile"
    if t.lower().startswith("profile:"):
        name = t.split(":", 1)[1].strip()
        p = s.profile_by_name(name)
        if p is None:
            raise ValueError(f"No driver profile named '{name}'.")
        return p, name
    p = s.profile_for_exe(t)
    if p is None:
        if not create_if_missing:
            raise ValueError(f"No driver profile contains '{t}'. Pass create_if_missing=true to create one.")
        p = s.create_profile_for_exe(t)
        return p, s.profile_info(p).name + " (created)"
    return p, s.profile_info(p).name


def _resolve_setting_id(setting: str | int) -> int:
    if isinstance(setting, int):
        return setting
    text = setting.strip()
    if text.lower().startswith("0x") or text.isdigit():
        return int(text, 0)
    return _nv().setting_id(text)


@mcp.tool()
def driver_info() -> dict:
    """NVIDIA driver version and branch."""
    return _nv().driver_version()


@mcp.tool()
def search_settings(query: str = "") -> list[dict]:
    """List driver settings that have a display name, optionally filtered by a case-insensitive substring
    (e.g. 'sync', 'latency', 'power'). Returns hex id, name and known values where available."""
    nv = _nv()
    q = query.lower()
    out = []
    for sid in nv.available_setting_ids():
        name = nv.setting_name(sid)
        if name and q in name.lower():
            item = {"id": f"0x{sid:08X}", "name": name}
            kv = known_values_for(sid)
            if kv:
                item["known_values"] = kv
            out.append(item)
    return sorted(out, key=lambda x: x["name"])


@mcp.tool()
def get_profile(target: str) -> dict:
    """Show the driver profile that applies to `target` and every setting stored on it.
    target: exe name ('League of Legends.exe'), 'global', or 'profile:<profile name>'."""
    with _nv().session() as s:
        p, name = _resolve_profile(s, target)
        info = s.profile_info(p)
        settings = []
        for st in s.settings(p):
            d = st.as_dict()
            if isinstance(st.value, int):
                meaning = describe_value(st.id, st.value)
                if meaning:
                    d["meaning"] = meaning
            settings.append(d)
        return {
            "profile": name,
            "is_predefined_by_nvidia": info.is_predefined,
            "applications": info.num_apps,
            "settings": sorted(settings, key=lambda d: d["name"]),
        }


@mcp.tool()
def get_setting(target: str, setting: str) -> dict:
    """Read one setting on the profile for `target`. setting: hex id ('0x1057EB71') or exact driver name
    ('Power management mode')."""
    sid = _resolve_setting_id(setting)
    with _nv().session() as s:
        p, name = _resolve_profile(s, target)
        st = s.get(p, sid)
        if st is None:
            return {"profile": name, "id": f"0x{sid:08X}", "name": _nv().setting_name(sid), "value": None,
                    "note": "Not set on this profile; the global/default value applies."}
        d = st.as_dict()
        if isinstance(st.value, int) and (meaning := describe_value(sid, st.value)):
            d["meaning"] = meaning
        return {"profile": name, **d}


@mcp.tool()
def set_setting(target: str, setting: str, value: int, create_if_missing: bool = False, allow_unnamed: bool = False) -> dict:
    """Set a DWORD setting on the profile for `target` and save it to the driver.
    setting: hex id or exact driver name. value: integer (use hex ids from known_values, e.g. 0x47814940).
    Hidden/unnamed settings are refused unless allow_unnamed=true. Requires Administrator."""
    nv = _nv()
    sid = _resolve_setting_id(setting)
    sname = nv.setting_name(sid)
    if not sname and not allow_unnamed:
        raise ValueError(f"Setting 0x{sid:08X} has no driver display name (hidden or unknown). "
                         "Refusing to write it; pass allow_unnamed=true if you are sure of the id.")
    with nv.session(save=True) as s:
        p, name = _resolve_profile(s, target, create_if_missing)
        before = s.get(p, sid)
        s.set_dword(p, sid, value)
        after = s.get(p, sid)
    return {
        "profile": name,
        "id": f"0x{sid:08X}",
        "name": sname or "(unnamed)",
        "before": before.as_dict()["value"] if before else "not set",
        "after": after.as_dict()["value"] if after else None,
        "meaning": describe_value(sid, value),
        "saved": True,
    }


@mcp.tool()
def reset_setting(target: str, setting: str) -> dict:
    """Remove a user override from the profile for `target`, restoring NVIDIA's default. Requires Administrator."""
    sid = _resolve_setting_id(setting)
    with _nv().session(save=True) as s:
        p, name = _resolve_profile(s, target)
        removed = s.reset(p, sid)
    return {"profile": name, "id": f"0x{sid:08X}", "name": _nv().setting_name(sid),
            "reset": removed, "note": None if removed else "Setting was not overridden on this profile."}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
