import { useState } from 'react';
import { apiService } from '../../services/api';
import PropTypes from 'prop-types';
import { Typography, Box, Button, Alert } from '@mui/material';

const LogoutSection = ({ onCancel }) => {
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const handleLogout = async () => {
    setPending(true);
    setError('');
    try {
      await apiService.auth.logout();
      // PIN is browser-local and should survive account login/logout.
      // Only remove the temporary unlock state for this tab.
      try { sessionStorage.removeItem('spendsmart-pin-unlocked'); } catch { /* best-effort */ }
      window.location.href = '/';
    } catch (error) { setError(error.message); }
    finally { setPending(false); }
  };

  return (
    <Box sx={{ textAlign: 'center', mt: 3 }}>
      {error && <Alert severity="error">{error}</Alert>}
      <Typography variant="h6" sx={{ mb: 2 }}>
        Are you sure you want to logout?
      </Typography>
      <Box sx={{ display: 'flex', justifyContent: 'center', gap: 2 }}>
        <Button variant="contained" onClick={handleLogout} disabled={pending} color="error">
          Yes
        </Button>
        <Button variant="contained" onClick={onCancel} disabled={pending}>
          No
        </Button>
      </Box>
    </Box>
  );
};

LogoutSection.propTypes = {
  onCancel: PropTypes.func.isRequired,
};

export default LogoutSection;
