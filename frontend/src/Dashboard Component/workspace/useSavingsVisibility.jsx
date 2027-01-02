import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField } from '@mui/material';
import { Link } from 'react-router-dom';
import { apiService } from '../../services/api';

let savingsVisible = false;
const savingsListeners = new Set();
const subscribeToSavings = listener => {
  savingsListeners.add(listener);
  return () => savingsListeners.delete(listener);
};
const getSavingsVisibility = () => savingsVisible;
const updateSavingsVisibility = value => {
  savingsVisible = value;
  savingsListeners.forEach(listener => listener());
};

export function hideSavings() {
  updateSavingsVisibility(false);
}

export function useSavingsVisibility() {
  const verifying = useRef(null);
  const showSavings = useSyncExternalStore(subscribeToSavings, getSavingsVisibility, () => false);
  const [pinStatus, setPinStatus] = useState(null);
  const [retry, setRetry] = useState(0);
  const [pinOpen, setPinOpen] = useState(false);
  const [pin, setPin] = useState('');
  const [pinError, setPinError] = useState('');
  const [pinPending, setPinPending] = useState(false);

  useEffect(() => {
    let active = true;
    apiService.get('/pin/status').then(status => {
      if (active) setPinStatus(status);
    }).catch(() => {
      if (active) setPinStatus({ failed: true });
    });
    const hide = () => {
      verifying.current = null;
      setPin('');
      setPinOpen(false);
      setPinPending(false);
    };
    window.addEventListener('spendsmart:locked', hide);
    return () => {
      active = false;
      verifying.current = null;
      window.removeEventListener('spendsmart:locked', hide);
    };
  }, [retry]);

  const revealSavings = () => {
    setPinError('');
    setPinOpen(true);
  };

  const requestSavings = value => {
    const next = typeof value === 'function' ? value(showSavings) : value;
    if (next) revealSavings();
    else hideSavings();
  };

  const confirmSavings = async event => {
    event.preventDefault();
    if (verifying.current || !pinStatus?.enabled) return;
    const attempt = Symbol();
    verifying.current = attempt;
    setPinPending(true);
    setPinError('');
    try {
      const result = await apiService.post('/pin/unlock', { pin });
      if (verifying.current !== attempt) return;
      apiService.balanceGrant = result.grant;
      updateSavingsVisibility(true);
      setPinOpen(false);
      setPin('');
    } catch (error) {
      if (verifying.current === attempt) setPinError(error.message);
    } finally {
      if (verifying.current === attempt) {
        verifying.current = null;
        setPinPending(false);
      }
    }
  };

  const close = () => {
    if (pinPending) return;
    setPin('');
    setPinOpen(false);
  };

  const savingsPinDialog = (
    <Dialog open={pinOpen} onClose={close} maxWidth="xs" fullWidth>
      <form onSubmit={confirmSavings}>
        <DialogTitle>Reveal savings balances</DialogTitle>
        <DialogContent>
          <p>Enter your balance PIN. Savings stay visible only until you hide them or the workspace locks.</p>
          {pinStatus?.failed && <Alert severity="error" action={<Button onClick={() => {
            setPinStatus(null);
            setRetry(count => count + 1);
          }}>Retry</Button>}>Could not check your PIN settings.</Alert>}
          {pinStatus?.enabled === false && <Alert severity="info">Set up a balance PIN in Settings → Security before revealing savings.</Alert>}
          {pinError && <Alert severity="error" sx={{ mb: 1 }}>{pinError}</Alert>}
          <TextField autoFocus fullWidth margin="dense" label="Balance PIN" type="password"
            autoComplete="off" value={pin} disabled={!pinStatus?.enabled}
            inputProps={{ inputMode: 'numeric', maxLength: 12 }}
            onChange={event => setPin(event.target.value.replace(/\D/g, ''))} />
        </DialogContent>
        <DialogActions>
          <Button onClick={close} disabled={pinPending}>Cancel</Button>
          {pinStatus?.enabled === false && <Button component={Link} to="/dashboard/settings" onClick={close}>Open Settings</Button>}
          <Button type="submit" variant="contained" disabled={!pinStatus?.enabled || pinPending || pin.length < 6}>Reveal balances</Button>
        </DialogActions>
      </form>
    </Dialog>
  );

  const isSavingsLinked = row => row?.accountKind === 'savings' || row?.destinationKind === 'savings';
  const masked = row => !showSavings && isSavingsLinked(row);
  return { showSavings, setShowSavings: requestSavings, revealSavings, savingsPinDialog, isSavingsLinked, masked };
}

export const SAVINGS_MASK = '••••••';
