import '@fontsource-variable/ibm-plex-sans';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { CssBaseline } from '@mui/material';
import { ThemeProvider } from '@mui/material/styles';
import { App } from './App';
import theme from './theme';

const container = document.getElementById('root');
if (!container) {
  throw new Error('Elemento root não encontrado.');
}

createRoot(container).render(
  <StrictMode>
    <ThemeProvider
      theme={theme}
      defaultMode="system"
      modeStorageKey="imovel.tema"
      disableTransitionOnChange
    >
      <CssBaseline />
      <App />
    </ThemeProvider>
  </StrictMode>,
);
