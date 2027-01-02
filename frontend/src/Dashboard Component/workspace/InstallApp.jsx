import { useEffect, useState } from 'react';
import { Alert, Button } from '@mui/material';
import { canInstall, install, standalone } from '../../install';

export default function InstallApp() {
  const [active, setActive] = useState(standalone);
  const [ready, setReady] = useState(canInstall);
  const [help, setHelp] = useState(false);
  useEffect(() => {
    const update = () => { setActive(standalone()); setReady(canInstall()); };
    window.addEventListener('spendsmart:install', update);
    return () => window.removeEventListener('spendsmart:install', update);
  }, []);
  if (active) return null;
  return <section className="ledger-panel">
    <h2>SpendSmart on your device</h2>
    <p>Open from your home screen or desktop. Checking balances requires a connection.</p>
    <Button variant="outlined" onClick={async () => {
      if (!ready) { setHelp(!help); return; }
      try { await install(); } catch { setHelp(true); }
    }}>Install App</Button>
    {help && <Alert severity="info" sx={{ mt: 2 }}>
      On iPhone or iPad, open in Safari and choose Share → Add to Home Screen.
      On Android or desktop, look for Install app or Add to Home screen in your browser menu.
      Use HTTPS and a browser that supports installation. If the option is unavailable, bookmark this page.
    </Alert>}
  </section>;
}
