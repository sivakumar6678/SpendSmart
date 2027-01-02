import { useState } from 'react';
import PropTypes from 'prop-types';
import { Alert, Button, Chip, FormControlLabel, Switch } from '@mui/material';
import {
  AnalyticsOutlined, CalendarMonthOutlined, CategoryOutlined, InsightsOutlined,
  PieChartOutline, ReceiptLongOutlined, SavingsOutlined, TuneOutlined,
} from '@mui/icons-material';

import { optionalFeatures } from './featurePreferences';
import EcosystemSettings from './EcosystemSettings';

const featureIcons = {
  schedules: ReceiptLongOutlined,
  categories: CategoryOutlined,
  budgets: PieChartOutline,
  goals: SavingsOutlined,
  reports: ReceiptLongOutlined,
  insights: InsightsOutlined,
  achievements: InsightsOutlined,
  allocation: SavingsOutlined,
  planned: CalendarMonthOutlined,
  analytics: AnalyticsOutlined,
};

export default function Features({ features, onChange }) {
  const [error, setError] = useState('');
  const save = next => {
    try {
      localStorage.setItem('spendsmart-features', JSON.stringify(next));
      onChange(next);
      setError('');
    } catch {
      setError('This browser could not save your preferences.');
    }
  };
  const pages = Object.entries(optionalFeatures);
  const enabledCount = pages.filter(([key]) => features[key] !== false).length;
  return <>
    <header className="settings-page-header">
      <div>
        <span className="settings-kicker">PERSONAL WORKSPACE</span>
        <h1>Settings & security</h1>
        <p>Manage your workspace, privacy, sessions and financial data.</p>
      </div>
      <Chip className="settings-header-chip" icon={<TuneOutlined />} label={`${enabledCount} of ${pages.length} pages enabled`} />
    </header>
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

    <section className="settings-section">
      <div className="settings-section-heading">
        <div>
          <span className="settings-kicker">NAVIGATION</span>
          <h2>Optional workspace pages</h2>
          <p>Choose what appears in this browser. Your records remain stored when a page is disabled.</p>
        </div>
        <Button
          variant="outlined"
          size="small"
          onClick={() => save(Object.fromEntries(Object.keys(optionalFeatures).map(key => [key, true])))}
        >
          Enable all
        </Button>
      </div>
      <div className="settings-feature-grid">
        {pages.map(([key, label]) => {
          const Icon = featureIcons[key];
          const enabled = features[key] !== false;
          return (
            <article className={`settings-feature-card${enabled ? ' enabled' : ''}`} key={key}>
              <span className="settings-feature-icon"><Icon /></span>
              <div className="settings-feature-copy">
                <strong>{label}</strong>
                <small>{enabled ? 'Visible in navigation' : 'Hidden in navigation'}</small>
              </div>
              <FormControlLabel
                label={enabled ? 'On' : 'Off'}
                labelPlacement="start"
                control={<Switch
                  checked={enabled}
                  inputProps={{ 'aria-label': `${label} page` }}
                  onChange={event => save({ ...features, [key]: event.target.checked })}
                />}
              />
            </article>
          );
        })}
      </div>
    </section>
    <EcosystemSettings />
  </>;
}
Features.propTypes = { features: PropTypes.object.isRequired, onChange: PropTypes.func.isRequired };
