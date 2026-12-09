#!/usr/bin/env python3
import json
import os
import socket
import subprocess
import sys
from typing import Any, Optional

TOC_LABEL_PREFIX = "TOC · "


def toc_label_for(pane_id: str) -> str:
    return f"{TOC_LABEL_PREFIX}{pane_id}"


def is_toc_label(label: Optional[str]) -> bool:
    if not label:
        return False
    return label == "TOC Panel" or label.startswith(TOC_LABEL_PREFIX)


def socket_call(method: str, params: dict[str, Any]) -> dict[str, Any]:
    sock_path = os.environ.get("HERDR_SOCKET_PATH")
    if not sock_path:
        raise RuntimeError("HERDR_SOCKET_PATH is not set")

    req = {"id": f"sidebar_toggle:{method}", "method": method, "params": params}
    payload = (json.dumps(req) + "\n").encode("utf-8")

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(sock_path)
        s.sendall(payload)
        chunks = []
        while True:
            data = s.recv(65536)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break

    raw = b"".join(chunks).decode("utf-8", errors="replace").splitlines()[0]
    resp = json.loads(raw)
    if "error" in resp and resp["error"]:
        raise RuntimeError(f"{method} failed: {resp['error']}")
    return resp.get("result", {})


def resolve_caller_context() -> tuple[str, str]:
    ctx_raw = os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "")
    target_pane_id = ""
    tab_id = ""

    if ctx_raw:
        try:
            ctx = json.loads(ctx_raw)
            target_pane_id = ctx.get("focused_pane_id") or ctx.get("pane_id") or ""
            tab_id = ctx.get("focused_tab_id") or ctx.get("tab_id") or ""
            if not target_pane_id and isinstance(ctx.get("pane"), dict):
                target_pane_id = ctx["pane"].get("pane_id", "")
            if not tab_id and isinstance(ctx.get("tab"), dict):
                tab_id = ctx["tab"].get("tab_id", "")
        except Exception:
            pass

    if not target_pane_id:
        target_pane_id = os.environ.get("HERDR_PANE_ID", "")
    if not tab_id:
        tab_id = os.environ.get("HERDR_TAB_ID", "")

    if not target_pane_id or not tab_id:
        res = socket_call("pane.current", {})
        pane = res.get("pane", {})
        target_pane_id = target_pane_id or pane.get("pane_id", "")
        tab_id = tab_id or pane.get("tab_id", "")

    return target_pane_id, tab_id


def extract_opened_pane_id(res: dict[str, Any]) -> str:
    plugin_pane = res.get("plugin_pane") or {}
    pane = plugin_pane.get("pane") or res.get("pane") or {}
    return pane.get("pane_id", "")


def find_existing_sidebars_for_pane(target_pane_id: str) -> list[str]:
    expected_label = toc_label_for(target_pane_id)
    matches: list[str] = []
    try:
        res = socket_call("pane.list", {})
        panes = res.get("panes", [])
        # 1. If the user is currently focused on a TOC panel itself, close it.
        for p in panes:
            if p.get("pane_id") == target_pane_id and is_toc_label(p.get("label")):
                return [target_pane_id]
        # 2. Otherwise collect all TOC panels specifically attached to target_pane_id.
        for p in panes:
            if p.get("label") == expected_label and p.get("pane_id"):
                matches.append(p["pane_id"])
    except Exception:
        pass
    return matches


def main() -> int:
    herdr = os.environ.get("HERDR_BIN_PATH", "herdr")
    plugin_id = os.environ.get("HERDR_PLUGIN_ID", "conversation-toc")

    target_pane_id, tab_id = resolve_caller_context()
    if not target_pane_id or not tab_id:
        print("Error: Could not resolve active pane and tab.", file=sys.stderr)
        return 1

    # If one or more TOC panels are already open for this specific pane (or focused) -> CLOSE THEM
    existing_sidebar_ids = find_existing_sidebars_for_pane(target_pane_id)
    if existing_sidebar_ids:
        for sid in existing_sidebar_ids:
            try:
                socket_call("pane.close", {"pane_id": sid})
            except Exception:
                subprocess.run([herdr, "pane", "close", sid], check=False)
        return 0

    # Otherwise -> OPEN a new TOC panel split right of target_pane_id
    open_params = {
        "plugin_id": plugin_id,
        "entrypoint": "sidebar",
        "placement": "split",
        "direction": "right",
        "target_pane_id": target_pane_id,
        "focus": False,
        "env": {
            "TOC_TARGET_PANE_ID": target_pane_id,
            "TOC_TAB_ID": tab_id,
        },
    }

    sidebar_pane_id = ""
    try:
        res = socket_call("plugin.pane.open", open_params)
        sidebar_pane_id = extract_opened_pane_id(res)
    except Exception:
        cmd = [
            herdr,
            "plugin",
            "pane",
            "open",
            "--plugin",
            plugin_id,
            "--entrypoint",
            "sidebar",
            "--placement",
            "split",
            "--direction",
            "right",
            "--target-pane",
            target_pane_id,
            "--no-focus",
            "--env",
            f"TOC_TARGET_PANE_ID={target_pane_id}",
            "--env",
            f"TOC_TAB_ID={tab_id}",
        ]
        subprocess.run(cmd, check=False)

    # Tag the sidebar pane with its target pane ID so multiple panes in one tab can each have their own TOC
    if sidebar_pane_id:
        try:
            socket_call("pane.rename", {"pane_id": sidebar_pane_id, "label": toc_label_for(target_pane_id)})
        except Exception:
            pass

    # Resize so conversation pane is wider (~70%) and sidebar is ~30%
    try:
        socket_call("pane.resize", {"pane_id": target_pane_id, "direction": "right", "amount": 0.18})
    except Exception:
        subprocess.run(
            [herdr, "pane", "resize", "--pane", target_pane_id, "--direction", "right", "--amount", "0.18"],
            check=False,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
