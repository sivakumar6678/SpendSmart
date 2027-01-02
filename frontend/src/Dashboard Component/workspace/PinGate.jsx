import { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert, Button, Dialog, DialogActions, DialogContent, DialogContentText,
  DialogTitle, IconButton, TextField,
} from '@mui/material';
import { BackspaceOutlined, LockOutlined } from '@mui/icons-material';
import { INACTIVITY_TIMEOUT_MS, clearUnlock, clearPin, isPinUnlocked, markPinUnlocked, pinConfigured, verifyPin } from '../../pinLock';
import { apiService } from '../../services/api';
import './PinGate.css';
import PinSettings from './PinSettings';
import { hideSavings } from './useSavingsVisibility';

function PinVisual({ browser = false }) {
  return <aside className="pin-gate-visual" aria-hidden="true">
    <div className="pin-gate-brand">
      <img src="/icon-192.png" alt="" /><strong>SpendSmart</strong>
    </div>
    <div className="pin-gate-orbit" />
    <div className="pin-gate-lock"><LockOutlined sx={{ fontSize: browser ? 42 : 24 }} /></div>
    <div className="pin-gate-copy">
      <h2>{browser ? 'Your money, just for you.' : 'Your balances are hidden.'}</h2>
      <p>{browser ? 'This browser PIN adds a quick layer of privacy to your everyday journal.' :
        'Unlock to view your accounts, savings and activity.'}</p>
    </div>
  </aside>;
}

PinVisual.propTypes = { browser: PropTypes.bool };

// Phase 6: optional browser PIN lock gate. When no PIN is configured the
// gate passes through immediately. Unlock state lasts for this tab and
// is cleared after five minutes without activity.


