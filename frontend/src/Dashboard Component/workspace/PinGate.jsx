import { useState } from 'react';
import PropTypes from 'prop-types';
import { Alert, Button, Stack, TextField, Typography } from '@mui/material';
import { pinConfigured, setPin, verifyPin } from '../../pinLock';

// Phase 6: optional browser PIN lock gate. When no PIN is configured the
// gate passes through immediately. Unlock state lasts for this tab
// session (sessionStorage flag); reloading the tab re-locks.
const UNLOCKED_KEY = 'spendsmart-pin-unlocked';

export default function PinGate({ children }) {
  const [unlocked, setUnlocked] = useState(() => {
    try { return sessionStorage.getItem(UNLOCKED_KEY) === '1' || !pinConfigured(); }
    catch { return !pinConfigured(); }
  });
  const [pin, setPinValue] = useState('');
  const [newPin, setNewPin] = useState('');
  const [error, setError] = useState('');

  if (unlocked) return children;

  const unlock = async () => {
    setError('');
    const ok = await verifyPin(pin);
    if (!ok) { setError('Incorrect PIN'); return; }
    try { sessionStorage.setItem(UNLOCKED_KEY, '1'); } catch { /* best-effort */ }
    setUnlocked(true);
  };

  const createPin = async () => {
    setError('');
    try {
      await setPin(newPin);
      try { sessionStorage.setItem(UNLOCKED_KEY, '1'); } catch { /* best-effort */ }
      setUnlocked(true);
    } catch (e) {
      setError(e.message);
    }
  };

  const configuring = !pinConfigured();
  return (
    <Stack spacing={2} sx={{ maxWidth: 360, mx: 'auto', mt: 8, p: 3 }} className="ledger-panel">
      <Typography variant="h6">{configuring ? 'Set an app PIN (optional)' : 'Enter your PIN'}</Typography>
      <Typography variant="body2" color="text.secondary">
        This locks the app in this browser only. Your sign-in session is unchanged.
      </Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {configuring ? (
        <>
          <TextField label="New PIN (4–12 digits)" type="password" inputMode="numeric"
            value={newPin} onChange={e => setNewPin(e.target.value)} />
          <Button variant="contained" onClick={createPin}>Set PIN</Button>
          <Button onClick={() => setUnlocked(true)}>Skip for now</Button>
        </>
      ) : (
        <>
          <TextField label="PIN" type="password" inputMode="numeric" autoFocus
            value={pin} onChange={e => setPinValue(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') unlock(); }} />
          <Button variant="contained" onClick={unlock}>Unlock</Button>
        </>
      )}
    </Stack>
  );
}

PinGate.propTypes = { children: PropTypes.node.isRequired };
