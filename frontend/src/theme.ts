import { createTheme, type PaletteOptions } from '@mui/material/styles';

const fontFamily = [
  '"IBM Plex Sans Variable"',
  '"IBM Plex Sans"',
  '-apple-system',
  'BlinkMacSystemFont',
  '"Segoe UI"',
  'Roboto',
  '"Helvetica Neue"',
  'Arial',
  'sans-serif',
  '"Apple Color Emoji"',
  '"Segoe UI Emoji"',
  '"Segoe UI Symbol"',
].join(', ');

const lightPalette: PaletteOptions = {
  mode: 'light',
  primary: {
    main: 'hsl(210, 100%, 45%)',
    light: 'hsl(210, 100%, 70%)',
    dark: 'hsl(210, 100%, 38%)',
    contrastText: '#fff',
  },
  secondary: {
    main: 'hsl(210, 14%, 13%)',
    light: 'hsl(210, 14%, 28%)',
    dark: 'hsl(210, 14%, 9%)',
    contrastText: '#fff',
  },
  background: {
    default: 'hsl(215, 15%, 97%)',
    paper: '#fff',
  },
  text: {
    primary: 'hsl(215, 15%, 12%)',
    secondary: 'hsl(215, 15%, 40%)',
  },
  divider: 'hsl(215, 15%, 92%)',
  success: {
    main: 'hsl(144, 72%, 37%)',
    light: 'hsl(144, 72%, 45%)',
    dark: 'hsl(144, 72%, 29%)',
    contrastText: '#fff',
  },
  warning: {
    main: 'hsl(48, 100%, 44%)',
    light: 'hsl(48, 100%, 55%)',
    dark: 'hsl(36, 100%, 34%)',
    contrastText: 'rgba(0, 0, 0, 0.87)',
  },
  error: {
    main: 'hsl(355, 98%, 46%)',
    light: 'hsl(355, 98%, 66%)',
    dark: 'hsl(355, 98%, 39%)',
    contrastText: '#fff',
  },
  info: {
    main: '#0288d1',
    light: '#4fc3f7',
    dark: '#01579b',
    contrastText: '#fff',
  },
};

const darkPalette: PaletteOptions = {
  mode: 'dark',
  primary: {
    main: 'hsl(210, 100%, 60%)',
    light: 'hsl(210, 100%, 70%)',
    dark: 'hsl(210, 100%, 45%)',
    contrastText: 'rgba(0, 0, 0, 0.87)',
  },
  secondary: {
    main: 'hsl(210, 14%, 87%)',
    light: 'hsl(210, 14%, 92%)',
    dark: 'hsl(210, 14%, 75%)',
    contrastText: 'rgba(0, 0, 0, 0.87)',
  },
  background: {
    default: 'hsl(210, 14%, 7%)',
    paper: 'hsl(210, 14%, 9%)',
  },
  text: {
    primary: '#fff',
    secondary: 'hsl(215, 15%, 75%)',
  },
  divider: 'hsla(210, 14%, 35%, 0.45)',
  success: {
    main: 'hsl(144, 72%, 41%)',
    light: 'hsl(144, 72%, 52%)',
    dark: 'hsl(144, 72%, 31%)',
    contrastText: '#fff',
  },
  warning: {
    main: 'hsl(48, 100%, 52%)',
    light: 'hsl(48, 100%, 62%)',
    dark: 'hsl(36, 100%, 40%)',
    contrastText: 'rgba(0, 0, 0, 0.87)',
  },
  error: {
    main: 'hsl(355, 98%, 66%)',
    light: 'hsl(355, 98%, 76%)',
    dark: 'hsl(355, 98%, 50%)',
    contrastText: 'rgba(0, 0, 0, 0.87)',
  },
  info: {
    main: '#29b6f6',
    light: '#4fc3f7',
    dark: '#0288d1',
    contrastText: 'rgba(0, 0, 0, 0.87)',
  },
};