function BrowserPinGate({ children, sessionId }) {
  const [unlocked, setUnlocked] = useState(() => !pinConfigured() || isPinUnlocked(sessionId));
  const configured = pinConfigured();
  const [pin, setPinValue] = useState('');
  const [error, setError] = useState('');
  const [resetOpen, setResetOpen] = useState(false);
  const [resetEmail, setResetEmail] = useState('');
  const [resetPassword, setResetPassword] = useState('');
  const [resetError, setResetError] = useState('');
  const [dotAnimations, setDotAnimations] = useState({});
  const activeValue = pin;

  const unlock = async () => {
    setError('');
    const ok = await verifyPin(pin);
    if (!ok) {
      setError('Incorrect PIN');
      return;
    }
    setUnlocked(true);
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
      setResetPassword('');
      setError('');
      setResetOpen(false);
      setUnlocked(true);
    } catch (reauthError) {
      setResetError(reauthError.message || 'Account verification failed');
    }
  };

  const enterDigit = digit => {
    setError('');
    const newPin = pin.length < 12 ? `${pin}${digit}` : pin;
    setPinValue(newPin);
    // Animate the newly filled dot
    setDotAnimations(prev => ({
      ...prev,
      [newPin.length - 1]: Date.now()
    }));
  };
  const backspace = () => {
    setError('');
    setPinValue(value => value.slice(0, -1));
  };

  useEffect(() => {
    if (!unlocked || !configured) return undefined;
    setPinValue('');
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
      if (document.hidden) return;
      if (Date.now() >= expires) lock();
      else resetInactivityTimer();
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
        setPinValue(appendDigit);
      } else if (event.key === 'Backspace') {
        event.preventDefault();
        setError('');
        setPinValue(value => value.slice(0, -1));
      } else if (event.key === 'Enter') {
        event.preventDefault();
        if (pin.length >= 4) {
          verifyPin(pin).then(ok => {
            if (!ok) { setError('Incorrect PIN'); return; }
            setUnlocked(true);
          });
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [unlocked, pin, resetOpen]);

  if (unlocked) return children;

  return (
    <main className="pin-gate pin-gate-browser">
      <PinVisual browser />
      <section className="pin-gate-main">
        <div className={`pin-gate-card${error ? ' error' : ''}`}>
          <div className="pin-gate-heading">
            <div className="pin-gate-icon"><LockOutlined /></div>
            <h1>Unlock this browser</h1>
            <p>Enter your existing browser PIN. Upgrade in Settings → Security for server protection.</p>
          </div>

          {error && <Alert severity="error" className="pin-gate-alert">{error}</Alert>}

          <div className="pin-gate-dots" aria-label={`${activeValue.length} PIN digits entered`}>
            {Array.from({ length: Math.max(4, Math.min(activeValue.length, 12)) }, (_, index) => {
              const isFilled = index < activeValue.length;
              const dotKey = index;
              const shouldAnimate = dotAnimations[dotKey] && isFilled;
              return (
                <span
                  key={index}
                  className={`pin-gate-dot${isFilled ? ' filled' : ''}${shouldAnimate ? ' animate' : ''}`}
                  style={{
                    animationDelay: `${index * 0.05}s`,
                    animationDuration: shouldAnimate ? '0.3s' : '0s'
                  }}
                />
              );
            })}
          </div>

          <div className="pin-gate-keypad" aria-label="PIN keypad">
            {['1','2','3','4','5','6','7','8','9'].map(digit => (
              <Button
                key={digit}
                className="pin-gate-key"
                onClick={() => {
                  enterDigit(digit);
                  if (window.navigator?.vibrate) window.navigator.vibrate(15);
                }}
              >{digit}</Button>
            ))}
            <span />
            <Button
              className="pin-gate-key"
              onClick={() => {
                enterDigit('0');
                if (window.navigator?.vibrate) window.navigator.vibrate(15);
              }}
            >0</Button>
            <IconButton
              className="pin-gate-key"
              aria-label="Delete last digit"
              onClick={() => {
                backspace();
                if (window.navigator?.vibrate) window.navigator.vibrate(50);
              }}
              disabled={!activeValue.length}
            >
              <BackspaceOutlined />
            </IconButton>
          </div>

          <div className="pin-gate-actions">
            <Button
              className="pin-gate-primary"
              variant="contained"
              disabled={pin.length < 4}
              onClick={unlock}
            >Unlock</Button>
            <Button className="pin-gate-text" onClick={forgotPin}>Forgot PIN? Reset browser PIN</Button>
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
          <Button color="primary" variant="contained" disabled={!resetEmail || !resetPassword} onClick={confirmReset}>Verify and remove browser PIN</Button>
        </DialogActions>
      </Dialog>
    </main>
  );
}

BrowserPinGate.propTypes = { sessionId: PropTypes.string.isRequired, children: PropTypes.node.isRequired };


// The grant only lives in the API client for the current page. A fresh page
// must unlock again, even when the login cookie is still valid.
export default function PinGate({ children, sessionId }) {
  const [status, setStatus] = useState(null);
  const attempt = useRef(null);
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [recovery, setRecovery] = useState(false);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    let live = true;
    const locked = () => {
      attempt.current = null;
      hideSavings();
      apiService.balanceGrant = null;
      setPending(false);
      setStatus(old => ({ ...old, enabled: true, locked: true }));
      setValue('');
    };
    window.addEventListener('spendsmart:locked', locked);
    const channel = 'BroadcastChannel' in window ? new BroadcastChannel('spendsmart-security') : null;
    if (channel) channel.onmessage = () => window.location.reload();
    apiService.get('/pin/status').then(data => { if (live) setStatus(data); })
      .catch(e => { if (live) setError(e.message); });
    return () => {
      live = false;
      channel?.close();
      attempt.current = null;
      hideSavings();
      apiService.balanceGrant = null;
      window.removeEventListener('spendsmart:locked', locked);
    };
  }, [sessionId]);

  useEffect(() => {
    if (!status?.enabled || status.locked) return;
    const interval = 5 * 60 * 1000;
    let renewed = Date.now();
    let expires = renewed + interval;
    let timer;
    const lock = () => {
      if (apiService.balanceGrant) apiService.post('/pin/lock', {}).catch(() => {});
      window.dispatchEvent(new Event('spendsmart:locked'));
    };
    const activity = () => {
      const now = Date.now();
      if (now >= expires) { lock(); return; }
      if (now - renewed >= 15000) {
        renewed = now;
        apiService.post('/pin/activity', {}).catch(lock);
      }
      expires = now + interval;
      clearTimeout(timer);
      timer = setTimeout(lock, interval);
    };
    const events = ['pointerdown', 'keydown', 'scroll', 'touchstart'];
    events.forEach(name => window.addEventListener(name, activity, { passive: true }));
    window.addEventListener('spendsmart:lock-now', lock);
    window.addEventListener('pagehide', lock);
    const handleVisibilityChange = () => {
      if (document.hidden) return;
      if (Date.now() >= expires) lock();
      else activity();
    };
    document.addEventListener('visibilitychange', handleVisibilityChange);
    activity();
    return () => {
      clearTimeout(timer);
      events.forEach(name => window.removeEventListener(name, activity));
      window.removeEventListener('spendsmart:lock-now', lock);
      window.removeEventListener('pagehide', lock);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, [status]);

  const unlock = async event => {
    event.preventDefault();
    if (attempt.current) return;
    const token = Symbol();
    attempt.current = token;
    setPending(true);
    setError('');
    try {
      const result = await apiService.post('/pin/unlock', { pin: value });
      if (attempt.current !== token) return;
      apiService.balanceGrant = result.grant;
      setStatus({ enabled: true, locked: false, minutes: result.minutes });
    } catch (e) {
      if (attempt.current === token) setError(e.message);
    } finally {
      if (attempt.current === token) {
        attempt.current = null;
        setValue('');
        setPending(false);
      }
    }
  };
  if (!status) return <div role="status">{error || 'Checking balance protection…'}{error && <Button onClick={() => window.location.reload()}>Retry</Button>}</div>;
  if (!status.enabled) return <BrowserPinGate sessionId={sessionId}>{children}</BrowserPinGate>;
  if (!status.locked) return children;
  return <main className={recovery ? 'pin-gate pin-gate-recovery' : 'pin-gate'}>
    <PinVisual />
    <section className="pin-gate-main">
      <div className="pin-gate-card">
        {recovery ? <><PinSettings recovery /><Button onClick={() => setRecovery(false)}>Back to unlock</Button></> :
          <form className="pin-unlock-form" onSubmit={unlock}>
            <div className="pin-gate-heading"><h1>Unlock SpendSmart</h1><p>Enter your balance PIN.</p></div>
            {error && <Alert severity="error">{error}</Alert>}
            <TextField fullWidth margin="normal" type="password" label="Balance PIN" value={value} autoComplete="off"
              inputProps={{ inputMode: 'numeric', maxLength: 12 }} onChange={e => setValue(e.target.value.replace(/[^0-9]/g, ''))} />
            <Button fullWidth type="submit" variant="contained" disabled={pending || value.length < 6}>Unlock</Button>
            <div className="pin-unlock-links">
              <Button onClick={() => { setValue(''); setError(''); setRecovery(true); }}>Forgot PIN?</Button>
              <Button onClick={async () => { try { await apiService.auth.logout(); window.location.replace('/login'); } catch (e) { setError(e.message); } }}>Sign out</Button>
            </div>
          </form>}
      </div>
    </section>
  </main>;
}

PinGate.propTypes = BrowserPinGate.propTypes;
