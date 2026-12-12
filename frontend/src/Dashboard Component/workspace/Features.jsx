import { useState } from 'react';
import PropTypes from 'prop-types';
import { Alert, Button, FormControlLabel, Switch } from '@mui/material';

import { optionalFeatures } from './featurePreferences';
import EcosystemSettings from './EcosystemSettings';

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
  return <>
    <header className="ledger-heading"><div><h1>Workspace settings</h1><p>Choose the optional pages you want in this browser. Your saved records stay available when you enable a page again.</p></div></header>
    <section className="ledger-panel">
      {error && <Alert severity="error">{error}</Alert>}
      {Object.entries(optionalFeatures).map(([key, label]) => <div key={key}>
        <FormControlLabel label={label} control={<Switch checked={features[key]} onChange={event => save({ ...features, [key]: event.target.checked })} />} />
      </div>)}
      <Button onClick={() => save(Object.fromEntries(Object.keys(optionalFeatures).map(key => [key, true])))}>Enable all pages</Button>
    </section>
    <EcosystemSettings />
  </>;
}
Features.propTypes = { features: PropTypes.object.isRequired, onChange: PropTypes.func.isRequired };