const theme = createTheme({
  cssVariables: { colorSchemeSelector: 'data-mui-color-scheme' },
  colorSchemes: {
    light: { palette: lightPalette },
    dark: { palette: darkPalette },
  },
  shape: {
    borderRadius: 12,
  },
  typography: {
    fontFamily,
    h1: {
      fontFamily,
      fontWeight: 600,
      fontSize: 'clamp(2.25rem, 1.5rem + 2vw, 3rem)',
      lineHeight: 1.15,
      letterSpacing: '-0.02em',
    },
    h2: {
      fontFamily,
      fontWeight: 600,
      fontSize: 'clamp(1.75rem, 1.25rem + 1.2vw, 2.25rem)',
      lineHeight: 1.22,
      letterSpacing: '-0.015em',
    },
    h3: {
      fontFamily,
      fontWeight: 600,
      fontSize: '1.75rem',
      lineHeight: 1.25,
    },
    h4: {
      fontFamily,
      fontWeight: 600,
      fontSize: '1.5rem',
      lineHeight: 1.3,
      letterSpacing: '-0.01em',
    },
    h5: {
      fontFamily,
      fontWeight: 600,
      fontSize: '1.25rem',
      lineHeight: 1.4,
    },
    h6: {
      fontFamily,
      fontWeight: 600,
      fontSize: '1.0625rem',
      lineHeight: 1.5,
    },
    subtitle1: {
      fontWeight: 600,
      fontSize: '1rem',
      lineHeight: 1.5,
    },
    subtitle2: {
      fontWeight: 600,
      fontSize: '0.875rem',
      lineHeight: 1.57,
    },
    body1: {
      fontSize: '0.9375rem',
      lineHeight: 1.5,
    },
    body2: {
      fontSize: '0.875rem',
      lineHeight: 1.5,
    },
    button: {
      fontWeight: 600,
      textTransform: 'none',
      letterSpacing: 0,
    },
    caption: {
      fontSize: '0.75rem',
      lineHeight: 1.5,
    },
    overline: {
      fontWeight: 600,
      letterSpacing: '0.08em',
    },
  },
  components: {
    MuiCssBaseline: {
      styleOverrides: {
        body: {
          fontFamily,
        },
      },
    },
    MuiButton: {
      defaultProps: {
        disableElevation: true,
      },
      styleOverrides: {
        root: {
          borderRadius: 12,
          textTransform: 'none',
          fontWeight: 600,
          paddingInline: 16,
        },
        sizeSmall: {
          borderRadius: 10,
          paddingInline: 12,
        },
        sizeLarge: {
          borderRadius: 14,
          paddingInline: 22,
        },
      },
    },
    MuiIconButton: {
      styleOverrides: {
        root: {
          borderRadius: 12,
        },
      },
    },
    MuiPaper: {
      styleOverrides: {
        root: {
          backgroundImage: 'none',
        },
        rounded: {
          borderRadius: 12,
        },
        outlined: {
          borderColor: 'var(--mui-palette-divider)',
        },
      },
    },
    MuiCard: {
      styleOverrides: {
        root: {
          borderRadius: 12,
          border: '1px solid var(--mui-palette-divider)',
          backgroundImage: 'none',
          boxShadow: '0 4px 12px rgba(0, 0, 0, 0.06)',
        },
      },
    },
    MuiAppBar: {
      defaultProps: {
        color: 'inherit',
        elevation: 0,
      },
      styleOverrides: {
        root: {
          backgroundColor: 'var(--mui-palette-background-paper)',
          backgroundImage: 'none',
          color: 'var(--mui-palette-text-primary)',
          borderBottom: '1px solid var(--mui-palette-divider)',
          boxShadow: 'none',
        },
      },
    },
    MuiOutlinedInput: {
      styleOverrides: {
        root: {
          borderRadius: 12,
          backgroundColor: 'var(--mui-palette-background-paper)',
          '& .MuiOutlinedInput-notchedOutline': {
            borderColor: 'var(--mui-palette-divider)',
          },
          '&:hover .MuiOutlinedInput-notchedOutline': {
            borderColor: 'var(--mui-palette-text-secondary)',
          },
          '&.Mui-focused .MuiOutlinedInput-notchedOutline': {
            borderColor: 'var(--mui-palette-primary-main)',
            borderWidth: 1.5,
          },
        },
      },
    },
    MuiChip: {
      styleOverrides: {
        root: {
          fontWeight: 500,
        },
      },
    },
    MuiAlert: {
      styleOverrides: {
        root: {
          borderRadius: 12,
          alignItems: 'center',
        },
      },
    },
    MuiAccordion: {
      styleOverrides: {
        root: {
          borderRadius: 12,
          boxShadow: 'none',
          backgroundImage: 'none',
          '&:before': {
            display: 'none',
          },
          '&.Mui-expanded': {
            margin: 0,
          },
        },
      },
    },
    MuiMenu: {
      styleOverrides: {
        paper: {
          borderRadius: 12,
          border: '1px solid var(--mui-palette-divider)',
          boxShadow: '0 8px 24px rgba(0, 0, 0, 0.12)',
        },
      },
    },
    MuiDrawer: {
      styleOverrides: {
        paper: {
          backgroundImage: 'none',
        },
      },
    },
    MuiListItemButton: {
      styleOverrides: {
        root: {
          borderRadius: 10,
        },
      },
    },
    MuiToggleButton: {
      styleOverrides: {
        root: {
          textTransform: 'none',
          fontWeight: 600,
        },
      },
    },
  },
});

export default theme;
