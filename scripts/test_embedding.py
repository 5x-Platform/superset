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
All-in-one embedding test script.

This script:
1. Lists your dashboards
2. Enables embedding on a chosen dashboard
3. Generates a guest token
4. Starts a local HTTP server serving the test HTML page
5. Opens your browser to test the embedded dashboard

Usage:
    python scripts/test_embedding.py
    python scripts/test_embedding.py --dashboard-id 1
    python scripts/test_embedding.py --dashboard-id 1 --port 3000
"""

import argparse
import http.server
import json
import os
import sys
import textwrap
import threading
import webbrowser

import requests

SUPERSET_URL = "http://localhost:8088"
USERNAME = "admin"
PASSWORD = "admin"


def get_authenticated_session(
    superset_url: str, username: str, password: str
) -> requests.Session:
    """Create an authenticated requests.Session with CSRF token and cookies.

    Uses two auth strategies:
    1. Form-based login at /login/ to establish a proper session cookie
       (needed for GET requests like dashboard list which use cookie auth)
    2. JWT Bearer token from the API login
       (needed for POST requests like guest token generation)
    """
    session = requests.Session()

    # Strategy 1: Form-based web login for session cookie auth
    # First get the login page to obtain the CSRF token from the form
    login_page = session.get(f"{superset_url}/login/")
    csrf_token = None
    # Extract CSRF token from the login form HTML
    import re
    csrf_match = re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"', login_page.text
    )
    if csrf_match:
        csrf_token = csrf_match.group(1)

    if csrf_token:
        # Submit the login form to get an authenticated session cookie
        form_login_resp = session.post(
            f"{superset_url}/login/",
            data={
                "username": username,
                "password": password,
                "csrf_token": csrf_token,
            },
            allow_redirects=True,
        )
        if form_login_resp.status_code == 200:
            print("   Form login: OK (session cookie set)")
        else:
            print(f"   Form login: HTTP {form_login_resp.status_code}")
    else:
        print("   WARNING: Could not extract CSRF token from login form")

    # Strategy 2: API login for Bearer token (needed for guest_token endpoint)
    login_resp = session.post(
        f"{superset_url}/api/v1/security/login",
        json={
            "username": username,
            "password": password,
            "provider": "db",
            "refresh": True,
        },
    )
    login_resp.raise_for_status()
    access_token = login_resp.json()["access_token"]
    session.headers.update({"Authorization": f"Bearer {access_token}"})

    # Get API CSRF token for POST requests
    csrf_resp = session.get(f"{superset_url}/api/v1/security/csrf_token/")
    csrf_resp.raise_for_status()
    api_csrf_token = csrf_resp.json()["result"]
    session.headers.update({
        "X-CSRFToken": api_csrf_token,
        "Referer": superset_url,
    })

    # Verify auth works
    me_resp = session.get(f"{superset_url}/api/v1/me/")
    if me_resp.status_code == 200:
        me_data = me_resp.json().get("result", {})
        if me_data.get("is_anonymous"):
            print("   WARNING: /api/v1/me/ still shows anonymous, but session cookie should work")
        else:
            print(f"   API auth verified: {me_data.get('username', 'unknown')}")

    return session


def list_dashboards(session: requests.Session, superset_url: str) -> list[dict]:
    """List all dashboards. Tries multiple API query formats for compatibility."""
    # Try with RISON query format first
    for query in [
        "?q=(page_size:100)",
        "?q=%7B%22page_size%22%3A100%7D",  # URL-encoded JSON
        "",  # No query param (uses default page size)
    ]:
        resp = session.get(f"{superset_url}/api/v1/dashboard/{query}")
        if resp.status_code == 200:
            data = resp.json()
            dashboards = data.get("result", [])
            if dashboards:
                return dashboards
            print(f"   DEBUG: query '{query}' returned count={data.get('count', 'N/A')}")

    # Fallback: use the non-API endpoint to get dashboard list
    print("   WARNING: Dashboard list API returned 0 results. Trying /api/v1/dashboard/")
    return []


def resolve_dashboard_id(
    session: requests.Session, superset_url: str, dashboard_id_or_uuid: str
) -> int:
    """Resolve a dashboard UUID to its numeric ID. Pass-through if already numeric."""
    try:
        return int(dashboard_id_or_uuid)
    except ValueError:
        pass

    # It's a UUID — search dashboards to find the matching numeric ID
    resp = session.get(f"{superset_url}/api/v1/dashboard/?q=(page_size:100)")
    resp.raise_for_status()
    for d in resp.json()["result"]:
        if d.get("uuid") == dashboard_id_or_uuid:
            return d["id"]

    # Try fetching by slug/uuid directly
    resp2 = session.get(f"{superset_url}/api/v1/dashboard/{dashboard_id_or_uuid}")
    if resp2.status_code == 200:
        return resp2.json()["result"]["id"]

    print(f"   Could not resolve UUID '{dashboard_id_or_uuid}' to a dashboard ID.")
    print("   Available dashboards:")
    for d in resp.json()["result"]:
        print(f"     [{d['id']}] {d.get('dashboard_title', 'N/A')}  uuid={d.get('uuid', 'N/A')}")
    sys.exit(1)


def enable_embedding(
    session: requests.Session, superset_url: str, dashboard_id: int
) -> str:
    """Enable embedding for a dashboard and return the embedded UUID."""
    # Check if already embedded
    check_resp = session.get(
        f"{superset_url}/api/v1/dashboard/{dashboard_id}/embedded"
    )
    if check_resp.status_code == 200:
        result = check_resp.json().get("result")
        if result and result.get("uuid"):
            print(f"  Dashboard {dashboard_id} already embedded: {result['uuid']}")
            return result["uuid"]

    # Enable embedding
    resp = session.post(
        f"{superset_url}/api/v1/dashboard/{dashboard_id}/embedded",
        json={"allowed_domains": []},
    )
    resp.raise_for_status()
    uuid = resp.json()["result"]["uuid"]
    print(f"  Embedding enabled! UUID: {uuid}")
    return uuid


def generate_guest_token(
    session: requests.Session, superset_url: str, embedded_uuids: list[str]
) -> str:
    """Generate a guest token for one or more embedded dashboards.

    Includes both the embedded UUID (for DashboardAccessFilter) and
    the numeric dashboard ID (for has_guest_access fallback).
    """
    # Include embedded UUIDs as resources
    resources = [{"type": "dashboard", "id": uid} for uid in embedded_uuids]

    # Also include numeric dashboard IDs for the security manager's
    # has_guest_access check which compares resource IDs against dashboard.id
    dashboards = list_dashboards(session, superset_url)
    for d in dashboards:
        resources.append({"type": "dashboard", "id": str(d["id"])})

    resp = session.post(
        f"{superset_url}/api/v1/security/guest_token/",
        json={
            "user": {
                "username": "guest",
                "first_name": "Guest",
                "last_name": "User",
            },
            "resources": resources,
            "rls": [],
        },
    )
    if resp.status_code != 200:
        print(f"   Guest token error ({resp.status_code}): {resp.text}")
        resp.raise_for_status()
    return resp.json()["token"]


def enable_all_dashboards_embedding(
    session: requests.Session, superset_url: str
) -> dict[int, str]:
    """Enable embedding on ALL dashboards and return {id: embedded_uuid} mapping."""
    dashboards = list_dashboards(session, superset_url)
    result = {}
    for d in dashboards:
        dash_id = d["id"]
        embedded_uuid = enable_embedding(session, superset_url, dash_id)
        result[dash_id] = embedded_uuid
    return result


def get_dashboard_from_embedded_uuid(
    session: requests.Session, superset_url: str, embedded_uuid: str
) -> dict | None:
    """Look up dashboard info from an embedded UUID by checking each dashboard."""
    # Try to get all dashboards and check their embedded config
    dashboards = list_dashboards(session, superset_url)
    for d in dashboards:
        resp = session.get(f"{superset_url}/api/v1/dashboard/{d['id']}/embedded")
        if resp.status_code == 200:
            result = resp.json().get("result", {})
            if result.get("uuid") == embedded_uuid:
                return d

    # If list_dashboards returned nothing, try brute-force IDs 1-20
    if not dashboards:
        print("   Dashboard list empty, trying IDs 1-20...")
        for i in range(1, 21):
            resp = session.get(f"{superset_url}/api/v1/dashboard/{i}/embedded")
            if resp.status_code == 200:
                result = resp.json().get("result", {})
                if result.get("uuid") == embedded_uuid:
                    # Get dashboard info
                    dash_resp = session.get(f"{superset_url}/api/v1/dashboard/{i}")
                    if dash_resp.status_code == 200:
                        return dash_resp.json().get("result", {"id": i})
                    return {"id": i}
    return None


def generate_guest_token_direct(
    session: requests.Session, superset_url: str, resources: list[dict]
) -> str:
    """Generate a guest token with explicit resources list."""
    resp = session.post(
        f"{superset_url}/api/v1/security/guest_token/",
        json={
            "user": {
                "username": "guest",
                "first_name": "Guest",
                "last_name": "User",
            },
            "resources": resources,
            "rls": [],
        },
    )
    if resp.status_code != 200:
        print(f"   Guest token error ({resp.status_code}): {resp.text}")
        resp.raise_for_status()
    return resp.json()["token"]


def build_test_html(
    superset_url: str,
    embedded_uuid: str,
    guest_token: str,
    dashboard_embed_map: dict[int, str] | None = None,
) -> str:
    """Build the test HTML page with a pre-generated guest token baked in.

    In production, the host app's backend would call the guest_token API
    and pass the token to the frontend. This simulates that pattern:
    the Python script (acting as "your backend") generates the token,
    and the HTML page (acting as "your frontend") just uses it.

    Args:
        dashboard_embed_map: {dashboard_numeric_id: embedded_uuid} mapping
            for all dashboards. Used by drill-to-dashboard to resolve target
            dashboard IDs to their embedded UUIDs.
    """
    embed_map_json = json.dumps(dashboard_embed_map or {})
    return textwrap.dedent(f"""\
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>Superset Embedding Test</title>
      <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f0f2f5; }}

        .topbar {{
          background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
          color: white; padding: 12px 24px;
          display: flex; align-items: center; justify-content: space-between;
        }}
        .topbar h1 {{ font-size: 18px; font-weight: 600; }}
        .topbar .badge {{
          background: #4ade80; color: #000; padding: 3px 10px;
          border-radius: 12px; font-size: 11px; font-weight: 600;
        }}

        .info-bar {{
          background: white; padding: 10px 24px; border-bottom: 1px solid #e5e7eb;
          font-size: 12px; color: #6b7280;
          display: flex; gap: 24px; align-items: center;
        }}
        .info-bar strong {{ color: #111827; }}

        #status-bar {{
          padding: 8px 24px; font-size: 12px;
          border-bottom: 1px solid #e5e7eb;
          background: #dbeafe; color: #1e40af;
        }}
        .status-success {{ background: #dcfce7 !important; color: #166534 !important; }}
        .status-error {{ background: #fef2f2 !important; color: #991b1b !important; }}

        .embed-container {{
          width: 100%; height: calc(100vh - 120px); position: relative;
        }}
        .embed-container iframe {{
          width: 100%; height: 100%; border: none;
        }}

        .event-log {{
          position: fixed; bottom: 0; right: 0; width: 420px;
          max-height: 300px; background: #1e1e1e; color: #d4d4d4;
          font-family: 'SF Mono', 'Fira Code', monospace; font-size: 11px;
          overflow-y: auto; border-top-left-radius: 8px;
          box-shadow: -2px -2px 10px rgba(0,0,0,0.3); z-index: 1000;
        }}
        .event-log .log-header {{
          background: #333; padding: 6px 12px; font-size: 11px;
          font-weight: 600; color: #4ade80; position: sticky; top: 0;
          display: flex; justify-content: space-between;
        }}
        .event-log .entry {{
          padding: 4px 12px; border-bottom: 1px solid #333;
          word-wrap: break-word;
        }}
        .event-log .entry.drill {{ color: #fbbf24; }}
        .event-log .entry .time {{ color: #6b7280; }}
      </style>
    </head>
    <body>
      <div class="topbar">
        <h1>My Analytics Portal (Embedding Host)</h1>
        <span class="badge">EMBEDDED MODE</span>
      </div>

      <div class="info-bar">
        <span>Embedded UUID: <strong>{embedded_uuid}</strong></span>
        <span>Token expires in: <strong id="token-ttl">calculating...</strong></span>
        <span>Superset: <strong>{superset_url}</strong></span>
      </div>

      <div id="status-bar">Loading embedded dashboard...</div>

      <div class="embed-container" id="embed-container"></div>

      <div class="event-log" id="event-log">
        <div class="log-header">
          <span>Event Log (postMessage)</span>
          <span style="cursor:pointer" onclick="document.getElementById('event-log-entries').innerHTML=''">Clear</span>
        </div>
        <div id="event-log-entries"></div>
      </div>

      <script>
        const SUPERSET_URL = "{superset_url}";
        const EMBEDDED_UUID = "{embedded_uuid}";
        const GUEST_TOKEN = "{guest_token}";

        // Map of dashboard numeric ID → embedded UUID (for drill-to-dashboard)
        const DASHBOARD_EMBED_MAP = {embed_map_json};

        function setStatus(msg, cls) {{
          const el = document.getElementById('status-bar');
          el.textContent = msg;
          el.className = cls || '';
        }}

        function logEvent(msg, isDrill) {{
          const entries = document.getElementById('event-log-entries');
          const entry = document.createElement('div');
          const time = new Date().toLocaleTimeString();
          entry.className = 'entry' + (isDrill ? ' drill' : '');
          entry.innerHTML = '<span class="time">[' + time + ']</span> ' + msg;
          entries.insertBefore(entry, entries.firstChild);
        }}

        // Show token TTL countdown
        try {{
          const payload = JSON.parse(atob(GUEST_TOKEN.split('.')[1]));
          const expiry = payload.exp * 1000;
          setInterval(() => {{
            const remaining = Math.max(0, Math.round((expiry - Date.now()) / 1000));
            const mins = Math.floor(remaining / 60);
            const secs = remaining % 60;
            document.getElementById('token-ttl').textContent =
              remaining > 0 ? mins + 'm ' + secs + 's' : 'EXPIRED (reload page)';
          }}, 1000);
        }} catch(e) {{ /* ignore */ }}

        // Listen for ALL postMessage events from the embedded iframe
        window.addEventListener('message', (event) => {{
          const data = event.data;
          if (!data || typeof data !== 'object') return;

          logEvent(JSON.stringify(data).substring(0, 200));

          // Handle drill-to-dashboard events from our custom handler
          if (data.type === 'drillToDashboard') {{
            logEvent(
              '<strong style="color:#fbbf24">DRILL TO DASHBOARD</strong><br/>' +
              'Target Dashboard: ' + data.targetDashboardId + '<br/>' +
              'Target URL: ' + data.targetUrl + '<br/>' +
              'Filters: ' + JSON.stringify(data.filterContext),
              true
            );

            // Look up the target dashboard's embedded UUID
            const targetId = data.targetDashboardId;
            const targetEmbedUuid = DASHBOARD_EMBED_MAP[targetId]
              || DASHBOARD_EMBED_MAP[String(targetId)];

            if (targetEmbedUuid) {{
              // Re-embed: load the target dashboard via /embedded/ URL
              // and re-do the Switchboard handshake with the guest token
              setStatus('Drill: loading embedded dashboard ' + targetId + '...', '');
              logEvent('Resolved target dashboard ' + targetId + ' to embedded UUID: ' + targetEmbedUuid);
              loadEmbeddedDashboard(targetEmbedUuid);
            }} else {{
              // Fallback: no embedded UUID known for target dashboard
              logEvent('<strong style="color:#ef4444">ERROR: No embedded UUID found for dashboard '
                + targetId + '</strong><br/>Available mappings: '
                + JSON.stringify(DASHBOARD_EMBED_MAP), true);
              setStatus('Drill failed: target dashboard ' + targetId
                + ' is not embedded. Enable embedding on that dashboard first.', 'status-error');
            }}
          }}
        }});

        // Reusable function to load an embedded dashboard by UUID.
        // Used for initial load AND for drill-to-dashboard navigation.
        // Protocol: Superset embedded uses "__embedded_comms__" message type
        // with Switchboard RPC over a MessageChannel port.
        function loadEmbeddedDashboard(uuid) {{
          logEvent('Loading embedded dashboard UUID: ' + uuid);
          logEvent('Using guest token: ' + GUEST_TOKEN.substring(0, 30) + '...');

          const container = document.getElementById('embed-container');
          // Remove any existing iframe
          container.innerHTML = '';

          const iframe = document.createElement('iframe');
          iframe.src = SUPERSET_URL + '/embedded/' + uuid;
          iframe.style.width = '100%';
          iframe.style.height = '100%';
          iframe.style.border = 'none';
          iframe.sandbox.add('allow-same-origin');
          iframe.sandbox.add('allow-scripts');
          iframe.sandbox.add('allow-presentation');
          iframe.sandbox.add('allow-downloads');
          iframe.sandbox.add('allow-forms');
          iframe.sandbox.add('allow-popups');

          iframe.addEventListener('load', () => {{
            logEvent('iframe loaded, initiating __embedded_comms__ handshake...');

            // Step 1: Create MessageChannel for Switchboard RPC
            const channel = new MessageChannel();
            const ourPort = channel.port1;

            // Step 2: Send port transfer handshake
            // The embedded page validates: event.data.type === "__embedded_comms__"
            iframe.contentWindow.postMessage(
              {{ type: '__embedded_comms__', handshake: 'port transfer' }},
              SUPERSET_URL,
              [channel.port2]
            );
            logEvent('Sent port transfer handshake');

            // Step 3: Wait a moment for Switchboard to init, then emit guestToken
            // Switchboard expects: {{ switchboardAction: "emit", method: "guestToken", args: {{ guestToken }} }}
            setTimeout(() => {{
              ourPort.postMessage({{
                switchboardAction: 'emit',
                method: 'guestToken',
                args: {{ guestToken: GUEST_TOKEN }}
              }});
              logEvent('Emitted guestToken via Switchboard protocol');
              setStatus('Dashboard embedded successfully! (UUID: ' + uuid + ')', 'status-success');
            }}, 500);

            // Listen for any messages back from Switchboard
            ourPort.onmessage = (evt) => {{
              logEvent('Switchboard msg: ' + JSON.stringify(evt.data).substring(0, 150));
            }};
          }});

          container.appendChild(iframe);
        }}

        // Load the initial dashboard
        loadEmbeddedDashboard(EMBEDDED_UUID);
      </script>
    </body>
    </html>
    """)


def run_server(port: int, html_content: str):
    """Run a simple HTTP server serving the test page."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html_content.encode())

        def log_message(self, format, *args):  # noqa: A002
            pass  # Suppress access logs

    server = http.server.HTTPServer(("0.0.0.0", port), Handler)
    print(f"\n  Test page:   http://localhost:{port}")
    print(f"  Superset:    {SUPERSET_URL}")
    print(f"\n  Press Ctrl+C to stop\n")
    server.serve_forever()


def main():
    global SUPERSET_URL, USERNAME, PASSWORD

    parser = argparse.ArgumentParser(description="Test Superset embedding end-to-end")
    parser.add_argument("--dashboard-id", type=str, help="Dashboard numeric ID or dashboard UUID to embed")
    parser.add_argument("--embedded-uuid", type=str, help="Already-generated embedded UUID (skip enable step)")
    parser.add_argument("--port", type=int, default=3000, help="Local server port")
    parser.add_argument("--url", default=SUPERSET_URL, help="Superset URL")
    parser.add_argument("--username", default=USERNAME)
    parser.add_argument("--password", default=PASSWORD)
    parser.add_argument(
        "--no-browser", action="store_true", help="Don't auto-open browser"
    )

    args = parser.parse_args()
    SUPERSET_URL = args.url
    USERNAME = args.username
    PASSWORD = args.password

    print("\n=== Superset Embedding Test ===\n")

    # Step 1: Authenticate
    print("1. Authenticating...")
    session = get_authenticated_session(SUPERSET_URL, USERNAME, PASSWORD)
    print("   OK\n")

    if args.embedded_uuid:
        # Fast path: user already has the embedded UUID from the Superset UI
        embedded_uuid = args.embedded_uuid
        print(f"2. Using provided embedded UUID: {embedded_uuid}\n")
    else:
        # Step 2: List dashboards
        print("2. Available dashboards:")
        dashboards = list_dashboards(session, SUPERSET_URL)
        for d in dashboards:
            uuid_str = d.get("uuid", "")
            uuid_hint = f"  uuid={uuid_str}" if uuid_str else ""
            print(f"   [{d['id']}] {d.get('dashboard_title', 'Untitled')}{uuid_hint}")
        print()

        # Step 3: Pick a dashboard
        dashboard_id_input = args.dashboard_id
        if not dashboard_id_input:
            try:
                dashboard_id_input = input("   Enter dashboard ID or UUID to embed: ").strip()
            except (ValueError, EOFError):
                print("   Invalid input. Exiting.")
                sys.exit(1)

        # Resolve UUID to numeric ID if needed
        dashboard_id = resolve_dashboard_id(session, SUPERSET_URL, dashboard_id_input)
        print(f"   Resolved to numeric ID: {dashboard_id}\n")

        # Step 4: Enable embedding
        print(f"3. Enabling embedding for dashboard {dashboard_id}...")
        embedded_uuid = enable_embedding(session, SUPERSET_URL, dashboard_id)
        print()

    # Step 5: Discover ALL dashboards (brute-force if list API fails)
    print("4. Discovering all dashboards...")
    all_dashboards = list_dashboards(session, SUPERSET_URL)

    if not all_dashboards:
        print("   Dashboard list API returned 0 results, brute-forcing IDs 1-20...")
        for i in range(1, 21):
            try:
                resp = session.get(f"{SUPERSET_URL}/api/v1/dashboard/{i}")
                if resp.status_code == 200:
                    d = resp.json().get("result", {})
                    d["id"] = d.get("id", i)
                    all_dashboards.append(d)
                    print(f"   Found dashboard [{d['id']}] {d.get('dashboard_title', 'N/A')}")
                elif i <= 10:
                    # Debug: show why individual lookups are failing
                    print(f"   Dashboard {i}: HTTP {resp.status_code} - {resp.text[:120]}")
            except Exception as e:
                if i <= 10:
                    print(f"   Dashboard {i}: Exception - {e}")

    if not all_dashboards:
        print("   WARNING: No dashboards found at all!")
        print("   DEBUG: Testing auth... ", end="")
        me_resp = session.get(f"{SUPERSET_URL}/api/v1/me/")
        print(f"GET /api/v1/me/ => {me_resp.status_code}")
        if me_resp.status_code == 200:
            print(f"   Logged in as: {me_resp.json()}")
        else:
            print(f"   Response: {me_resp.text[:200]}")

    # Find which dashboard owns the embedded UUID
    dash_id = None
    for d in all_dashboards:
        did = d["id"]
        resp = session.get(f"{SUPERSET_URL}/api/v1/dashboard/{did}/embedded")
        if resp.status_code == 200:
            result = resp.json().get("result", {})
            if result.get("uuid") == embedded_uuid:
                dash_id = did
                print(f"   Embedded UUID belongs to dashboard [{did}] {d.get('dashboard_title', 'N/A')}")
                break

    if not dash_id:
        print(f"   Could not resolve embedded UUID to a dashboard. Using UUID directly.")
    print()

    # Step 6: Enable embedding on ALL dashboards and build the embed map
    # IMPORTANT: Only use embedded UUIDs in resources (not numeric IDs).
    # The DashboardAccessFilter checks if ANY resource ID looks like a UUID,
    # and if so, uses EmbeddedDashboard.uuid.in_() for ALL IDs.
    # Mixing UUIDs and numeric IDs causes "bytes is not a 16-char string" errors.
    print("5. Enabling embedding on all dashboards...")
    dashboard_embed_map: dict[int, str] = {}
    resources: list[dict] = [{"type": "dashboard", "id": embedded_uuid}]

    if dash_id:
        dashboard_embed_map[dash_id] = embedded_uuid

    for d in all_dashboards:
        did = d["id"]
        if did == dash_id:
            continue
        try:
            euuid = enable_embedding(session, SUPERSET_URL, did)
            dashboard_embed_map[did] = euuid
            resources.append({"type": "dashboard", "id": euuid})
        except Exception as e:
            print(f"   Skipping dashboard {did}: {e}")

    print(f"   Dashboard embed map: {dashboard_embed_map}")
    print()

    # Step 7: Generate guest token covering all dashboards
    print("6. Generating guest token...")
    token = generate_guest_token_direct(session, SUPERSET_URL, resources)
    print(f"   Guest token: {token[:40]}...")
    print(f"   Resources in token: {len(resources)}")
    print()

    # Step 8: Build HTML and serve
    print(f"7. Starting test server on port {args.port}...")
    html = build_test_html(SUPERSET_URL, embedded_uuid, token, dashboard_embed_map)

    if not args.no_browser:
        threading.Timer(
            1.0, lambda: webbrowser.open(f"http://localhost:{args.port}")
        ).start()

    try:
        run_server(args.port, html)
    except KeyboardInterrupt:
        print("\n\nStopped.")


if __name__ == "__main__":
    main()
