import { createTheme, type PaletteOptions } from '@mui/material/styles';

declare module '@mui/material/styles' {
  interface Palette {
    borderStrong: string;
  }

  interface PaletteOptions {
    borderStrong?: string;
  }
}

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

type SchemeName = 'light' | 'dark';

interface TokenPair {
  light: string;
  dark: string;
}

const tokens = {
  primaryMain: { light: 'hsl(212, 100%, 38%)', dark: 'hsl(210, 100%, 60%)' },
  primaryLight: { light: 'hsl(210, 100%, 70%)', dark: 'hsl(210, 100%, 70%)' },
  primaryDark: { light: 'hsl(210, 100%, 38%)', dark: 'hsl(210, 100%, 45%)' },
  primaryContrast: { light: '#fff', dark: 'rgba(0, 0, 0, 0.87)' },
  secondaryMain: { light: 'hsl(210, 14%, 13%)', dark: 'hsl(210, 14%, 87%)' },
  secondaryLight: { light: 'hsl(210, 14%, 28%)', dark: 'hsl(210, 14%, 92%)' },
  secondaryDark: { light: 'hsl(210, 14%, 9%)', dark: 'hsl(210, 14%, 75%)' },
  secondaryContrast: { light: '#fff', dark: 'rgba(0, 0, 0, 0.87)' },
  backgroundDefault: { light: 'hsl(215, 15%, 97%)', dark: 'hsl(210, 14%, 7%)' },
  backgroundPaper: { light: '#fff', dark: 'hsl(210, 14%, 9%)' },
  textPrimary: { light: 'hsl(215, 15%, 12%)', dark: '#fff' },
  textSecondary: { light: 'hsl(215, 15%, 40%)', dark: 'hsl(215, 15%, 75%)' },
  divider: { light: 'hsl(215, 15%, 92%)', dark: 'hsla(210, 14%, 35%, 0.45)' },
  borderStrong: { light: 'hsl(215, 15%, 55%)', dark: 'hsl(210, 14%, 40%)' },
  successMain: { light: 'hsl(144, 70%, 28%)', dark: 'hsl(144, 72%, 41%)' },
  successLight: { light: 'hsl(144, 72%, 45%)', dark: 'hsl(144, 72%, 52%)' },
  successDark: { light: 'hsl(144, 72%, 29%)', dark: 'hsl(144, 72%, 31%)' },
  successContrast: { light: '#fff', dark: '#fff' },
  warningMain: { light: 'hsl(48, 100%, 44%)', dark: 'hsl(48, 100%, 52%)' },
  warningLight: { light: 'hsl(48, 100%, 55%)', dark: 'hsl(48, 100%, 62%)' },
  warningDark: { light: 'hsl(36, 100%, 34%)', dark: 'hsl(36, 100%, 40%)' },
  warningContrast: { light: 'rgba(0, 0, 0, 0.87)', dark: 'rgba(0, 0, 0, 0.87)' },
  errorMain: { light: 'hsl(355, 98%, 46%)', dark: 'hsl(355, 98%, 66%)' },
  errorLight: { light: 'hsl(355, 98%, 66%)', dark: 'hsl(355, 98%, 76%)' },
  errorDark: { light: 'hsl(355, 98%, 39%)', dark: 'hsl(355, 98%, 50%)' },
  errorContrast: { light: '#fff', dark: 'rgba(0, 0, 0, 0.87)' },
  infoMain: { light: '#0277bd', dark: '#29b6f6' },
  infoLight: { light: '#4fc3f7', dark: '#4fc3f7' },
  infoDark: { light: '#01579b', dark: '#0288d1' },
  infoContrast: { light: '#fff', dark: 'rgba(0, 0, 0, 0.87)' },
} satisfies Record<string, TokenPair>;

