"""Local CLI to issue HMAC-signed SheetSnap Pro keys for domestic/early-bird buyers.

Reads PRO_LICENSE_SECRET from env or GCP Secret Manager (`sheetsnap-license-secret`).
Never commit or expose the secret in public files.
"""

import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.licensing import sign_local_license_key  # noqa: E402


def fetch_secret_from_gcp(project_id: str) -> str:
    env = os.environ.copy()
    gcloud_bin = os.path.expanduser("~/google-cloud-sdk/bin")
    if os.path.isdir(gcloud_bin):
        env["PATH"] = f"{gcloud_bin}:{env.get('PATH', '')}"
    return subprocess.check_output(
        [
            "gcloud",
            "secrets",
            "versions",
            "access",
            "latest",
            "--secret=sheetsnap-license-secret",
            f"--project={project_id}",
        ],
        env=env,
        text=True,
    ).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Issue a SheetSnap Pro activation key")
    parser.add_argument("--plan", default="MONTHLY", help="Plan label, e.g. MONTHLY or YEARLY")
    parser.add_argument("--days", type=int, default=31, help="Validity period in days from today")
    parser.add_argument("--project", default="selfprofit-563487", help="GCP project holding the secret")
    args = parser.parse_args()

    secret = os.environ.get("PRO_LICENSE_SECRET") or fetch_secret_from_gcp(args.project)
    exp_date = (datetime.now(timezone.utc) + timedelta(days=args.days)).strftime("%Y%m%d")
    key = sign_local_license_key(secret=secret, plan=args.plan, expires_yyyymmdd=exp_date)
    print(key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
