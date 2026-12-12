import PropTypes from 'prop-types';
import { useEffect, useState } from 'react';
import { Alert, Button, Stack } from '@mui/material';
import { Link } from 'react-router-dom';
import { apiService } from '../../services/api';

// Checkpoint 1D.1: guided onboarding with skip (APPLICATION_FLOW §01–02).
// Shown on Overview when the user has no account/wallet yet or has never
// dismissed the prompt. Dismissal is remembered in this browser only;
// creating an account hides it automatically. No data is invented —
// optional steps link to the existing pages.
const DISMISSED_KEY = 'spendsmart-onboarding-dismissed';

function onboardingDismissed() {
  try {
    return localStorage.getItem(DISMISSED_KEY) === '1';
  } catch {
    return true;
  }
}

function dismissOnboarding() {
  try {
    localStorage.setItem(DISMISSED_KEY, '1');
  } catch {
    // Preferences persistence is best-effort; failing closed hides the
    // prompt for this visit rather than blocking the workspace.
  }
}

export default function OnboardingPrompt({ onVisibleChange }) {
  const [show, setShow] = useState(false);

  useEffect(() => {
    if (onboardingDismissed()) return undefined;
    let active = true;
    apiService.get('/accounts')
      .then(data => {
        if (active && Array.isArray(data.accounts) && data.accounts.length === 0) {
          setShow(true);
          onVisibleChange?.(true);
        }
      })
      .catch(() => { /* Prompt is advisory; silent on fetch failure. */ });
    return () => { active = false; };
  }, [onVisibleChange]);

  if (!show) return null;

  const dismiss = () => {
    dismissOnboarding();
    setShow(false);
    onVisibleChange?.(false);
  };

  return <Alert severity="info" className="ledger-onboarding"
    action={<Stack direction="row" spacing={1}>
      <Button size="small" onClick={dismiss}>Skip for now</Button>
    </Stack>}>
    <strong>Welcome to SpendSmart.</strong>{' '}
    Start by adding a wallet or bank account with its opening balance, then record income and expenses.
    Optional pages such as budgets and goals can be enabled later in Settings.
    {' '}<Button component={Link} to="/dashboard/accounts" size="small">Add your first account</Button>
  </Alert>;
}

OnboardingPrompt.propTypes = { onVisibleChange: PropTypes.func };
