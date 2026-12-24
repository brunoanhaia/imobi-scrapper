import { useEffect, useState, type ReactNode } from 'react';
import {

  Box,
  CircularProgress,
  Link as MuiLink,
  Paper,
  Stack,
  Typography,
} from '@mui/material';
import { AppButton as Button } from './components/AppButton';
import { BrowserRouter, Navigate, Route, Routes, useLocation, Link as RouterLink } from 'react-router-dom';
import { Layout } from './components/Layout';
import { BackupPage } from './pages/BackupPage';
import { DeckPage } from './pages/DeckPage';
import { DetailPage } from './pages/DetailPage';
import { ListPage } from './pages/ListPage';
import { LoginPage } from './pages/LoginPage';
import { SetupPage } from './pages/SetupPage';
import { StatusPage } from './pages/StatusPage';
import { TelegramPage } from './pages/TelegramPage';
import { pageTitle } from './pageTitle';
import { OfflineProvider, SessionProvider, ToastProvider, useSession } from './state';

function DocumentTitle() {
  const location = useLocation();
  const { session } = useSession();
  useEffect(() => {
    document.title = pageTitle(location.pathname, session?.city);
  }, [location.pathname, session?.city]);
  return null;
}

function Loading() {
  return (
    <Stack sx={{ alignItems: 'center', py: 4 }}>
      <CircularProgress aria-label="Carregando…" />
    </Stack>
  );
}

function ProtectedRoutes() {
  const { session, loading } = useSession();
  const location = useLocation();
  const [healthBanner, setHealthBanner] = useState('');

  if (loading) {
    return <Loading />;
  }
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  if (!session.configured) {
    return <Navigate to="/setup" replace />;
  }
  if (session.require_login && !session.authenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return (
    <OfflineProvider>
      <Layout healthBanner={healthBanner} setHealthBanner={setHealthBanner} />
    </OfflineProvider>
  );
}

function AdminOnly({ children }: Readonly<{ children: ReactNode }>) {
  const { session, loading } = useSession();
  if (loading) {
    return <Loading />;
  }
  if (!session?.authenticated) {
    return (
      <Box sx={{ maxWidth: 440, mx: 'auto', mt: { xs: 4, sm: 8 } }}>
        <Paper
          variant="outlined"
          sx={{ p: { xs: 3, sm: 4 }, boxShadow: '0 4px 12px rgba(0, 0, 0, 0.06)' }}
        >
          <Stack spacing={2}>
            <Typography variant="h4" component="h1">
              Acesso administrativo
            </Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              Entre na página administrativa para acessar esta área.
            </Typography>
            <Button component="a" href="/admin/login" variant="contained">
              Entrar no admin
            </Button>
            <MuiLink component={RouterLink} to="/novos">
              Voltar para os imóveis
            </MuiLink>
          </Stack>
        </Paper>
      </Box>
    );
  }
  return <>{children}</>;
}

export function App() {
  return (
    <BrowserRouter>
      <SessionProvider>
        <ToastProvider>
          <DocumentTitle />
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/setup" element={<SetupPage />} />
            <Route element={<ProtectedRoutes />}>
              <Route index element={<Navigate to="/novos" replace />} />
              <Route path="/novos" element={<ListPage key="novos" mode="novos" />} />
              <Route
                path="/interessados"
                element={<ListPage key="yes" mode="yes" />}
              />
              <Route path="/talvez" element={<ListPage key="maybe" mode="maybe" />} />
              <Route
                path="/descartados"
                element={<ListPage key="no" mode="no" />}
              />
              <Route path="/deck" element={<DeckPage />} />
              <Route path="/imovel/:id" element={<DetailPage />} />
              <Route
                path="/status"
                element={
                  <AdminOnly>
                    <StatusPage />
                  </AdminOnly>
                }
              />
              <Route
                path="/configuracoes/telegram"
                element={
                  <AdminOnly>
                    <TelegramPage />
                  </AdminOnly>
                }
              />
              <Route
                path="/backup"
                element={
                  <AdminOnly>
                    <BackupPage />
                  </AdminOnly>
                }
              />
              <Route path="*" element={<Navigate to="/novos" replace />} />
            </Route>
          </Routes>
        </ToastProvider>
      </SessionProvider>
    </BrowserRouter>
  );
}
