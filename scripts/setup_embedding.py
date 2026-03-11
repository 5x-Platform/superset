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
Script to enable embedding for a Superset dashboard.

Usage:
    python scripts/setup_embedding.py --dashboard-id 1 --allowed-domains localhost:3000
    python scripts/setup_embedding.py --dashboard-id 1  # Allow all domains
    python scripts/setup_embedding.py --list  # List all embedded dashboards

Requires: requests (pip install requests)
"""

import argparse
import json
import sys

import requests


SUPERSET_URL = "http://localhost:8088"
USERNAME = "admin"
PASSWORD = "admin"


def get_session():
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
    session.headers.update({"X-CSRFToken": csrf_token})

    # Get the Referer for CSRF
    session.headers.update({"Referer": SUPERSET_URL})

    return session


def enable_embedding(dashboard_id: int, allowed_domains: list[str] | None = None):
    """Enable embedding for a dashboard."""
    session = get_session()

    resp = session.post(
        f"{SUPERSET_URL}/api/v1/dashboard/{dashboard_id}/embedded",
        json={"allowed_domains": allowed_domains or []},
    )

    if resp.status_code == 200:
        data = resp.json()["result"]
        print(f"Embedding enabled for dashboard {dashboard_id}")
        print(f"  Embedded UUID: {data['uuid']}")
        print(f"  Allowed domains: {data.get('allowed_domains', []) or ['(all)']}")
        print(f"\nEmbed URL: {SUPERSET_URL}/embedded/{data['uuid']}")
        print(f"\nTo generate a guest token, POST to:")
        print(f"  {SUPERSET_URL}/api/v1/security/guest_token/")
        print(f"  Body: {json.dumps({'user': {'username': 'guest'}, 'resources': [{'type': 'dashboard', 'id': data['uuid']}], 'rls': []}, indent=2)}")
        return data
    else:
        print(f"Error enabling embedding: {resp.status_code}")
        print(resp.text)
        return None


def list_dashboards():
    """List all dashboards with their embedding status."""
    session = get_session()

    resp = session.get(f"{SUPERSET_URL}/api/v1/dashboard/?q=(page_size:100)")
    resp.raise_for_status()
    dashboards = resp.json()["result"]

    print(f"{'ID':>4}  {'Title':<40}  {'Embedded UUID':<38}  Status")
    print("-" * 130)

    for d in dashboards:
        dash_id = d["id"]
        title = d.get("dashboard_title", "Untitled")[:40]

        # Check embedding status
        embed_resp = session.get(f"{SUPERSET_URL}/api/v1/dashboard/{dash_id}/embedded")
        if embed_resp.status_code == 200:
            embed_data = embed_resp.json().get("result", {})
            uuid = embed_data.get("uuid", "N/A")
            print(f"{dash_id:>4}  {title:<40}  {uuid:<38}  Embedded")
        else:
            print(f"{dash_id:>4}  {title:<40}  {'—':<38}  Not embedded")


def get_guest_token(embedded_uuid: str, rls_rules: list | None = None):
    """Generate a guest token for an embedded dashboard."""
    session = get_session()

    resp = session.post(
        f"{SUPERSET_URL}/api/v1/security/guest_token/",
        json={
            "user": {"username": "guest", "first_name": "Guest", "last_name": "User"},
            "resources": [{"type": "dashboard", "id": embedded_uuid}],
            "rls": rls_rules or [],
        },
    )

    if resp.status_code == 200:
        token = resp.json()["token"]
        print(f"Guest token generated successfully:")
        print(f"  Token: {token[:50]}...")
        print(f"  Use header: X-GuestToken: {token[:50]}...")
        return token
    else:
        print(f"Error generating guest token: {resp.status_code}")
        print(resp.text)
        return None


def main():
    parser = argparse.ArgumentParser(description="Manage Superset dashboard embedding")
    parser.add_argument("--list", action="store_true", help="List all dashboards")
    parser.add_argument("--dashboard-id", type=int, help="Dashboard ID to embed")
    parser.add_argument(
        "--allowed-domains", nargs="*", default=None,
        help="Allowed domains for embedding (empty = all domains)"
    )
    parser.add_argument(
        "--guest-token", type=str,
        help="Generate guest token for this embedded UUID"
    )
    parser.add_argument("--url", default=SUPERSET_URL, help="Superset URL")
    parser.add_argument("--username", default=USERNAME, help="Admin username")
    parser.add_argument("--password", default=PASSWORD, help="Admin password")

    args = parser.parse_args()

    global SUPERSET_URL, USERNAME, PASSWORD
    SUPERSET_URL = args.url
    USERNAME = args.username
    PASSWORD = args.password

    if args.list:
        list_dashboards()
    elif args.guest_token:
        get_guest_token(args.guest_token)
    elif args.dashboard_id:
        enable_embedding(args.dashboard_id, args.allowed_domains)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
