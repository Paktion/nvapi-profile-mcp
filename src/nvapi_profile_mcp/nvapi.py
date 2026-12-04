"""Minimal ctypes wrapper around the NVIDIA driver settings (DRS) part of NVAPI.

Only what is needed to read and change per-application driver profile settings,
the same database the NVIDIA Control Panel "Manage 3D settings" page edits.

Windows + NVIDIA driver only (loads nvapi64.dll that ships with the driver).
"""

from __future__ import annotations

import ctypes
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

# --- NVAPI function interface IDs (resolved through nvapi_QueryInterface) -------------
_IDS = {
    "Initialize": 0x0150E828,
    "GetErrorMessage": 0x6C2D048C,
    "SYS_GetDriverAndBranchVersion": 0x2926AAAD,
    "DRS_CreateSession": 0x0694D52E,
    "DRS_DestroySession": 0xDAD9CFF8,
    "DRS_LoadSettings": 0x375DBD6B,
    "DRS_SaveSettings": 0xFCBC7E14,
    "DRS_GetBaseProfile": 0xDA8466A0,
    "DRS_FindProfileByName": 0x7E4A9A0B,
    "DRS_FindApplicationByName": 0xEEE566B2,
    "DRS_GetProfileInfo": 0x61CD6FD6,
    "DRS_CreateProfile": 0xCC176068,
    "DRS_DeleteProfile": 0x17093206,
    "DRS_CreateApplication": 0x4347A9DE,
    "DRS_GetSetting": 0x73BF8338,
    "DRS_SetSetting": 0x577DD202,
    "DRS_DeleteProfileSetting": 0xE4A26362,
    "DRS_EnumSettings": 0xAE3039DA,
    "DRS_EnumAvailableSettingIds": 0xF020614A,
    "DRS_GetSettingNameFromId": 0xD61CBE6E,
    "DRS_GetSettingIdFromName": 0xCB7309CD,
}

# --- Struct layouts (bytes). NvAPI_UnicodeString is wchar_t[2048] = 4096 bytes. --------
UNICODE_STRING = 4096
SETTING_SIZE = 12320  # NVDRS_SETTING_V1
PROFILE_SIZE = 4116  # NVDRS_PROFILE_V1
APP_V1_SIZE = 12296  # NVDRS_APPLICATION_V1

# NVDRS_SETTING_V1 field offsets
_S_NAME, _S_ID, _S_TYPE, _S_LOCATION = 4, 4100, 4104, 4108
_S_IS_CURRENT_PREDEFINED, _S_IS_PREDEFINED_VALID = 4112, 4116
_S_PREDEFINED, _S_CURRENT = 4120, 8220

# NVDRS_PROFILE_V1 field offsets
_P_NAME, _P_GPU_SUPPORT, _P_IS_PREDEFINED, _P_NUM_APPS, _P_NUM_SETTINGS = 4, 4100, 4104, 4108, 4112

SETTING_TYPES = {0: "dword", 1: "binary", 2: "string", 3: "wstring"}
SETTING_LOCATIONS = {0: "current_profile", 1: "global_profile", 2: "base_profile", 3: "default"}

NVAPI_OK = 0
NVAPI_SETTING_NOT_FOUND = -160
NVAPI_PROFILE_NOT_FOUND = -163
NVAPI_EXECUTABLE_NOT_FOUND = -166


def make_version(size: int, version: int) -> int:
    """NVAPI MAKE_NVAPI_VERSION(struct, ver) = sizeof(struct) | (ver << 16)."""
    return size | (version << 16)


class NvapiError(RuntimeError):
    def __init__(self, func: str, status: int, message: str = ""):
        self.func, self.status = func, status
        super().__init__(f"{func} failed: {message or 'NVAPI status'} ({status})")


@dataclass
class Setting:
    id: int
    name: str
    type: str
    value: int | str | None
    is_driver_default: bool
    location: str

    def as_dict(self) -> dict:
        return {
            "id": f"0x{self.id:08X}",
            "name": self.name or "(hidden/unnamed setting)",
            "type": self.type,
            "value": f"0x{self.value:08X} ({self.value})" if isinstance(self.value, int) else self.value,
            "is_driver_default": self.is_driver_default,
            "location": self.location,
        }


@dataclass
class ProfileInfo:
    name: str
    is_predefined: bool
    num_apps: int
    num_settings: int


