"""Human-readable values for common NVIDIA driver settings (from NvApiDriverSettings.h)."""

from __future__ import annotations

KNOWN_VALUES: dict[int, dict[int, str]] = {
    # Power management mode (PREFERRED_PSTATE_ID)
    0x1057EB71: {
        0: "Adaptive",
        1: "Prefer maximum performance",
        2: "Driver controlled",
        3: "Prefer consistent performance",
        4: "Prefer minimum power",
        5: "Optimal power / Normal",
    },
    # Vertical Sync (VSYNCMODE_ID)
    0x00A879CF: {
        0x60925292: "Use the 3D application setting",
        0x08416747: "Force off",
        0x47814940: "Force on",
        0x32610244: "Flip interval 2",
        0x71271021: "Flip interval 3",
        0x13245256: "Flip interval 4",
        0x18888888: "Fast Sync",
    },
    # Maximum pre-rendered frames (PRERENDERLIMIT_ID) - 0 = app controlled, 1 = Low Latency Mode "On"
    0x007BA09E: {0: "Use the 3D application setting", 1: "1 frame (Low Latency Mode: On)", 2: "2 frames", 3: "3 frames", 4: "4 frames"},
    # Frame Rate Limiter (FRL_FPS_ID): value = fps cap, 0 = off
    0x10835002: {0: "Off"},
}


def known_values_for(setting_id: int) -> dict[str, str] | None:
    table = KNOWN_VALUES.get(setting_id)
    if not table:
        return None
    return {f"0x{v:08X}" if v > 0xFF else str(v): label for v, label in table.items()}


def describe_value(setting_id: int, value: int) -> str | None:
    if setting_id == 0x10835002 and value:
        return f"Cap at {value} FPS"
    return KNOWN_VALUES.get(setting_id, {}).get(value)
