import { useState } from 'react';

// AUDIT-R3 (user decision 2026-12-12): savings privacy is per-visit —
// hidden on every app opening, revealed explicitly, never persisted
// (component state only, like the Accounts page since Checkpoint 2.1).
// Shared by History, Overview, Saving Goals and exports so masking is
// consistent everywhere.
export function useSavingsVisibility() {
  const [showSavings, setShowSavings] = useState(false);
  const isSavingsLinked = row => row?.accountKind === 'savings' || row?.destinationKind === 'savings';
  const masked = row => !showSavings && isSavingsLinked(row);
  return { showSavings, setShowSavings, isSavingsLinked, masked };
}

export const SAVINGS_MASK = '••••••';