class Nvapi:
    """Thin loader for nvapi64.dll. Create one per process."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("NVAPI is only available on Windows with an NVIDIA driver installed.")
        try:
            self._dll = ctypes.CDLL("nvapi64.dll")
        except OSError as e:
            raise RuntimeError("nvapi64.dll not found - is an NVIDIA display driver installed?") from e
        self._qi = self._dll.nvapi_QueryInterface
        self._qi.restype = ctypes.c_void_p
        self._qi.argtypes = [ctypes.c_uint32]
        self._cache: dict[str, ctypes._CFuncPtr] = {}
        self._call("Initialize", [])

    # -- low level -------------------------------------------------------------------------
    def _fn(self, name: str, argtypes: list):
        key = name + repr(argtypes)
        if key not in self._cache:
            addr = self._qi(_IDS[name])
            if not addr:
                raise RuntimeError(f"NVAPI function {name} is not available in this driver")
            proto = ctypes.CFUNCTYPE(ctypes.c_int32, *argtypes)
            self._cache[key] = proto(addr)
        return self._cache[key]

    def _call(self, name: str, argtypes: list, *args, ok: tuple[int, ...] = (NVAPI_OK,)) -> int:
        status = self._fn(name, argtypes)(*args)
        if status not in ok:
            raise NvapiError(name, status, self.error_message(status))
        return status

    def error_message(self, status: int) -> str:
        buf = ctypes.create_string_buffer(64)
        try:
            self._fn("GetErrorMessage", [ctypes.c_int32, ctypes.c_char_p])(status, buf)
            return buf.value.decode(errors="replace")
        except Exception:
            return ""

    # -- driver ------------------------------------------------------------------------------
    def driver_version(self) -> dict:
        ver = ctypes.c_uint32()
        branch = ctypes.create_string_buffer(64)
        self._call("SYS_GetDriverAndBranchVersion", [ctypes.POINTER(ctypes.c_uint32), ctypes.c_char_p], ctypes.byref(ver), branch)
        v = ver.value
        return {"driver_version": f"{v // 100}.{v % 100:02d}", "branch": branch.value.decode(errors="replace")}

    # -- setting catalogue (no session needed) -------------------------------------------
    def available_setting_ids(self) -> list[int]:
        count = ctypes.c_uint32(8192)
        arr = (ctypes.c_uint32 * count.value)()
        self._call("DRS_EnumAvailableSettingIds", [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)], arr, ctypes.byref(count))
        return list(arr[: count.value])

    def setting_name(self, setting_id: int) -> str:
        """Driver's display name for a setting, or '' for hidden/unnamed settings."""
        buf = ctypes.create_unicode_buffer(UNICODE_STRING // 2)
        status = self._fn("DRS_GetSettingNameFromId", [ctypes.c_uint32, ctypes.c_void_p])(setting_id, buf)
        return buf.value if status == NVAPI_OK else ""

    def setting_id(self, name: str) -> int:
        buf = ctypes.create_unicode_buffer(name, UNICODE_STRING // 2)
        sid = ctypes.c_uint32()
        self._call("DRS_GetSettingIdFromName", [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)], buf, ctypes.byref(sid))
        return sid.value

    @contextmanager
    def session(self, save: bool = False) -> Iterator["Session"]:
        h = ctypes.c_void_p()
        self._call("DRS_CreateSession", [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(h))
        try:
            self._call("DRS_LoadSettings", [ctypes.c_void_p], h)
            s = Session(self, h)
            yield s
            if save:
                self._call("DRS_SaveSettings", [ctypes.c_void_p], h)
        finally:
            self._fn("DRS_DestroySession", [ctypes.c_void_p])(h)


def _setting_buffer() -> ctypes.Array:
    buf = ctypes.create_string_buffer(SETTING_SIZE)
    ctypes.c_uint32.from_buffer(buf, 0).value = make_version(SETTING_SIZE, 1)
    return buf


def _parse_setting(nv: Nvapi, buf, offset: int = 0) -> Setting:
    u32 = lambda off: ctypes.c_uint32.from_buffer(buf, offset + off).value  # noqa: E731
    sid = u32(_S_ID)
    stype = SETTING_TYPES.get(u32(_S_TYPE), str(u32(_S_TYPE)))
    if stype == "dword":
        value: int | str | None = u32(_S_CURRENT)
    elif stype == "wstring":
        value = ctypes.wstring_at(ctypes.addressof(buf) + offset + _S_CURRENT)
    else:
        value = None  # binary / ansi string settings are reported but not decoded
    name = ctypes.wstring_at(ctypes.addressof(buf) + offset + _S_NAME) or nv.setting_name(sid)
    return Setting(sid, name, stype, value, bool(u32(_S_IS_CURRENT_PREDEFINED)), SETTING_LOCATIONS.get(u32(_S_LOCATION), "?"))


class Session:
    def __init__(self, nv: Nvapi, handle: ctypes.c_void_p):
        self.nv, self.h = nv, handle

    # -- profiles -----------------------------------------------------------------------------
    def base_profile(self) -> ctypes.c_void_p:
        p = ctypes.c_void_p()
        self.nv._call("DRS_GetBaseProfile", [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], self.h, ctypes.byref(p))
        return p

    def profile_by_name(self, name: str) -> ctypes.c_void_p | None:
        p = ctypes.c_void_p()
        buf = ctypes.create_unicode_buffer(name, UNICODE_STRING // 2)
        st = self.nv._call("DRS_FindProfileByName", [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
                           self.h, buf, ctypes.byref(p), ok=(NVAPI_OK, NVAPI_PROFILE_NOT_FOUND))
        return p if st == NVAPI_OK else None

    def profile_for_exe(self, exe: str) -> ctypes.c_void_p | None:
        p = ctypes.c_void_p()
        app = ctypes.create_string_buffer(APP_V1_SIZE)
        ctypes.c_uint32.from_buffer(app, 0).value = make_version(APP_V1_SIZE, 1)
        st = self.nv._call("DRS_FindApplicationByName",
                           [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p],
                           self.h, exe, ctypes.byref(p), app, ok=(NVAPI_OK, NVAPI_EXECUTABLE_NOT_FOUND))
        return p if st == NVAPI_OK else None

    def create_profile_for_exe(self, exe: str, profile_name: str | None = None) -> ctypes.c_void_p:
        info = ctypes.create_string_buffer(PROFILE_SIZE)
        ctypes.c_uint32.from_buffer(info, 0).value = make_version(PROFILE_SIZE, 1)
        ctypes.memmove(ctypes.addressof(info) + _P_NAME, ctypes.create_unicode_buffer(profile_name or exe), len(profile_name or exe) * 2)
        p = ctypes.c_void_p()
        self.nv._call("DRS_CreateProfile", [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], self.h, info, ctypes.byref(p))
        app = ctypes.create_string_buffer(APP_V1_SIZE)
        ctypes.c_uint32.from_buffer(app, 0).value = make_version(APP_V1_SIZE, 1)
        ctypes.memmove(ctypes.addressof(app) + 8, ctypes.create_unicode_buffer(exe), len(exe) * 2)  # appName
        self.nv._call("DRS_CreateApplication", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p], self.h, p, app)
        return p

    def delete_profile(self, profile: ctypes.c_void_p) -> None:
        self.nv._call("DRS_DeleteProfile", [ctypes.c_void_p, ctypes.c_void_p], self.h, profile)

    def profile_info(self, profile: ctypes.c_void_p) -> ProfileInfo:
        info = ctypes.create_string_buffer(PROFILE_SIZE)
        ctypes.c_uint32.from_buffer(info, 0).value = make_version(PROFILE_SIZE, 1)
        self.nv._call("DRS_GetProfileInfo", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p], self.h, profile, info)
        u32 = lambda off: ctypes.c_uint32.from_buffer(info, off).value  # noqa: E731
        return ProfileInfo(ctypes.wstring_at(ctypes.addressof(info) + _P_NAME), bool(u32(_P_IS_PREDEFINED)), u32(_P_NUM_APPS), u32(_P_NUM_SETTINGS))

    # -- settings -------------------------------------------------------------------------------
    def settings(self, profile: ctypes.c_void_p) -> list[Setting]:
        n = self.profile_info(profile).num_settings
        if n == 0:
            return []
        arr = ctypes.create_string_buffer(SETTING_SIZE * n)
        for i in range(n):
            ctypes.c_uint32.from_buffer(arr, i * SETTING_SIZE).value = make_version(SETTING_SIZE, 1)
        count = ctypes.c_uint32(n)
        self.nv._call("DRS_EnumSettings", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p],
                      self.h, profile, 0, ctypes.byref(count), arr)
        return [_parse_setting(self.nv, arr, i * SETTING_SIZE) for i in range(count.value)]

    def get(self, profile: ctypes.c_void_p, setting_id: int) -> Setting | None:
        buf = _setting_buffer()
        st = self.nv._call("DRS_GetSetting", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p],
                           self.h, profile, setting_id, buf, ok=(NVAPI_OK, NVAPI_SETTING_NOT_FOUND))
        return _parse_setting(self.nv, buf) if st == NVAPI_OK else None

    def set_dword(self, profile: ctypes.c_void_p, setting_id: int, value: int) -> None:
        buf = _setting_buffer()
        ctypes.c_uint32.from_buffer(buf, _S_ID).value = setting_id
        ctypes.c_uint32.from_buffer(buf, _S_TYPE).value = 0  # NVDRS_DWORD_TYPE
        ctypes.c_uint32.from_buffer(buf, _S_CURRENT).value = value & 0xFFFFFFFF
        self.nv._call("DRS_SetSetting", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p], self.h, profile, buf)

    def reset(self, profile: ctypes.c_void_p, setting_id: int) -> bool:
        st = self.nv._call("DRS_DeleteProfileSetting", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32],
                           self.h, profile, setting_id, ok=(NVAPI_OK, NVAPI_SETTING_NOT_FOUND))
        return st == NVAPI_OK
