import PropTypes from 'prop-types';
import { Typography } from '@mui/material';

// Checkpoint 1D.2: single empty-state primitive for list/panel placeholders
// ("No X yet", "No records found", …). `message` is required so call sites
// stay explicit; `action` holds an optional existing control (Link/Button).
export default function EmptyState({ message, action }) {
  return <div className="ledger-empty-state">
    <Typography color="text.secondary">{message}</Typography>
    {action}
  </div>;
}

EmptyState.propTypes = {
  message: PropTypes.node.isRequired,
  action: PropTypes.node,
};
