import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert, Button, Dialog, DialogActions, DialogContent, DialogContentText,
  DialogTitle, IconButton, TextField,
} from '@mui/material';
import { BackspaceOutlined, LockOutlined, ShieldOutlined } from '@mui/icons-material';
import { INACTIVITY_TIMEOUT_MS, clearUnlock, clearPin, isPinUnlocked, markPinUnlocked, pinConfigured, setPin, verifyPin } from '../../pinLock';
import { apiService } from '../../services/api';
import './PinGate.css';

// Phase 6: optional browser PIN lock gate. When no PIN is configured the
// gate passes through immediately. Unlock state lasts for this tab and
// is cleared after five minutes without activity.


export default function PinGate({ children, sessionId }) {
  const [unlocked, setUnlocked] = useState(() => !pinConfigured() || isPinUnlocked(sessionId));
  const [configured, setConfigured] = useState(pinConfigured);
  useEffect(() => {
    const refresh = () => setConfigured(pinConfigured());
    window.addEventListener('spendsmart:pin-changed', refresh);
    return () => window.removeEventListener('spendsmart:pin-changed', refresh);
  }, []);
  const [pin, setPinValue] = useState('');
  const [newPin, setNewPin] = useState('');
  const [error, setError] = useState('');
  const [resetOpen, setResetOpen] = useState(false);
  const [resetRequested, setResetRequested] = useState(false);
  const [resetEmail, setResetEmail] = useState('');
  const [resetPassword, setResetPassword] = useState('');
  const [resetError, setResetError] = useState('');
  const configuring = !configured;
  const activeValue = configuring ? newPin : pin;

  const unlock = async () => {
    setError('');
    const ok = await verifyPin(pin);
    if (!ok) { setError('Incorrect PIN'); return; }
    setUnlocked(true);
  };

  const createPin = async () => {
    setError('');
    try {
      await setPin(newPin);
      setUnlocked(true);
    } catch (e) {
      setError(e.message);
    }
  };

  const forgotPin = () => {
    setError('');
    setResetOpen(true);
  };

  const confirmReset = async () => {
    setResetError('');
    try {
      await apiService.post('/pin/reauth', {
        email: resetEmail,
        password: resetPassword,
      });
      clearPin();
      setPinValue('');
      setNewPin('');
      setResetPassword('');
      setError('');
      setResetRequested(true);
      setResetOpen(false);
      setUnlocked(false);
    } catch (reauthError) {
      setResetError(reauthError.message || 'Account verification failed');
    }
  };

  const setActiveValue = configuring ? setNewPin : setPinValue;
  const enterDigit = digit => {
    setError('');
    setActiveValue(value => value.length < 12 ? `${value}${digit}` : value);
  };
  const backspace = () => {
    setError('');
    setActiveValue(value => value.slice(0, -1));
  };

  useEffect(() => {
    if (!unlocked || !configured) return undefined;
    setPinValue('');
    setNewPin('');
    let inactivityTimer;
    let expires = Date.now() + INACTIVITY_TIMEOUT_MS;
    const lock = () => {
      clearUnlock();
      setUnlocked(false);
    };
    const resetInactivityTimer = () => {
      if (Date.now() >= expires) { lock(); return; }
      expires = Date.now() + INACTIVITY_TIMEOUT_MS;
      markPinUnlocked(sessionId);
      window.clearTimeout(inactivityTimer);
      inactivityTimer = window.setTimeout(lock, INACTIVITY_TIMEOUT_MS);
    };
    const handleVisibilityChange = () => {
      if (!document.hidden && Date.now() >= expires) lock();
    };

    const activityEvents = ['pointerdown', 'keydown', 'touchstart', 'scroll'];
    activityEvents.forEach(eventName => window.addEventListener(eventName, resetInactivityTimer, { passive: true }));
    document.addEventListener('visibilitychange', handleVisibilityChange);
    resetInactivityTimer();

    return () => {
      window.clearTimeout(inactivityTimer);
      activityEvents.forEach(eventName => window.removeEventListener(eventName, resetInactivityTimer));
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, [unlocked, configured, sessionId]);

  useEffect(() => {
    if (unlocked || resetOpen) return undefined;

    const handleKeyDown = event => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;

      if (/^\d$/.test(event.key)) {
        event.preventDefault();
        setError('');
        const appendDigit = value => value.length < 12 ? `${value}${event.key}` : value;
        if (configuring) setNewPin(appendDigit);
        else setPinValue(appendDigit);
      } else if (event.key === 'Backspace') {
        event.preventDefault();
        setError('');
        if (configuring) setNewPin(value => value.slice(0, -1));
        else setPinValue(value => value.slice(0, -1));
      } else if (event.key === 'Enter') {
        event.preventDefault();
        if (configuring && newPin.length >= 4) {
          setPin(newPin)
            .then(() => {
              setUnlocked(true);
            })
            .catch(e => setError(e.message));
        } else if (!configuring && pin.length >= 4) {
          verifyPin(pin).then(ok => {
            if (!ok) { setError('Incorrect PIN'); return; }
            setUnlocked(true);
          });
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [unlocked, configuring, pin, newPin, resetOpen]);

  if (unlocked) return children;

  return (
    <main className="pin-gate">
      <aside className="pin-gate-visual" aria-hidden="true">
        <div className="pin-gate-brand">
          <span className="pin-gate-brand-mark"><ShieldOutlined fontSize="small" /></span>
          SpendSmart
        </div>
        <div className="pin-gate-orbit" />
        <div className="pin-gate-lock"><LockOutlined sx={{ fontSize: 42 }} /></div>
        <div className="pin-gate-copy">
          <h2>Your money, just for you.</h2>
          <p>This browser PIN adds a quick layer of privacy to your everyday journal.</p>
        </div>
      </aside>

      <section className="pin-gate-main">
        <div className="pin-gate-mobile-brand">
          <span className="pin-gate-brand-mark"><ShieldOutlined fontSize="small" /></span>
          <strong>SpendSmart</strong>
        </div>
        <div className={`pin-gate-card${error ? ' error' : ''}`}>
          <div className="pin-gate-heading">
            <div className="pin-gate-icon"><LockOutlined /></div>
            <h1>{resetRequested ? 'Set a new PIN' : configuring ? 'Create an app PIN' : 'Welcome back'}</h1>
            <p>{configuring ? 'Choose 4 to 12 digits for this browser.' : 'Enter your PIN to continue.'}</p>
          </div>

          {error && <Alert severity="error" className="pin-gate-alert">{error}</Alert>}

          <div className="pin-gate-dots" aria-label={`${activeValue.length} PIN digits entered`}>
            {Array.from({ length: Math.max(4, Math.min(activeValue.length, 12)) }, (_, index) => (
              <span key={index} className={`pin-gate-dot${index < activeValue.length ? ' filled' : ''}`} />
            ))}
          </div>

          <div className="pin-gate-keypad" aria-label="PIN keypad">
            {['1','2','3','4','5','6','7','8','9'].map(digit => (
              <Button key={digit} className="pin-gate-key" onClick={() => enterDigit(digit)}>{digit}</Button>
            ))}
            <span />
            <Button className="pin-gate-key" onClick={() => enterDigit('0')}>0</Button>
            <IconButton className="pin-gate-key" aria-label="Delete last digit" onClick={backspace} disabled={!activeValue.length}>
              <BackspaceOutlined />
            </IconButton>
          </div>

          <div className="pin-gate-actions">
            {configuring ? (
              <>
                <Button className="pin-gate-primary" variant="contained" disabled={activeValue.length < 4} onClick={createPin}>Set PIN</Button>
                {!resetRequested && <Button className="pin-gate-text" onClick={() => setUnlocked(true)}>Skip for now</Button>}
              </>
            ) : (
              <>
                <Button className="pin-gate-primary" variant="contained" disabled={pin.length < 4} onClick={unlock}>Unlock</Button>
                <Button className="pin-gate-text" onClick={forgotPin}>Forgot PIN? Reset browser PIN</Button>
              </>
            )}
          </div>
        </div>
      </section>

      <Dialog open={resetOpen} onClose={() => setResetOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Verify account to reset PIN</DialogTitle>
        <DialogContent>
          <DialogContentText sx={{ mb: 2 }}>
            Confirm your SpendSmart account credentials. Your account and financial records stay unchanged.
          </DialogContentText>
          {resetError && <Alert severity="error" sx={{ mb: 2 }}>{resetError}</Alert>}
          <TextField
            autoComplete="email"
            label="Account email"
            type="email"
            fullWidth
            margin="dense"
            value={resetEmail}
            onChange={event => setResetEmail(event.target.value)}
          />
          <TextField
            autoComplete="current-password"
            label="Account password"
            type="password"
            fullWidth
            margin="dense"
            value={resetPassword}
            onChange={event => setResetPassword(event.target.value)}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setResetOpen(false)}>Cancel</Button>
          <Button color="primary" variant="contained" disabled={!resetEmail || !resetPassword} onClick={confirmReset}>Verify and reset PIN</Button>
        </DialogActions>
      </Dialog>
    </main>
  );
}

PinGate.propTypes = { sessionId: PropTypes.string.isRequired, children: PropTypes.node.isRequired };
