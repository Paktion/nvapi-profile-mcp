# nvapi-profile-mcp

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant read and change **NVIDIA driver per-game settings**, the same database the NVIDIA Control Panel's *Manage 3D settings → Program Settings* page edits.

It talks to the driver directly through NVAPI's driver-settings (DRS) API using `ctypes`. No NVIDIA Profile Inspector, no extra binaries, no registry hacks.

> Windows only. Needs an NVIDIA GPU and display driver (`nvapi64.dll` ships with it).

## Tools

| Tool | What it does |
|---|---|
| `driver_info` | Driver version and branch |
| `search_settings(query)` | Lists every setting the driver has a name for (e.g. `"sync"`, `"latency"`, `"power"`), with known values |
| `get_profile(target)` | Shows which profile applies to a game and every setting stored on it |
| `get_setting(target, setting)` | Reads one setting |
| `set_setting(target, setting, value)` | Writes a DWORD setting and saves it to the driver |
| `reset_setting(target, setting)` | Removes your override so NVIDIA's default applies again |

`target` is an executable name (`"League of Legends.exe"`), `"global"` for the global profile, or `"profile:<name>"`.
`setting` is a hex id (`"0x1057EB71"`) or the driver's exact name (`"Power management mode"`).

### Safety rails
- `set_setting` **refuses hidden/unnamed settings** (ids the driver has no display name for) unless you pass `allow_unnamed=true`. This stops the model from writing a mistyped id.
- Every write returns the **before and after** values, and `reset_setting` undoes any override.
- Only DWORD settings can be written. String and binary settings are reported read-only.
- Games without an NVIDIA profile aren't touched unless you pass `create_if_missing=true`.

## Install

Requires [uv](https://docs.astral.sh/uv/).

**Claude Code** (run the terminal as Administrator if you want writes to work):
```
claude mcp add nvapi-profile -- uvx --from git+https://github.com/Paktion/nvapi-profile-mcp nvapi-profile-mcp
```

**Claude Desktop / other MCP clients**, in the client's JSON config:
```json
{
  "mcpServers": {
    "nvapi-profile": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Paktion/nvapi-profile-mcp", "nvapi-profile-mcp"]
    }
  }
}
```

**From a clone:**
```
git clone https://github.com/Paktion/nvapi-profile-mcp
cd nvapi-profile-mcp
uv run nvapi-profile-mcp
```

> **Administrator:** reading works as a normal user. Saving changes to the driver database generally needs the MCP client (and therefore this server) to run elevated.

## Example prompts
- "What NVIDIA settings are applied to League of Legends?"
- "Set power management to prefer maximum performance for `VALORANT-Win64-Shipping.exe`."
- "Cap `javaw.exe` at 141 FPS."
- "Reset everything I changed on the Cyberpunk profile."

## Handy setting ids

| Setting | Id | Common values |
|---|---|---|
| Power management mode | `0x1057EB71` | `1` prefer max performance, `0` adaptive, `5` normal |
| Vertical Sync | `0x00A879CF` | `0x47814940` force on, `0x08416747` force off, `0x60925292` app-controlled, `0x18888888` Fast Sync |
| Maximum pre-rendered frames | `0x007BA09E` | `1` = Low Latency Mode "On", `0` = app-controlled |
| Frame Rate Limiter | `0x10835002` | FPS number, `0` = off |

Use `search_settings` to discover everything else your driver exposes.

## Development
```
uv sync
uv run pytest
```
The hardware tests only run on Windows with an NVIDIA driver. The write test uses a throwaway profile in an **unsaved** session, so it never changes your real settings.

## How it works
`nvapi64.dll` exports a single function, `nvapi_QueryInterface(id)`, which returns pointers to the real NVAPI functions. This package resolves the DRS functions (`CreateSession`, `LoadSettings`, `FindApplicationByName`, `GetSetting`, `SetSetting`, `SaveSettings`, ...) by id and calls them with hand-laid-out `NVDRS_SETTING_V1` / `NVDRS_PROFILE_V1` / `NVDRS_APPLICATION_V1` buffers.

## License
MIT. Not affiliated with NVIDIA.
