import { createTheme } from '@mui/material/styles';

// Checkpoint 1D.1 — shared responsive breakpoints.
// Shell: >920px desktop sidebar; <=920px mobile bottom navigation +
// top-bar drawer toggle (see Dashboard.css). Component grids collapse
// at 700px/600px. Keep CSS media queries in sync with these values.
export const breakpoints = {
    values: { xs: 0, sm: 600, md: 920, lg: 1200, xl: 1536 },
};

const theme = createTheme({
    breakpoints,
    palette: {
        mode: 'light',
        primary: {
            main: '#69508C', // Lavender-note accent
            light: '#9278B0',
            dark: '#483360',
            contrastText: '#ffffff',
        },
        secondary: {
            main: '#47768B', // Blue-note accent
            light: '#8DBAD0',
            dark: '#305566',
            contrastText: '#ffffff',
        },
        background: {
            default: '#FAF8F2', // Light Gray for depth
            paper: '#FFFFFF',
        },
        text: {
            primary: '#30283D', // Nearly black
            secondary: '#665D6E', // Cool gray
        },
        error: {
            main: '#AD4034',
        },
        warning: {
            main: '#9D6500',
        },
        info: {
            main: '#3B82F6',
        },
        success: {
            main: '#47768B',
        },
    },
    typography: {
        fontFamily: '"Inter", "Roboto", "Helvetica", "Arial", sans-serif',
        h1: {
            fontWeight: 700,
            fontSize: '2.5rem',
            letterSpacing: '-0.02em',
        },
        h2: {
            fontWeight: 700,
            fontSize: '2rem',
            letterSpacing: '-0.01em',
        },
        h3: {
            fontWeight: 600,
            fontSize: '1.75rem',
        },
        h4: {
            fontWeight: 600,
            fontSize: '1.5rem',
        },
        h5: {
            fontWeight: 600,
            fontSize: '1.25rem',
        },
        h6: {
            fontWeight: 600,
            fontSize: '1rem',
        },
        button: {
            textTransform: 'none', // Remove uppercase from buttons
            fontWeight: 600,
        },
        body2: { fontSize: '0.9rem' },
    },
    shape: {
        borderRadius: 12, // More rounded corners
    },
    components: {
        MuiDialog: { styleOverrides: { paper: { borderRadius: '6px 6px 24px 6px', border: '1px solid #b6a9c5' } } },
        MuiDialogTitle: { styleOverrides: { root: { fontFamily: 'Georgia, serif', fontSize: '1.6rem', borderBottom: '1px dashed #DED7E5' } } },
        MuiTableHead: { styleOverrides: { root: { backgroundColor: '#F0EAF7', '& .MuiTableCell-root': { color: '#483360', fontWeight: 700 } } } },

        MuiButton: {
            styleOverrides: {
                root: {
                    borderRadius: '24px',
                    padding: '8px 24px',
                    boxShadow: 'none',
                    '&:hover': {
                        boxShadow: '0px 4px 12px rgba(0, 0, 0, 0.1)',
                    },
                },
                containedPrimary: {
                    background: '#30283D',
                    '&:hover': { background: '#69508C' },
                },
                containedSecondary: {
                    background: 'linear-gradient(135deg, #47768B 0%, #305566 100%)',
                },
            },
        },
        MuiPaper: {
            styleOverrides: {
                root: {
                    backgroundImage: 'none', // Remove default gradient in dark mode if switched
                },
                elevation1: {
                    boxShadow: '0px 2px 20px rgba(0, 0, 0, 0.05)', // Soft shadow
                    border: '1px solid rgba(0, 0, 0, 0.05)',
                },
            },
        },
        MuiCard: {
            styleOverrides: {
                root: {
                    borderRadius: '5px 5px 20px 5px',
                },
            },
        },
        MuiTextField: {
            styleOverrides: {
                root: {
                    '& .MuiOutlinedInput-root': {
                        borderRadius: '8px',
                        '& fieldset': {
                            borderColor: '#DED7E5',
                        },
                        '&:hover fieldset': {
                            borderColor: '#69508C',
                        },
                    },
                },
            },
        },
    },
});

export default theme;
