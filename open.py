#!/usr/bin/env python3
import json
import os
import subprocess
import sys


def resolve_pane_id() -> str:
    ctx_raw = os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "")
    if ctx_raw:
        try:
            ctx = json.loads(ctx_raw)
            for key in ("pane_id", "focused_pane_id"):
                val = ctx.get(key)
                if isinstance(val, str) and val:
                    return val
            pane = ctx.get("pane")
            if isinstance(pane, dict) and isinstance(pane.get("pane_id"), str):
                return pane["pane_id"]
        except json.JSONDecodeError:
            pass
    return os.environ.get("HERDR_PANE_ID", "")


def main() -> int:
    herdr = os.environ.get("HERDR_BIN_PATH", "herdr")
    plugin_id = os.environ.get("HERDR_PLUGIN_ID", "conversation-toc")
    pane_id = resolve_pane_id()

    cmd = [herdr, "plugin", "pane", "open", "--plugin", plugin_id, "--entrypoint", "toc"]
    if pane_id:
        cmd.extend(["--env", f"TOC_TARGET_PANE_ID={pane_id}"])

    res = subprocess.run(cmd, text=True)
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
