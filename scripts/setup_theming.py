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
Custom Theming Setup Script for Superset.

Creates and manages custom themes via the Superset API.
Themes control the look and feel of the entire application,
including colors, fonts, and component styles.

Usage:
    python scripts/setup_theming.py --create-theme "Corporate Blue"
    python scripts/setup_theming.py --list-themes
    python scripts/setup_theming.py --set-default "Corporate Blue"

Requires: requests (pip install requests)
"""

import argparse
import json

import requests


SUPERSET_URL = "http://localhost:8088"
USERNAME = "admin"
PASSWORD = "admin"

# Pre-defined theme templates
THEME_TEMPLATES = {
    "corporate_blue": {
        "theme_name": "Corporate Blue",
        "json_data": json.dumps({
            "token": {
                "brandAppName": "Analytics Platform",
                "colorPrimary": "#1a56db",
                "colorLink": "#1a56db",
                "colorError": "#e02424",
                "colorWarning": "#e3a008",
                "colorSuccess": "#057a55",
                "colorInfo": "#1c64f2",
                "fontFamily": "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            },
            "algorithm": "default",
        }),
    },
    "dark_professional": {
        "theme_name": "Dark Professional",
        "json_data": json.dumps({
            "token": {
                "brandAppName": "Analytics Platform",
                "colorPrimary": "#818cf8",
                "colorLink": "#818cf8",
                "colorError": "#f87171",
                "colorWarning": "#fbbf24",
                "colorSuccess": "#34d399",
                "colorInfo": "#60a5fa",
                "colorEditorSelection": "#5c4d1a",
                "fontFamily": "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            },
            "algorithm": "dark",
        }),
    },
    "modern_green": {
        "theme_name": "Modern Green",
        "json_data": json.dumps({
            "token": {
                "brandAppName": "Analytics Platform",
                "colorPrimary": "#059669",
                "colorLink": "#059669",
                "colorError": "#dc2626",
                "colorWarning": "#d97706",
                "colorSuccess": "#16a34a",
                "colorInfo": "#0284c7",
                "fontFamily": "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            },
            "algorithm": "default",
        }),
    },
}


def get_session():
    """Create an authenticated requests session."""
    session = requests.Session()
    login_resp = session.post(
        f"{SUPERSET_URL}/api/v1/security/login",
        json={"username": USERNAME, "password": PASSWORD, "provider": "db", "refresh": True},
    )
    login_resp.raise_for_status()
    access_token = login_resp.json()["access_token"]
    session.headers.update({"Authorization": f"Bearer {access_token}"})

    csrf_resp = session.get(f"{SUPERSET_URL}/api/v1/security/csrf_token/")
    csrf_resp.raise_for_status()
    csrf_token = csrf_resp.json()["result"]
    session.headers.update({"X-CSRFToken": csrf_token, "Referer": SUPERSET_URL})

    return session


def list_themes():
    """List all available themes."""
    session = get_session()
    resp = session.get(f"{SUPERSET_URL}/api/v1/theme/?q=(page_size:100)")

    if resp.status_code == 200:
        themes = resp.json().get("result", [])
        if not themes:
            print("No custom themes found.")
            print("\nAvailable templates to create:")
            for key, tmpl in THEME_TEMPLATES.items():
                print(f"  - {key}: {tmpl['theme_name']}")
            return

        print(f"{'ID':>4}  {'Name':<30}  {'System':>8}  {'Default':>8}")
        print("-" * 60)
        for t in themes:
            name = t.get("theme_name", "Untitled")
            is_sys = "Yes" if t.get("is_system") else "No"
            is_def = "Yes" if t.get("is_system_default") else "No"
            print(f"{t['id']:>4}  {name:<30}  {is_sys:>8}  {is_def:>8}")
    else:
        print(f"Error listing themes: {resp.status_code}")
        print(f"This might mean the Theme API is not available in this version.")
        print(f"\nYou can still customize themes via superset_config.py:")
        print(f"  THEME_DEFAULT, THEME_DARK, EXTRA_CATEGORICAL_COLOR_SCHEMES")


def create_theme(template_name: str):
    """Create a theme from a template."""
    if template_name not in THEME_TEMPLATES:
        print(f"Unknown template: {template_name}")
        print(f"Available templates: {', '.join(THEME_TEMPLATES.keys())}")
        return

    template = THEME_TEMPLATES[template_name]
    session = get_session()

    resp = session.post(
        f"{SUPERSET_URL}/api/v1/theme/",
        json=template,
    )

    if resp.status_code in (200, 201):
        data = resp.json()
        print(f"Theme '{template['theme_name']}' created successfully!")
        print(f"  ID: {data.get('id', 'N/A')}")
    else:
        print(f"Error creating theme: {resp.status_code}")
        print(resp.text[:500])


def set_default_theme(theme_id: int):
    """Set a theme as the system default."""
    session = get_session()

    resp = session.post(
        f"{SUPERSET_URL}/api/v1/theme/set_system_default/",
        json={"id": theme_id},
    )

    if resp.status_code == 200:
        print(f"Theme {theme_id} set as system default!")
    else:
        print(f"Error setting default theme: {resp.status_code}")
        print(resp.text[:500])


def main():
    parser = argparse.ArgumentParser(description="Manage Superset themes")
    parser.add_argument("--list-themes", action="store_true", help="List all themes")
    parser.add_argument("--create-theme", type=str, help="Create a theme from template")
    parser.add_argument("--set-default", type=int, help="Set theme ID as default")
    parser.add_argument("--url", default=SUPERSET_URL, help="Superset URL")
    parser.add_argument("--username", default=USERNAME, help="Username")
    parser.add_argument("--password", default=PASSWORD, help="Password")

    args = parser.parse_args()

    global SUPERSET_URL, USERNAME, PASSWORD
    SUPERSET_URL = args.url
    USERNAME = args.username
    PASSWORD = args.password

    if args.list_themes:
        list_themes()
    elif args.create_theme:
        create_theme(args.create_theme)
    elif args.set_default is not None:
        set_default_theme(args.set_default)
    else:
        parser.print_help()
        print("\n\nPre-defined theme templates:")
        for key, tmpl in THEME_TEMPLATES.items():
            data = json.loads(tmpl["json_data"])
            print(f"\n  {key} ({tmpl['theme_name']}):")
            print(f"    Primary: {data['token'].get('colorPrimary', 'N/A')}")
            print(f"    Algorithm: {data.get('algorithm', 'default')}")


if __name__ == "__main__":
    main()
