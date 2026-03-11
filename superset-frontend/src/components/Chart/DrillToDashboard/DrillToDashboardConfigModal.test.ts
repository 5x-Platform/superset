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

import { getDrillToDashboardConfig } from './drillToDashboardHandler';

jest.mock('@apache-superset/core/utils', () => ({
  logging: {
    warn: jest.fn(),
    error: jest.fn(),
    info: jest.fn(),
  },
}));

test('getDrillToDashboardConfig returns config for modal initialization', () => {
  const formData = {
    drillToDashboard: {
      targetDashboardId: 5,
      filterMappings: [
        { sourceColumn: 'status', targetColumn: 'status' },
        { sourceColumn: 'region', targetColumn: 'region' },
      ],
    },
  };
  const config = getDrillToDashboardConfig(formData);
  expect(config).toBeDefined();
  expect(config?.targetDashboardId).toBe(5);
  expect(config?.filterMappings).toHaveLength(2);
});

test('getDrillToDashboardConfig returns undefined when no config', () => {
  expect(getDrillToDashboardConfig({})).toBeUndefined();
  expect(getDrillToDashboardConfig(undefined)).toBeUndefined();
});

test('modal config preserves filter mapping structure', () => {
  const formData = {
    drillToDashboard: {
      targetDashboardId: 'sales-dashboard',
      filterMappings: [
        { sourceColumn: 'product_category', targetColumn: 'category' },
      ],
    },
  };
  const config = getDrillToDashboardConfig(formData);
  expect(config?.filterMappings[0].sourceColumn).toBe('product_category');
  expect(config?.filterMappings[0].targetColumn).toBe('category');
});

test('modal config accepts numeric and string dashboard IDs', () => {
  const numericConfig = getDrillToDashboardConfig({
    drillToDashboard: {
      targetDashboardId: 42,
      filterMappings: [],
    },
  });
  expect(numericConfig?.targetDashboardId).toBe(42);

  const stringConfig = getDrillToDashboardConfig({
    drillToDashboard: {
      targetDashboardId: 'my-dashboard-slug',
      filterMappings: [],
    },
  });
  expect(stringConfig?.targetDashboardId).toBe('my-dashboard-slug');
});
