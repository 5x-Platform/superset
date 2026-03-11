#!/usr/bin/env python3
# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""
Dashboard Version Control - Export/Import for Git-based dashboard management.

This script enables a PR-based workflow for Superset dashboards:
  1. Export dashboards to YAML files (stored in git)
  2. Review changes via Pull Requests
  3. Import dashboards from YAML files (deploy from git)

Usage:
    # Export all dashboards to a directory
    python scripts/dashboard_version_control.py export --output-dir ./dashboard_exports

    # Export specific dashboards
    python scripts/dashboard_version_control.py export --dashboard-ids 1 2 3 --output-dir ./dashboard_exports

    # Import dashboards from a directory
    python scripts/dashboard_version_control.py import --input-dir ./dashboard_exports

    # Diff: show what would change on import
    python scripts/dashboard_version_control.py diff --input-dir ./dashboard_exports

Requires: requests (pip install requests)
"""

import argparse
import io
import json
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import requests


SUPERSET_URL = "http://localhost:8088"
USERNAME = "admin"
PASSWORD = "admin"


def get_session() -> requests.Session:
    """Create an authenticated requests session with CSRF token."""
    session = requests.Session()

    # Login
    login_resp = session.post(
        f"{SUPERSET_URL}/api/v1/security/login",
        json={"username": USERNAME, "password": PASSWORD, "provider": "db", "refresh": True},
    )
    login_resp.raise_for_status()
    access_token = login_resp.json()["access_token"]
    session.headers.update({"Authorization": f"Bearer {access_token}"})

    # Get CSRF token
    csrf_resp = session.get(f"{SUPERSET_URL}/api/v1/security/csrf_token/")
    csrf_resp.raise_for_status()
    csrf_token = csrf_resp.json()["result"]
    session.headers.update({"X-CSRFToken": csrf_token, "Referer": SUPERSET_URL})

    return session


def export_dashboards(output_dir: str, dashboard_ids: list[int] | None = None):
    """Export dashboards to a directory as individual YAML files."""
    session = get_session()
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # Get list of dashboards
    if dashboard_ids:
        ids_param = ",".join(str(i) for i in dashboard_ids)
    else:
        # Get all dashboard IDs
        resp = session.get(f"{SUPERSET_URL}/api/v1/dashboard/?q=(page_size:1000)")
        resp.raise_for_status()
        dashboard_ids = [d["id"] for d in resp.json()["result"]]
        if not dashboard_ids:
            print("No dashboards found to export.")
            return

    ids_rison = f'({",".join(str(i) for i in dashboard_ids)})'
    print(f"Exporting {len(dashboard_ids)} dashboard(s)...")

    # Download the ZIP export
    resp = session.get(
        f"{SUPERSET_URL}/api/v1/dashboard/export/?q={ids_rison}"
    )
    if resp.status_code != 200:
        print(f"Export failed: {resp.status_code}")
        print(resp.text[:500])
        return

    # Extract ZIP contents to the output directory
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue

            # Remove the top-level export directory prefix
            parts = info.filename.split("/", 1)
            if len(parts) > 1:
                relative_path = parts[1]
            else:
                relative_path = parts[0]

            dest = output_path / relative_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info))
            print(f"  Exported: {relative_path}")

    # Write a manifest with export metadata
    manifest = {
        "exported_at": datetime.utcnow().isoformat(),
        "superset_url": SUPERSET_URL,
        "dashboard_ids": dashboard_ids,
        "file_count": len(list(output_path.rglob("*.yaml"))),
    }
    manifest_path = output_path / "export_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    print(f"\nExport complete! {manifest['file_count']} YAML files written to {output_dir}/")
    print(f"Manifest: {manifest_path}")


def import_dashboards(input_dir: str, overwrite: bool = True):
    """Import dashboards from a directory of YAML files."""
    session = get_session()
    input_path = Path(input_dir)

    if not input_path.exists():
        print(f"Error: Directory {input_dir} does not exist.")
        return

    # Create a ZIP file in memory from the directory contents
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(input_path.rglob("*.yaml")):
            relative = file_path.relative_to(input_path)
            zf.writestr(str(relative), file_path.read_bytes())
            print(f"  Packaging: {relative}")

    zip_buffer.seek(0)

    # Upload the ZIP file
    print(f"\nImporting dashboards (overwrite={overwrite})...")
    resp = session.post(
        f"{SUPERSET_URL}/api/v1/dashboard/import/",
        files={"formData": ("import.zip", zip_buffer, "application/zip")},
        data={"overwrite": str(overwrite).lower()},
    )

    if resp.status_code == 200:
        print("Import successful!")
        result = resp.json()
        if "message" in result:
            print(f"  Message: {result['message']}")
    else:
        print(f"Import failed: {resp.status_code}")
        try:
            error_data = resp.json()
            if "errors" in error_data:
                for err in error_data["errors"]:
                    print(f"  Error: {err.get('message', err)}")
            else:
                print(f"  Response: {json.dumps(error_data, indent=2)[:500]}")
        except Exception:
            print(f"  Response: {resp.text[:500]}")


def diff_dashboards(input_dir: str):
    """Show what dashboards exist in the export directory."""
    input_path = Path(input_dir)

    if not input_path.exists():
        print(f"Error: Directory {input_dir} does not exist.")
        return

    dashboard_files = sorted(input_path.glob("dashboards/*.yaml"))
    chart_files = sorted(input_path.glob("charts/*.yaml"))
    dataset_files = sorted(input_path.glob("datasets/**/*.yaml"))
    database_files = sorted(input_path.glob("databases/*.yaml"))

    print("Dashboard Export Contents:")
    print(f"  Dashboards: {len(dashboard_files)}")
    for f in dashboard_files:
        print(f"    - {f.name}")
    print(f"  Charts: {len(chart_files)}")
    for f in chart_files:
        print(f"    - {f.name}")
    print(f"  Datasets: {len(dataset_files)}")
    for f in dataset_files:
        print(f"    - {f.name}")
    print(f"  Databases: {len(database_files)}")
    for f in database_files:
        print(f"    - {f.name}")

    # Check manifest
    manifest_path = input_path / "export_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        print(f"\n  Exported at: {manifest.get('exported_at', 'unknown')}")
        print(f"  Source: {manifest.get('superset_url', 'unknown')}")


def main():
    parser = argparse.ArgumentParser(
        description="Dashboard Version Control - Git-based dashboard management"
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Export command
    export_parser = subparsers.add_parser("export", help="Export dashboards to YAML")
    export_parser.add_argument(
        "--output-dir", required=True, help="Output directory for exports"
    )
    export_parser.add_argument(
        "--dashboard-ids", nargs="*", type=int,
        help="Specific dashboard IDs to export (default: all)"
    )

    # Import command
    import_parser = subparsers.add_parser("import", help="Import dashboards from YAML")
    import_parser.add_argument(
        "--input-dir", required=True, help="Directory containing YAML exports"
    )
    import_parser.add_argument(
        "--no-overwrite", action="store_true",
        help="Do not overwrite existing dashboards"
    )

    # Diff command
    diff_parser = subparsers.add_parser("diff", help="Show export contents")
    diff_parser.add_argument(
        "--input-dir", required=True, help="Directory containing YAML exports"
    )

    # Global options
    for sub in [export_parser, import_parser, diff_parser]:
        sub.add_argument("--url", default=SUPERSET_URL, help="Superset URL")
        sub.add_argument("--username", default=USERNAME, help="Admin username")
        sub.add_argument("--password", default=PASSWORD, help="Admin password")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    global SUPERSET_URL, USERNAME, PASSWORD
    SUPERSET_URL = args.url
    USERNAME = args.username
    PASSWORD = args.password

    if args.command == "export":
        export_dashboards(args.output_dir, args.dashboard_ids)
    elif args.command == "import":
        import_dashboards(args.input_dir, not args.no_overwrite)
    elif args.command == "diff":
        diff_dashboards(args.input_dir)


if __name__ == "__main__":
    main()