function buildPalette(mode: SchemeName): PaletteOptions {
  const pick = (token: TokenPair) => (mode === 'light' ? token.light : token.dark);
  return {
    mode,
    primary: {
      main: pick(tokens.primaryMain),
      light: pick(tokens.primaryLight),
      dark: pick(tokens.primaryDark),
      contrastText: pick(tokens.primaryContrast),
    },
    secondary: {
      main: pick(tokens.secondaryMain),
      light: pick(tokens.secondaryLight),
      dark: pick(tokens.secondaryDark),
      contrastText: pick(tokens.secondaryContrast),
    },
    background: {
      default: pick(tokens.backgroundDefault),
      paper: pick(tokens.backgroundPaper),
    },
    text: {
      primary: pick(tokens.textPrimary),
      secondary: pick(tokens.textSecondary),
    },
    divider: pick(tokens.divider),
    borderStrong: pick(tokens.borderStrong),
    success: {
      main: pick(tokens.successMain),
      light: pick(tokens.successLight),
      dark: pick(tokens.successDark),
      contrastText: pick(tokens.successContrast),
    },
    warning: {
      main: pick(tokens.warningMain),
      light: pick(tokens.warningLight),
      dark: pick(tokens.warningDark),
      contrastText: pick(tokens.warningContrast),
    },
    error: {
      main: pick(tokens.errorMain),
      light: pick(tokens.errorLight),
      dark: pick(tokens.errorDark),
      contrastText: pick(tokens.errorContrast),
    },
    info: {
      main: pick(tokens.infoMain),
      light: pick(tokens.infoLight),
      dark: pick(tokens.infoDark),
      contrastText: pick(tokens.infoContrast),
    },
  };
}

const lightPalette = buildPalette('light');
const darkPalette = buildPalette('dark');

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
        '*:focus-visible': {
          outline: '2px solid var(--mui-palette-primary-main)',
          outlineOffset: 2,
        },
      },
    },
    MuiButtonBase: {
      styleOverrides: {
        root: {
          '&.Mui-focusVisible': {
            outline: '2px solid var(--mui-palette-primary-main)',
            outlineOffset: 2,
          },
        },
      },
    },
    MuiIconButton: {
      defaultProps: {
        size: 'medium',
      },
      styleOverrides: {
        root: {
          width: 40,
          height: 40,
          padding: 0,
          borderRadius: 12,
        },
        sizeSmall: {
          width: 40,
          height: 40,
          padding: 0,
          borderRadius: 12,
        },
        sizeLarge: {
          width: 40,
          height: 40,
          padding: 0,
          borderRadius: 12,
        },
      },
    },
    MuiButton: {
      defaultProps: {
        disableElevation: true,
        size: 'medium',
      },
      styleOverrides: {
        root: {
          height: 40,
          minHeight: 40,
          borderRadius: 12,
          textTransform: 'none',
          fontWeight: 600,
          fontSize: '0.875rem',
          paddingBlock: 0,
          paddingInline: 16,
          '&.MuiButton-containedPrimary:hover': {
            backgroundColor: 'var(--mui-palette-primary-dark)',
            '@media (prefers-color-scheme: dark)': {
              backgroundColor: 'var(--mui-palette-primary-main)',
              color: 'var(--mui-palette-primary-contrastText)',
            },
          },
        },
        sizeSmall: {
          height: 40,
          minHeight: 40,
          borderRadius: 12,
          fontSize: '0.875rem',
          paddingInline: 16,
        },
        sizeLarge: {
          height: 40,
          minHeight: 40,
          borderRadius: 12,
          fontSize: '0.875rem',
          paddingInline: 16,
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
        root: ({ theme }) => [
          {
            borderRadius: 12,
            border: '1px solid var(--mui-palette-divider)',
            backgroundImage: 'none',
            boxShadow: '0 4px 12px rgba(0, 0, 0, 0.06)',
          },
          theme.applyStyles('dark', {
            borderColor: 'var(--mui-palette-borderStrong)',
          }),
        ],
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
    MuiTextField: {
      defaultProps: {
        size: 'small',
      },
    },
    MuiOutlinedInput: {
      styleOverrides: {
        root: {
          borderRadius: 12,
          backgroundColor: 'transparent',
          '& .MuiOutlinedInput-notchedOutline': {
            borderColor: 'var(--mui-palette-borderStrong)',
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
          borderRadius: 12,
        },
      },
    },
    MuiToggleButton: {
      styleOverrides: {
        root: {
          height: 40,
          minHeight: 40,
          paddingBlock: 0,
          paddingInline: 12,
          textTransform: 'none',
          fontWeight: 600,
          fontSize: '0.875rem',
        },
        sizeSmall: {
          height: 40,
          minHeight: 40,
          paddingBlock: 0,
          paddingInline: 12,
          fontSize: '0.875rem',
        },
      },
    },
  },
});

export default theme;
