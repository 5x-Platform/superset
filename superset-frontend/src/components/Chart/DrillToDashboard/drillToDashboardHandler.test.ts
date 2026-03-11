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

import type { DataMask } from '@superset-ui/core';
import {
  getDrillToDashboardConfig,
  handleDrillToDashboard,
} from './drillToDashboardHandler';

// Mock @apache-superset/core/utils logging
jest.mock('@apache-superset/core/utils', () => ({
  logging: {
    warn: jest.fn(),
    error: jest.fn(),
    info: jest.fn(),
  },
}));

// Mock the getDashboardPermalink function
jest.mock('src/utils/urlUtils', () => ({
  getDashboardPermalink: jest.fn(() =>
    Promise.resolve({ key: 'abc123', url: '/superset/dashboard/permalink/abc123' }),
  ),
}));

// Store original location
const originalLocation = window.location;

beforeEach(() => {
  // Mock window.location
  Object.defineProperty(window, 'location', {
    writable: true,
    value: { ...originalLocation, href: '' },
  });
});

afterEach(() => {
  Object.defineProperty(window, 'location', {
    writable: true,
    value: originalLocation,
  });
  jest.clearAllMocks();
});

test('getDrillToDashboardConfig returns undefined when no config exists', () => {
  expect(getDrillToDashboardConfig({})).toBeUndefined();
  expect(getDrillToDashboardConfig(undefined)).toBeUndefined();
  expect(getDrillToDashboardConfig({ viz_type: 'echarts_bar' })).toBeUndefined();
});

test('getDrillToDashboardConfig returns config when valid', () => {
  const formData = {
    drillToDashboard: {
      targetDashboardId: 'sales-detail',
      filterMappings: [
        { sourceColumn: 'category', targetColumn: 'category' },
      ],
    },
  };
  const config = getDrillToDashboardConfig(formData);
  expect(config).toEqual(formData.drillToDashboard);
});

test('getDrillToDashboardConfig returns undefined for invalid config (missing targetDashboardId)', () => {
  const formData = {
    drillToDashboard: {
      filterMappings: [
        { sourceColumn: 'category', targetColumn: 'category' },
      ],
    },
  };
  expect(getDrillToDashboardConfig(formData)).toBeUndefined();
});

test('getDrillToDashboardConfig returns undefined for invalid config (missing filterMappings array)', () => {
  const formData = {
    drillToDashboard: {
      targetDashboardId: 'sales-detail',
      filterMappings: 'not-an-array',
    },
  };
  expect(getDrillToDashboardConfig(formData)).toBeUndefined();
});

test('handleDrillToDashboard navigates to permalink URL', async () => {
  const config = {
    targetDashboardId: 'sales-detail',
    filterMappings: [
      { sourceColumn: 'category', targetColumn: 'category' },
    ],
  };

  const sourceDataMask: DataMask = {
    extraFormData: {
      filters: [
        { col: 'category', op: 'IN' as const, val: ['Electronics'] },
      ],
    },
    filterState: {
      value: [['Electronics']],
      selectedValues: ['Electronics'],
    },
  };

  await handleDrillToDashboard(config, sourceDataMask);

  // Should navigate to the permalink URL
  expect(window.location.href).toBe(
    '/superset/dashboard/permalink/abc123',
  );
});

test('handleDrillToDashboard falls back to direct URL on permalink failure', async () => {
  // Override mock to return null (failure)
  const urlUtils = require('src/utils/urlUtils');
  urlUtils.getDashboardPermalink.mockResolvedValueOnce(null);

  const config = {
    targetDashboardId: 'sales-detail',
    filterMappings: [
      { sourceColumn: 'category', targetColumn: 'category' },
    ],
  };

  await handleDrillToDashboard(config, {});

  expect(window.location.href).toBe('/superset/dashboard/sales-detail/');
});

test('handleDrillToDashboard sends postMessage when embedded', async () => {
  // Mock window.parent to simulate iframe embedding
  const mockPostMessage = jest.fn();
  const originalParent = window.parent;
  Object.defineProperty(window, 'parent', {
    writable: true,
    value: { postMessage: mockPostMessage },
  });

  const config = {
    targetDashboardId: 'sales-detail',
    filterMappings: [
      { sourceColumn: 'category', targetColumn: 'category' },
    ],
  };

  await handleDrillToDashboard(config, {
    extraFormData: { filters: [] },
  });

  expect(mockPostMessage).toHaveBeenCalledWith(
    expect.objectContaining({
      type: 'drillToDashboard',
      targetDashboardId: 'sales-detail',
    }),
    '*',
  );

  // Restore
  Object.defineProperty(window, 'parent', {
    writable: true,
    value: originalParent,
  });
});
