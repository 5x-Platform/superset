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
import { useState, useEffect, useCallback } from 'react';
import { SupersetClient, JsonObject } from '@superset-ui/core';
import { css, useTheme } from '@apache-superset/core/theme';
import { t } from '@apache-superset/core/translation';
import { logging } from '@apache-superset/core/utils';
import { Modal, Select, Button, Input } from '@superset-ui/core/components';
import { Icons } from '@superset-ui/core/components/Icons';
import type { DrillToDashboardConfig, FilterMapping } from './types';

interface DashboardOption {
  value: number;
  label: string;
}

interface DrillToDashboardConfigModalProps {
  chartId: number;
  chartName: string;
  initialConfig?: DrillToDashboardConfig;
  sourceColumns: string[];
  isVisible: boolean;
  closeModal: () => void;
  addSuccessToast: (message: string) => void;
  addDangerToast: (message: string) => void;
}

function DrillToDashboardConfigModal({
  chartId,
  chartName,
  initialConfig,
  sourceColumns,
  isVisible,
  closeModal,
  addSuccessToast,
  addDangerToast,
}: DrillToDashboardConfigModalProps) {
  const theme = useTheme();
  const [dashboards, setDashboards] = useState<DashboardOption[]>([]);
  const [loadingDashboards, setLoadingDashboards] = useState(false);
  const [targetDashboardId, setTargetDashboardId] = useState<
    number | string | undefined
  >(initialConfig?.targetDashboardId);
  const [filterMappings, setFilterMappings] = useState<FilterMapping[]>(
    initialConfig?.filterMappings || [],
  );
  const [saving, setSaving] = useState(false);

  // Fetch available dashboards
  useEffect(() => {
    if (!isVisible) return;
    setLoadingDashboards(true);
    SupersetClient.get({
      endpoint:
        '/api/v1/dashboard/?q=(page_size:100,order_column:dashboard_title,order_direction:asc)',
    })
      .then(({ json }) => {
        const options = (json.result || []).map(
          (d: JsonObject) => ({
            value: d.id,
            label: d.dashboard_title || `Dashboard ${d.id}`,
          }),
        );
        setDashboards(options);
      })
      .catch((err: Error) => {
        logging.error('Failed to fetch dashboards', err);
        addDangerToast(t('Failed to load dashboard list'));
      })
      .finally(() => setLoadingDashboards(false));
  }, [isVisible, addDangerToast]);

  const addMapping = useCallback(() => {
    setFilterMappings(prev => [
      ...prev,
      { sourceColumn: '', targetColumn: '' },
    ]);
  }, []);

  const removeMapping = useCallback((index: number) => {
    setFilterMappings(prev => prev.filter((_, i) => i !== index));
  }, []);

  const updateMapping = useCallback(
    (index: number, field: keyof FilterMapping, value: string) => {
      setFilterMappings(prev =>
        prev.map((m, i) => (i === index ? { ...m, [field]: value } : m)),
      );
    },
    [],
  );

  const handleSave = useCallback(async () => {
    if (!targetDashboardId) {
      addDangerToast(t('Please select a target dashboard'));
      return;
    }

    const validMappings = filterMappings.filter(
      m => m.sourceColumn && m.targetColumn,
    );

    setSaving(true);
    try {
      // Fetch current chart params
      const chartResponse = await SupersetClient.get({
        endpoint: `/api/v1/chart/${chartId}`,
      });
      const currentParams = JSON.parse(
        chartResponse.json.result.params || '{}',
      );

      // Update drillToDashboard config
      currentParams.drillToDashboard = {
        targetDashboardId,
        filterMappings: validMappings,
      };

      // Save back
      await SupersetClient.put({
        endpoint: `/api/v1/chart/${chartId}`,
        jsonPayload: { params: JSON.stringify(currentParams) },
      });

      addSuccessToast(t('Drill to dashboard configuration saved'));
      closeModal();
    } catch (err) {
      logging.error('Failed to save drill-to-dashboard config', err);
      addDangerToast(t('Failed to save configuration'));
    } finally {
      setSaving(false);
    }
  }, [
    chartId,
    targetDashboardId,
    filterMappings,
    addSuccessToast,
    addDangerToast,
    closeModal,
  ]);

  const handleRemoveConfig = useCallback(async () => {
    setSaving(true);
    try {
      const chartResponse = await SupersetClient.get({
        endpoint: `/api/v1/chart/${chartId}`,
      });
      const currentParams = JSON.parse(
        chartResponse.json.result.params || '{}',
      );
      delete currentParams.drillToDashboard;

      await SupersetClient.put({
        endpoint: `/api/v1/chart/${chartId}`,
        jsonPayload: { params: JSON.stringify(currentParams) },
      });

      addSuccessToast(t('Drill to dashboard configuration removed'));
      setTargetDashboardId(undefined);
      setFilterMappings([]);
      closeModal();
    } catch (err) {
      logging.error('Failed to remove drill-to-dashboard config', err);
      addDangerToast(t('Failed to remove configuration'));
    } finally {
      setSaving(false);
    }
  }, [chartId, addSuccessToast, addDangerToast, closeModal]);

  const sourceColumnOptions = sourceColumns.map(col => ({
    value: col,
    label: col,
  }));

  return (
    <Modal
      show={isVisible}
      onHide={closeModal}
      title={t('Configure drill to dashboard')}
      primaryButtonName={t('Save')}
      onHandledPrimaryAction={handleSave}
      primaryButtonLoading={saving}
      responsive
      css={css`
        .ant-modal-body {
          padding: ${theme.sizeUnit * 6}px;
        }
      `}
    >
      <div
        css={css`
          display: flex;
          flex-direction: column;
          gap: ${theme.sizeUnit * 4}px;
        `}
      >
        <div
          css={css`
            font-size: ${theme.fontSize}px;
            color: ${theme.colorTextLabel};
            margin-bottom: ${theme.sizeUnit}px;
          `}
        >
          {t(
            'Configure which dashboard to navigate to when a user clicks on data in the "%s" chart. Filter values from the clicked data point will be passed to the target dashboard.',
            chartName,
          )}
        </div>

        {/* Target Dashboard Selection */}
        <div>
          <div
            css={css`
              font-weight: ${theme.fontWeightStrong};
              margin-bottom: ${theme.sizeUnit}px;
            `}
          >
            {t('Target dashboard')}
          </div>
          <Select
            ariaLabel={t('Select target dashboard')}
            options={dashboards}
            value={targetDashboardId as number}
            onChange={(val: number) => setTargetDashboardId(val)}
            loading={loadingDashboards}
            placeholder={t('Select a dashboard...')}
            showSearch
            allowClear
          />
        </div>

        {/* Filter Mappings */}
        <div>
          <div
            css={css`
              font-weight: ${theme.fontWeightStrong};
              margin-bottom: ${theme.sizeUnit}px;
            `}
          >
            {t('Filter mappings')}
          </div>
          <div
            css={css`
              font-size: ${theme.fontSize}px;
              color: ${theme.colorTextLabel};
              margin-bottom: ${theme.sizeUnit * 2}px;
            `}
          >
            {t(
              'Map columns from this chart to filter columns on the target dashboard. When a user clicks data, the clicked values will be forwarded as filters.',
            )}
          </div>

          {filterMappings.map((mapping, index) => (
            <div
              key={`mapping-${index}`}
              css={css`
                display: flex;
                align-items: center;
                gap: ${theme.sizeUnit * 2}px;
                margin-bottom: ${theme.sizeUnit * 2}px;
              `}
            >
              <Select
                ariaLabel={t('Source column')}
                options={sourceColumnOptions}
                value={mapping.sourceColumn || undefined}
                onChange={(val: string) =>
                  updateMapping(index, 'sourceColumn', val)
                }
                placeholder={t('Source column')}
                showSearch
                css={css`
                  flex: 1;
                `}
              />
              <Icons.ArrowRightOutlined
                iconSize="m"
                iconColor={theme.colorTextLabel}
              />
              <Input
                value={mapping.targetColumn}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                  updateMapping(index, 'targetColumn', e.target.value)
                }
                placeholder={t('Target column name')}
                css={css`
                  flex: 1;
                `}
              />
              <Button
                buttonStyle="link"
                onClick={() => removeMapping(index)}
                aria-label={t('Remove mapping')}
                css={css`
                  color: ${theme.colorError};
                `}
              >
                <Icons.DeleteOutlined iconSize="m" />
              </Button>
            </div>
          ))}

          <Button
            buttonStyle="dashed"
            onClick={addMapping}
            css={css`
              width: 100%;
            `}
          >
            <Icons.PlusOutlined iconSize="s" />
            {t('Add filter mapping')}
          </Button>
        </div>

        {/* Remove configuration */}
        {initialConfig && (
          <div
            css={css`
              border-top: 1px solid ${theme.colorBorderSecondary};
              padding-top: ${theme.sizeUnit * 3}px;
            `}
          >
            <Button
              buttonStyle="link"
              onClick={handleRemoveConfig}
              loading={saving}
              css={css`
                color: ${theme.colorError};
              `}
            >
              {t('Remove drill to dashboard configuration')}
            </Button>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default DrillToDashboardConfigModal;
