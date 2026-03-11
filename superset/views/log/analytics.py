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
"""Usage analytics API for dashboard and chart engagement metrics."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from flask import request
from flask_appbuilder import expose
from flask_appbuilder.api import protect, safe
from flask_appbuilder.security.decorators import has_access_api
from sqlalchemy import func

from superset import db, event_logger
from superset.models.core import Log
from superset.models.dashboard import Dashboard
from superset.models.slice import Slice
from superset.superset_typing import FlaskResponse
from superset.views.base_api import BaseSupersetApi, statsd_metrics


class UsageAnalyticsApi(BaseSupersetApi):
    """API for usage analytics and engagement metrics.

    Provides aggregated statistics about dashboard views, chart interactions,
    user activity, and embedded usage. These metrics help administrators
    understand how their Superset deployment is being used.
    """

    resource_name = "usage_analytics"
    allow_browser_login = True
    class_permission_name = "Log"
    method_permission_name = {
        "dashboard_views": "get",
        "chart_interactions": "get",
        "user_activity": "get",
        "embedded_usage": "get",
        "summary": "get",
    }

    @expose("/dashboard_views/", methods=("GET",))
    @protect()
    @safe
    @statsd_metrics
    @event_logger.log_this_with_context(
        action=lambda self, *args, **kwargs: f"{self.__class__.__name__}"
        f".dashboard_views",
        log_to_statsd=False,
    )
    def dashboard_views(self) -> FlaskResponse:
        """Get dashboard view counts over a time period.
        ---
        get:
          summary: Get dashboard view count analytics
          parameters:
          - in: query
            name: days
            schema:
              type: integer
            description: Number of days to look back (default 30)
          - in: query
            name: dashboard_id
            schema:
              type: integer
            description: Filter to a specific dashboard
          responses:
            200:
              description: Dashboard view analytics
            401:
              $ref: '#/components/responses/401'
            403:
              $ref: '#/components/responses/403'
        """
        days = request.args.get("days", 30, type=int)
        dashboard_id = request.args.get("dashboard_id", type=int)
        since = datetime.utcnow() - timedelta(days=days)

        query = (
            db.session.query(
                Log.dashboard_id,
                func.count(Log.id).label("view_count"),
                func.count(func.distinct(Log.user_id)).label("unique_users"),
                func.max(Log.dttm).label("last_viewed"),
            )
            .filter(
                Log.action.like("%mount_dashboard%"),
                Log.dttm >= since,
                Log.dashboard_id.isnot(None),
            )
            .group_by(Log.dashboard_id)
            .order_by(func.count(Log.id).desc())
        )

        if dashboard_id:
            query = query.filter(Log.dashboard_id == dashboard_id)

        results = query.limit(100).all()

        # Enrich with dashboard titles
        dashboard_ids = [r.dashboard_id for r in results]
        dashboards = {}
        if dashboard_ids:
            for d in (
                db.session.query(Dashboard.id, Dashboard.dashboard_title)
                .filter(Dashboard.id.in_(dashboard_ids))
                .all()
            ):
                dashboards[d.id] = d.dashboard_title

        payload = [
            {
                "dashboard_id": r.dashboard_id,
                "dashboard_title": dashboards.get(r.dashboard_id, "Unknown"),
                "view_count": r.view_count,
                "unique_users": r.unique_users,
                "last_viewed": r.last_viewed.isoformat() if r.last_viewed else None,
            }
            for r in results
        ]

        return self.response(200, result=payload)

    @expose("/chart_interactions/", methods=("GET",))
    @protect()
    @safe
    @statsd_metrics
    @event_logger.log_this_with_context(
        action=lambda self, *args, **kwargs: f"{self.__class__.__name__}"
        f".chart_interactions",
        log_to_statsd=False,
    )
    def chart_interactions(self) -> FlaskResponse:
        """Get chart interaction analytics.
        ---
        get:
          summary: Get chart interaction analytics
          parameters:
          - in: query
            name: days
            schema:
              type: integer
            description: Number of days to look back (default 30)
          responses:
            200:
              description: Chart interaction analytics
            401:
              $ref: '#/components/responses/401'
            403:
              $ref: '#/components/responses/403'
        """
        days = request.args.get("days", 30, type=int)
        since = datetime.utcnow() - timedelta(days=days)

        query = (
            db.session.query(
                Log.slice_id,
                Log.action,
                func.count(Log.id).label("count"),
                func.avg(Log.duration_ms).label("avg_duration_ms"),
            )
            .filter(
                Log.dttm >= since,
                Log.slice_id.isnot(None),
                Log.action.in_(
                    [
                        "load_chart",
                        "render_chart",
                        "force_refresh_chart",
                        "chart_download_as_csv",
                        "chart_download_as_image",
                    ]
                ),
            )
            .group_by(Log.slice_id, Log.action)
            .order_by(func.count(Log.id).desc())
        )

        results = query.limit(200).all()

        # Enrich with chart names
        slice_ids = list({r.slice_id for r in results})
        slices = {}
        if slice_ids:
            for s in (
                db.session.query(Slice.id, Slice.slice_name)
                .filter(Slice.id.in_(slice_ids))
                .all()
            ):
                slices[s.id] = s.slice_name

        payload = [
            {
                "chart_id": r.slice_id,
                "chart_name": slices.get(r.slice_id, "Unknown"),
                "action": r.action,
                "count": r.count,
                "avg_duration_ms": (
                    round(float(r.avg_duration_ms), 2) if r.avg_duration_ms else None
                ),
            }
            for r in results
        ]

        return self.response(200, result=payload)

    @expose("/user_activity/", methods=("GET",))
    @protect()
    @safe
    @statsd_metrics
    @event_logger.log_this_with_context(
        action=lambda self, *args, **kwargs: f"{self.__class__.__name__}"
        f".user_activity",
        log_to_statsd=False,
    )
    def user_activity(self) -> FlaskResponse:
        """Get user activity summary.
        ---
        get:
          summary: Get user activity analytics
          parameters:
          - in: query
            name: days
            schema:
              type: integer
            description: Number of days to look back (default 30)
          responses:
            200:
              description: User activity summary
            401:
              $ref: '#/components/responses/401'
            403:
              $ref: '#/components/responses/403'
        """
        days = request.args.get("days", 30, type=int)
        since = datetime.utcnow() - timedelta(days=days)

        # Daily active users
        daily_active = (
            db.session.query(
                func.date(Log.dttm).label("date"),
                func.count(func.distinct(Log.user_id)).label("active_users"),
                func.count(Log.id).label("total_events"),
            )
            .filter(Log.dttm >= since, Log.user_id.isnot(None))
            .group_by(func.date(Log.dttm))
            .order_by(func.date(Log.dttm))
            .all()
        )

        # Top users
        top_users = (
            db.session.query(
                Log.user_id,
                func.count(Log.id).label("event_count"),
                func.count(
                    func.distinct(Log.dashboard_id)
                ).label("dashboards_viewed"),
            )
            .filter(Log.dttm >= since, Log.user_id.isnot(None))
            .group_by(Log.user_id)
            .order_by(func.count(Log.id).desc())
            .limit(20)
            .all()
        )

        payload = {
            "daily_active_users": [
                {
                    "date": str(r.date),
                    "active_users": r.active_users,
                    "total_events": r.total_events,
                }
                for r in daily_active
            ],
            "top_users": [
                {
                    "user_id": r.user_id,
                    "event_count": r.event_count,
                    "dashboards_viewed": r.dashboards_viewed,
                }
                for r in top_users
            ],
        }

        return self.response(200, result=payload)

    @expose("/embedded_usage/", methods=("GET",))
    @protect()
    @safe
    @statsd_metrics
    @event_logger.log_this_with_context(
        action=lambda self, *args, **kwargs: f"{self.__class__.__name__}"
        f".embedded_usage",
        log_to_statsd=False,
    )
    def embedded_usage(self) -> FlaskResponse:
        """Get embedded dashboard usage metrics.
        ---
        get:
          summary: Get embedded dashboard usage
          parameters:
          - in: query
            name: days
            schema:
              type: integer
            description: Number of days to look back (default 30)
          responses:
            200:
              description: Embedded usage analytics
            401:
              $ref: '#/components/responses/401'
            403:
              $ref: '#/components/responses/403'
        """
        days = request.args.get("days", 30, type=int)
        since = datetime.utcnow() - timedelta(days=days)

        # Embedded views are identified by referrer containing "embedded"
        # or by guest token usage in the log json
        query = (
            db.session.query(
                Log.dashboard_id,
                func.count(Log.id).label("embedded_views"),
                func.count(func.distinct(Log.referrer)).label("unique_referrers"),
            )
            .filter(
                Log.dttm >= since,
                Log.dashboard_id.isnot(None),
                Log.referrer.isnot(None),
                Log.referrer.like("%embedded%"),
            )
            .group_by(Log.dashboard_id)
            .order_by(func.count(Log.id).desc())
        )

        results = query.limit(50).all()

        # Enrich with dashboard titles
        dashboard_ids = [r.dashboard_id for r in results]
        dashboards = {}
        if dashboard_ids:
            for d in (
                db.session.query(Dashboard.id, Dashboard.dashboard_title)
                .filter(Dashboard.id.in_(dashboard_ids))
                .all()
            ):
                dashboards[d.id] = d.dashboard_title

        payload = [
            {
                "dashboard_id": r.dashboard_id,
                "dashboard_title": dashboards.get(r.dashboard_id, "Unknown"),
                "embedded_views": r.embedded_views,
                "unique_referrers": r.unique_referrers,
            }
            for r in results
        ]

        return self.response(200, result=payload)

    @expose("/summary/", methods=("GET",))
    @protect()
    @safe
    @statsd_metrics
    @event_logger.log_this_with_context(
        action=lambda self, *args, **kwargs: f"{self.__class__.__name__}"
        f".summary",
        log_to_statsd=False,
    )
    def summary(self) -> FlaskResponse:
        """Get overall usage summary.
        ---
        get:
          summary: Get overall usage summary
          parameters:
          - in: query
            name: days
            schema:
              type: integer
            description: Number of days to look back (default 30)
          responses:
            200:
              description: Overall usage summary
            401:
              $ref: '#/components/responses/401'
            403:
              $ref: '#/components/responses/403'
        """
        days = request.args.get("days", 30, type=int)
        since = datetime.utcnow() - timedelta(days=days)

        total_events = (
            db.session.query(func.count(Log.id))
            .filter(Log.dttm >= since)
            .scalar()
        )
        unique_users = (
            db.session.query(func.count(func.distinct(Log.user_id)))
            .filter(Log.dttm >= since, Log.user_id.isnot(None))
            .scalar()
        )
        dashboards_viewed = (
            db.session.query(func.count(func.distinct(Log.dashboard_id)))
            .filter(
                Log.dttm >= since,
                Log.dashboard_id.isnot(None),
                Log.action.like("%mount_dashboard%"),
            )
            .scalar()
        )
        charts_loaded = (
            db.session.query(func.count(func.distinct(Log.slice_id)))
            .filter(
                Log.dttm >= since,
                Log.slice_id.isnot(None),
            )
            .scalar()
        )

        payload = {
            "period_days": days,
            "total_events": total_events or 0,
            "unique_users": unique_users or 0,
            "dashboards_viewed": dashboards_viewed or 0,
            "charts_loaded": charts_loaded or 0,
        }

        return self.response(200, result=payload)
