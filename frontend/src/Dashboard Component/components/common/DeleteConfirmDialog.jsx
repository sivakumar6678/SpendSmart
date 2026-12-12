import PropTypes from 'prop-types';
import ConfirmDialog from './ConfirmDialog';

// Checkpoint 1D.2: thin destructive wrapper over ConfirmDialog.
// Kept so existing Budget/SavingGoal call sites are unchanged.
const DeleteConfirmDialog = ({ open, onClose, onConfirm, title, content }) => (
  <ConfirmDialog
    open={open}
    onClose={onClose}
    onConfirm={onConfirm}
    title={title}
    content={content}
    confirmLabel="Delete"
    destructive
  />
);

DeleteConfirmDialog.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  onConfirm: PropTypes.func,
  title: PropTypes.string.isRequired,
  content: PropTypes.node.isRequired,
};

export default DeleteConfirmDialog;