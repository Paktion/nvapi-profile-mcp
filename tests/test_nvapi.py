import os
import sys

import pytest

from nvapi_profile_mcp import nvapi
from nvapi_profile_mcp.known_values import describe_value, known_values_for


def test_struct_versions_match_nvapi_headers():
    # NVDRS_SETTING_VER1 / NVDRS_PROFILE_VER1 / NVDRS_APPLICATION_VER_V1 from nvapi.h
    assert nvapi.make_version(nvapi.SETTING_SIZE, 1) == 0x13020
    assert nvapi.make_version(nvapi.PROFILE_SIZE, 1) == 0x11014
    assert nvapi.make_version(nvapi.APP_V1_SIZE, 1) == 0x13008


def test_known_values():
    assert describe_value(0x1057EB71, 1) == "Prefer maximum performance"
    assert describe_value(0x00A879CF, 0x47814940) == "Force on"
    assert describe_value(0x10835002, 237) == "Cap at 237 FPS"
    assert known_values_for(0xDEADBEEF) is None


needs_nvidia = pytest.mark.skipif(
    sys.platform != "win32" or not os.path.exists(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvapi64.dll")),
    reason="requires Windows with an NVIDIA driver",
)


@needs_nvidia
def test_read_only_against_real_driver():
    nv = nvapi.Nvapi()
    assert nv.driver_version()["driver_version"]
    ids = nv.available_setting_ids()
    assert 0x1057EB71 in ids
    assert nv.setting_name(0x1057EB71) == "Power management mode"
    assert nv.setting_id("Power management mode") == 0x1057EB71
    with nv.session() as s:
        base = s.base_profile()
        assert s.profile_info(base).name
        s.settings(base)  # must not raise


@needs_nvidia
def test_create_set_reset_delete_roundtrip():
    """Uses a throwaway profile so no real game settings are touched. Needs Administrator to save."""
    nv = nvapi.Nvapi()
    exe = "nvapi-profile-mcp-selftest.exe"
    with nv.session() as s:  # not saved: everything is discarded when the session closes
        p = s.profile_for_exe(exe) or s.create_profile_for_exe(exe)
        s.set_dword(p, 0x1057EB71, 1)
        assert s.get(p, 0x1057EB71).value == 1
        assert s.reset(p, 0x1057EB71)
        assert s.get(p, 0x1057EB71) is None or s.get(p, 0x1057EB71).is_driver_default
        s.delete_profile(p)
        assert s.profile_for_exe(exe) is None
