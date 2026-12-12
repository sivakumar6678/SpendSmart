import PropTypes from 'prop-types';
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
} from '@mui/material';

// Checkpoint 1D.2: generalized confirmation dialog. DeleteConfirmDialog
// (kept for compatibility) renders this with destructive props, so existing
// call sites need no changes. Non-destructive confirmations (e.g. schedule
// pause/resume) can adopt it without new dialog boilerplate.
export default function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  content,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  destructive = false,
  pending = false,
}) {
  return <Dialog
    open={open}
    onClose={onClose}
    aria-labelledby="confirm-dialog-title"
    aria-describedby="confirm-dialog-description"
  >
    <DialogTitle id="confirm-dialog-title">{title}</DialogTitle>
    <DialogContent>
      <DialogContentText id="confirm-dialog-description">{content}</DialogContentText>
    </DialogContent>
    <DialogActions>
      <Button onClick={onClose} disabled={pending} color="primary">{cancelLabel}</Button>
      <Button
        onClick={onConfirm}
        disabled={!onConfirm || pending}
        color={destructive ? 'error' : 'primary'}
        variant="contained"
        autoFocus
      >
        {confirmLabel}
      </Button>
    </DialogActions>
  </Dialog>;
}

ConfirmDialog.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  onConfirm: PropTypes.func,
  title: PropTypes.string.isRequired,
  content: PropTypes.node.isRequired,
  confirmLabel: PropTypes.string,
  cancelLabel: PropTypes.string,
  destructive: PropTypes.bool,
  pending: PropTypes.bool,
};
