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
"""Tests for the Usage Analytics API."""

import pytest

from superset.views.log.analytics import UsageAnalyticsApi


def test_usage_analytics_api_class_exists():
    """Verify UsageAnalyticsApi is importable and has expected attributes."""
    assert UsageAnalyticsApi.resource_name == "usage_analytics"
    assert UsageAnalyticsApi.allow_browser_login is True
    assert UsageAnalyticsApi.class_permission_name == "Log"


def test_usage_analytics_api_has_required_methods():
    """Verify all expected endpoint methods exist."""
    assert hasattr(UsageAnalyticsApi, "dashboard_views")
    assert hasattr(UsageAnalyticsApi, "chart_interactions")
    assert hasattr(UsageAnalyticsApi, "user_activity")
    assert hasattr(UsageAnalyticsApi, "embedded_usage")
    assert hasattr(UsageAnalyticsApi, "summary")
