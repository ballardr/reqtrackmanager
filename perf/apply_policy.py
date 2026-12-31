"""
Module: perf.apply_policy

Puts one of the governance policies of `datasets/profiles.yaml` in force over the restored dataset. Runs inside the
performance stack's backend container (`PERF_STACK=1`, this directory mounted at `/perf`), after `prepare_run.py`.

Responsibilities:
- Read the policy's size and reach, sign in as each generated organisation's administrator and have the application import it
  (`services.perf_dataset.policies.apply_policy`); print what is in force as JSON on stdout.

Design decisions:
- Refuses to run outside the performance stack, exactly as the generator does.
- Credentials come from the container's environment, never the command line.

Dependencies: the backend image (`app.*`), PyYAML, httpx.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.environ.get("PERF_APP_DIR", "/app"))

import httpx  # noqa: E402
import yaml  # noqa: E402

DEFAULT_PROFILES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datasets", "profiles.yaml")
API = "http://127.0.0.1:8000"


def main(argv: list[str] | None = None) -> int:
    """Applies the policy; returns the process exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--policy", required=True)
    parser.add_argument("--profiles", default=DEFAULT_PROFILES)
    args = parser.parse_args(argv)

    from app.database import SessionLocal
    from app.services.perf_dataset.build import RefusedToRun, require_perf_stack
    from app.services.perf_dataset.policies import OrgApi, PolicyError, apply_policy, policy_request
    from app.services.perf_dataset.skeleton import sign_in, user_email
    from app.services.perf_dataset.spec import ProfileError

    try:
        require_perf_stack()
        with open(args.profiles) as handle:
            request = policy_request(yaml.safe_load(handle), args.policy)
    except (RefusedToRun, ProfileError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    started = time.monotonic()
    db = SessionLocal()
    try:
        with httpx.Client(base_url=API, timeout=300) as client:

            def api_for(organisation, position: int) -> OrgApi:
                headers = sign_in(client, user_email(position, 0), os.environ["PERF_USER_PASSWORD"])
                return OrgApi(client, headers, str(organisation.id))

            result = apply_policy(db, api_for, request)
    except PolicyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    json.dump({**result, "seconds": round(time.monotonic() - started, 1)}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
