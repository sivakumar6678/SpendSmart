import { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField,
} from '@mui/material';
import { apiService } from '../../services/api';

export default function CustomCategoryDialog({ kind, open, onClose, onCreated }) {
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) {
      setName('');
      setError('');
    }
  }, [open, kind]);

  const save = async event => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const category = await apiService.post('/categories', { kind, name });
      onCreated(category.name);
      onClose();
    } catch (saveError) {
      setError(saveError.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={() => !saving && onClose()} fullWidth maxWidth="xs">
      <form onSubmit={save}>
        <DialogTitle>Add custom {kind === 'expense' ? 'expense category' : 'income source'}</DialogTitle>
        <DialogContent>
          {error && <Alert severity="error" sx={{ mt: 1, mb: 2 }}>{error}</Alert>}
          <TextField
            autoFocus required fullWidth label={kind === 'expense' ? 'Category name' : 'Income source'}
            value={name} onChange={event => setName(event.target.value)}
            inputProps={{ maxLength: 100 }}
            sx={{ mt: 1 }}
            helperText="This will be saved for future entries and filters."
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose} disabled={saving}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={saving || !name.trim()}>
            {saving ? 'Saving…' : 'Add'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

CustomCategoryDialog.propTypes = {
  kind: PropTypes.oneOf(['income', 'expense']).isRequired,
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  onCreated: PropTypes.func.isRequired,
};
