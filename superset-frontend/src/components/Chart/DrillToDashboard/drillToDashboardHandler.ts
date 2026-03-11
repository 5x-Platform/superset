/**
 * Licensed to the Apache Software Foundation (ASF) under one
 * or more contributor license agreements.  See the NOTICE file
 * distributed with this work for additional information
 * regarding copyright ownership.  The ASF licenses this file
 * to you under the Apache License, Version 2.0 (the
 * "License"); you may not use this file except in compliance
 * with the License.  You may obtain a copy of the License at
 *
 *   http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing,
 * software distributed under the License is distributed on an
 * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
 * KIND, either express or implied.  See the License for the
 * specific language governing permissions and limitations
 * under the License.
 */

import { DataMask, JsonObject } from '@superset-ui/core';
import { logging } from '@apache-superset/core/utils';
import { getDashboardPermalink } from 'src/utils/urlUtils';
import { DrillToDashboardConfig } from './types';

/**
 * Extracts filter values from a cross-filter DataMask and maps
 * them to the target dashboard's native filter structure using
 * the configured filterMappings.
 *
 * The cross-filter dataMask typically has:
 * {
 *   extraFormData: { filters: [{ col: "category", op: "IN", val: ["Electronics"] }] },
 *   filterState: { value: [["Electronics"]], selectedValues: ["Electronics"] }
 * }
 *
 * We need to construct a dataMask keyed by the target dashboard's
 * native filter IDs (or column names, for column-name matching).
 */
function buildTargetDataMask(
  sourceDataMask: DataMask,
  config: DrillToDashboardConfig,
): JsonObject {
  const targetDataMask: JsonObject = {};
  const sourceFilters = sourceDataMask.extraFormData?.filters || [];

  config.filterMappings.forEach(mapping => {
    // Find the source filter that matches this mapping's sourceColumn
    const sourceFilter = sourceFilters.find(
      f => f.col === mapping.sourceColumn,
    );

    // Only process filters that have a value (Set or Binary filters, not Unary)
    if (sourceFilter && 'val' in sourceFilter) {
      const filterVal = Array.isArray(sourceFilter.val)
        ? sourceFilter.val
        : [sourceFilter.val];

      // Use the targetColumn as the key in the dataMask.
      // This works with both:
      //   - Direct filter IDs (e.g., "NATIVE_FILTER-abc123")
      //   - Column names (for column-name matching approach)
      targetDataMask[mapping.targetColumn] = {
        extraFormData: {
          filters: [
            {
              col: mapping.targetColumn,
              op: 'IN' as const,
              val: filterVal,
            },
          ],
        },
        filterState: {
          value: filterVal,
        },
      };
    }
  });

  return targetDataMask;
}

/**
 * Handles drill-to-dashboard navigation.
 *
 * Flow:
 * 1. Extract clicked values from the source chart's dataMask
 * 2. Map source columns to target dashboard filters
 * 3. Create a permalink with the filter state for the target dashboard
 * 4. Navigate the browser to the permalink URL
 * 5. Notify parent frame (for embedded mode)
 */
export async function handleDrillToDashboard(
  config: DrillToDashboardConfig,
  sourceDataMask: DataMask,
): Promise<void> {
  const isEmbedded = window.parent !== window;

  const sendDrillMessage = (
    targetUrl: string,
    filterContext: JsonObject,
  ) => {
    const message = {
      type: 'drillToDashboard',
      targetDashboardId: config.targetDashboardId,
      targetUrl,
      filterContext,
      sourcePath: window.location.pathname,
      supersetOrigin: window.location.origin,
    };

    if (isEmbedded) {
      // In embedded mode, notify the parent frame and let it handle navigation.
      // Direct window.location.href would break the guest token session.
      window.parent.postMessage(message, '*');
    } else {
      // In standalone mode, navigate directly
      window.location.href = targetUrl;
    }
  };

  const targetDataMask = buildTargetDataMask(sourceDataMask, config);
  const fallbackUrl = `${window.location.origin}/superset/dashboard/${config.targetDashboardId}/`;

  if (isEmbedded) {
    // In embedded mode, skip the Permalink API entirely.
    // Guest tokens typically lack permission for the permalink endpoint,
    // and the host page handles navigation (re-embedding the target dashboard).
    // Filter context is passed directly in the postMessage.
    sendDrillMessage(fallbackUrl, targetDataMask);
    return;
  }

  try {
    // In standalone mode, use the Permalink API to persist filter state
    const result = await getDashboardPermalink({
      dashboardId: config.targetDashboardId,
      dataMask: targetDataMask,
      activeTabs: [],
    });

    const targetUrl = result?.url
      || `/superset/dashboard/${config.targetDashboardId}/`;

    if (!result?.url) {
      logging.error('Failed to create permalink for drill-to-dashboard');
    }

    // Build full absolute URL for the target dashboard
    const fullTargetUrl = targetUrl.startsWith('http')
      ? targetUrl
      : `${window.location.origin}${targetUrl}`;

    sendDrillMessage(fullTargetUrl, targetDataMask);
  } catch (error) {
    logging.error('Drill-to-dashboard navigation failed:', error);
    sendDrillMessage(fallbackUrl, targetDataMask);
  }
}

/**
 * Extracts the DrillToDashboardConfig from a chart's form data / params.
 * Returns undefined if no drill-to-dashboard is configured for this chart.
 */
export function getDrillToDashboardConfig(
  formData: JsonObject | undefined,
): DrillToDashboardConfig | undefined {
  if (!formData?.drillToDashboard) {
    return undefined;
  }

  const config = formData.drillToDashboard;

  // Validate required fields
  if (!config.targetDashboardId || !Array.isArray(config.filterMappings)) {
    logging.warn(
      'Invalid drillToDashboard config: missing targetDashboardId or filterMappings',
    );
    return undefined;
  }

  return config as DrillToDashboardConfig;
}
