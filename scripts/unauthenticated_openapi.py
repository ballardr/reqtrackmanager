#!/usr/bin/env python3
"""
Script: unauthenticated_openapi

Reduces an OpenAPI description to the operations that take a request without a bearer token.

Responsibilities:
- Read a description from a URL and keep the operations that declare no security requirement (sign-in, single sign-on,
  public pages, probes, and SCIM, which checks its own credential).
- Write it as a file the dynamic scan attacks, with the server address the scanner calls.

Design decisions:
- The dynamic scan does not sign in, so on any other operation an attack ends at the sign-in check. Leaving those out keeps
  the time of the scan independent of how many routes the product has; `backend/tests/test_route_access_walk.py` proves
  that they refuse such a caller.
- A description with no such operation is an error: the scan would pass without attacking anything.

Dependencies: the Python standard library.
Used by: `.github/workflows/dynamic-scan.yml`.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

METHODS = {"get", "post", "put", "patch", "delete"}


def reduce(description: dict[str, Any], server: str) -> dict[str, Any]:
    """Returns the description with only the operations that need no bearer token.

    Args:
        description: The parsed OpenAPI description.
        server: The address the scanner calls.

    Returns:
        A copy whose `paths` hold those operations and whose `servers` names `server`.

    Raises:
        ValueError: No operation remains.
    """
    default = description.get("security")
    paths: dict[str, Any] = {}
    for path, item in description["paths"].items():
        kept = {key: value for key, value in item.items() if key not in METHODS or not value.get("security", default)}
        if METHODS & kept.keys():
            paths[path] = kept
    if not paths:
        raise ValueError("The API description has no operation that takes a request without a bearer token.")
    return {**description, "servers": [{"url": server}], "paths": paths}


def main(argv: list[str] | None = None) -> int:
    """Writes the reduced description of a running server.

    Args:
        argv: Command-line arguments (`server`, `output`); `sys.argv` when omitted.

    Returns:
        0 when the file is written, 1 when no operation remains.
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("server", help="address of the running server, such as http://localhost:8000")
    parser.add_argument("output", type=Path, help="file to write")
    args = parser.parse_args(argv)
    with urllib.request.urlopen(f"{args.server}/openapi.json", timeout=60) as response:
        description = json.load(response)
    try:
        reduced = reduce(description, args.server)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(reduced), encoding="utf-8")
    count = sum(len(METHODS & item.keys()) for item in reduced["paths"].values())
    print(f"{count} operations take a request without a bearer token.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
