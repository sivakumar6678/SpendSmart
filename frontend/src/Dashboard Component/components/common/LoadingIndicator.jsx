import PropTypes from 'prop-types';
import { CircularProgress } from '@mui/material';

// Checkpoint 1D.2: single loading primitive. Replaces ad-hoc
// CircularProgress / "Loading…" paragraphs scattered across shell pages.
export default function LoadingIndicator({ label = 'Loading…', size = 24 }) {
  return <span className="ledger-loading" role="status">
    <CircularProgress size={size} aria-label={label} />
    <span>{label}</span>
  </span>;
}

LoadingIndicator.propTypes = {
  label: PropTypes.string,
  size: PropTypes.number,
};
