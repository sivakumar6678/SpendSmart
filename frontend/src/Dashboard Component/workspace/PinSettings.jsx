import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { Alert, Box, Button, Chip, Divider, TextField, Typography } from '@mui/material';
import { LockOutlined, LockResetOutlined, ShieldOutlined } from '@mui/icons-material';
import { apiService } from '../../services/api';
import { clearPin, pinConfigured } from '../../pinLock';
import './PinSettings.css';

export default function PinSettings({ recovery = false }) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [pin, setPin] = useState('');
  const [confirm, setConfirm] = useState('');
  const [password, setPassword] = useState('');

  useEffect(() => {
    apiService.get('/pin/status').then(setStatus).catch(e => setError(e.message));
  }, []);

  const save = async action => {
    if (action !== 'remove' && (pin !== confirm || !/^\d{6,12}$/.test(pin))) {
      setError('Enter matching 6–12 digit PIN values.');
      return;
    }
    setPending(true);
    setError('');
    try {
      await apiService.post('/pin/configure', { password, action, pin, minutes: 5 });
      apiService.balanceGrant = null;
      if (pinConfigured()) clearPin();
      if ('BroadcastChannel' in window) {
        const channel = new BroadcastChannel('spendsmart-security');
        channel.postMessage('refresh');
        channel.close();
      }
      window.location.reload();
    } catch (e) {
      setError(e.message);
    } finally {
      setPassword('');
      setPending(false);
    }
  };

  if (!status) return <Typography variant="body2" color="text.secondary">{error || 'Checking PIN settings…'}</Typography>;

  return <div className="pin-settings">
    <div className="pin-settings-hero">
      <span className="pin-settings-icon"><ShieldOutlined /></span>
      <div>
        <div className="pin-settings-title-row">
          <Typography component="h2" variant="h5">{recovery ? 'Reset balance PIN' : 'Balance protection'}</Typography>
          <Chip size="small" color={status.enabled ? 'success' : 'default'} label={status.enabled ? 'Enabled' : 'Disabled'} />
        </div>
        <Typography variant="body2" color="text.secondary">
          {status.enabled ? 'Your financial workspace requires a separate unlock.' : 'Add a second layer of protection beyond your account password.'}
        </Typography>
      </div>
    </div>

    {error && <Alert severity="error" className="pin-settings-alert">{error}</Alert>}

    {status.enabled && !recovery && (
      <Button className="pin-settings-lock" variant="outlined" startIcon={<LockOutlined />} onClick={() => window.dispatchEvent(new Event('spendsmart:lock-now'))}>
        Lock workspace now
      </Button>
    )}

    <Divider className="pin-settings-divider" />

    <div className="pin-settings-form">
      <TextField label="Account password" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} fullWidth />
      <TextField label="New PIN" type="password" autoComplete="new-password" inputProps={{ inputMode: 'numeric', maxLength: 12, pattern: '[0-9]*' }} value={pin} onChange={e => setPin(e.target.value.replace(/\D/g, ''))} helperText="Use 6–12 digits" fullWidth />
      <TextField label="Confirm PIN" type="password" autoComplete="new-password" inputProps={{ inputMode: 'numeric', maxLength: 12, pattern: '[0-9]*' }} value={confirm} onChange={e => setConfirm(e.target.value.replace(/\D/g, ''))} fullWidth />
      <div className="pin-settings-timeout"><span className="pin-settings-timeout-icon"><LockOutlined fontSize="small" /></span>
        <span><strong>Automatic lock</strong><small>Locks after 5 minutes without activity, including while this tab is in the background.</small></span>
        <Chip size="small" label="5 min" /></div>
    </div>

    <Box className="pin-settings-actions">
      <Button variant="contained" startIcon={recovery ? <LockResetOutlined /> : <ShieldOutlined />} disabled={!password || !pin || !confirm || pending} onClick={() => save(recovery ? 'reset' : status.enabled ? 'change' : 'setup')}>
        {recovery ? 'Reset PIN' : status.enabled ? 'Update protection' : 'Enable PIN'}
      </Button>
      {!recovery && (status.enabled || pinConfigured()) && (
        <Button color="error" disabled={!password || pending} onClick={() => save('remove')}>Remove PIN</Button>
      )}
    </Box>
  </div>;
}

PinSettings.propTypes = { recovery: PropTypes.bool };
