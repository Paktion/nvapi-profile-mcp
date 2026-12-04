"""Call the MCP tools in-process (read-only) to check the server against a real driver.

    uv run python examples/smoke_test.py
"""

import asyncio

from nvapi_profile_mcp.server import mcp


def _text(result) -> str:
    prefix = "ERROR: " if getattr(result, "isError", False) else ""
    return prefix + " ".join(getattr(c, "text", "") for c in result.content)


async def main() -> None:
    tools = await mcp.list_tools()
    print("tools:", [t.name for t in tools])
    calls = [
        ("driver_info", {}),
        ("search_settings", {"query": "sync"}),
        ("get_profile", {"target": "League of Legends.exe"}),
        ("get_setting", {"target": "League of Legends.exe", "setting": "Power management mode"}),
    ]
    for name, args in calls:
        print(f"\n== {name}({args})")
        print(_text(await mcp.call_tool(name, args))[:900])

    # The guard should refuse writing an id the driver has no name for (nothing is written).
    try:
        res = await mcp.call_tool("set_setting", {"target": "League of Legends.exe", "setting": "0x0005F543", "value": 2})
        print("\n== unnamed-setting guard:", _text(res)[:200])
    except Exception as e:  # noqa: BLE001
        print("\n== unnamed-setting guard OK (raised):", str(e)[:200])


if __name__ == "__main__":
    asyncio.run(main())
