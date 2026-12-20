import { useState, type FormEvent } from 'react';
import {
  Alert,
  AppBar,
  Box,
  Button,
  Container,
  Link as MuiLink,
  Paper,
  Stack,
  TextField,
  Toolbar,
  Typography,
} from '@mui/material';
import { Link as RouterLink, Navigate, useLocation } from 'react-router-dom';
import { ApiError } from '../api';
import { useSession } from '../state';

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function loginTarget(state: unknown): string | { pathname: string; search?: string; hash?: string } {
  if (!isRecord(state) || !isRecord(state.from)) return '/novos';
  const from = state.from;
  if (typeof from.pathname !== 'string' || from.pathname === '/login') return '/novos';
  const target: { pathname: string; search?: string; hash?: string } = {
    pathname: from.pathname,
  };
  if (typeof from.search === 'string') target.search = from.search;
  if (typeof from.hash === 'string') target.hash = from.hash;
  return target;
}

export function LoginPage() {
  const { session, login, loading } = useSession();
  const location = useLocation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!loading && session && !session.configured) {
    return <Navigate to="/setup" replace />;
  }
  if (!loading && session?.authenticated) {
    return <Navigate to={loginTarget(location.state)} replace />;
  }
  if (!loading && session && !session.require_login) {
    return <Navigate to="/novos" replace />;
  }

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível entrar.');
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submit();
  };

  return (
    <>
      <AppBar position="sticky" sx={{ bgcolor: '#0f172a', color: 'common.white', border: 0 }}>
        <Toolbar sx={{ minHeight: 56, px: { xs: 1.5, sm: 2 } }}>
          <MuiLink
            component={RouterLink}
            to="/novos"
            underline="none"
            color="inherit"
            sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5 }}
          >
            <Typography component="span" sx={{ fontWeight: 700, fontSize: { xs: '0.95rem', sm: '1.05rem' } }}>
              Imóveis Rio Claro
            </Typography>
            <Typography
              component="span"
              variant="caption"
              sx={{ display: { xs: 'none', sm: 'inline' }, opacity: 0.7 }}
            >
              v{session?.version ?? ''}
            </Typography>
          </MuiLink>
        </Toolbar>
      </AppBar>
      <Container maxWidth="xs" sx={{ pt: { xs: 4, sm: 8 } }}>
        <Paper variant="outlined" sx={{ p: { xs: 2.5, sm: 3 } }}>
          <Typography variant="h1" component="h1" sx={{ mb: 2 }}>
            Entrar
          </Typography>
          <Box component="form" onSubmit={handleSubmit}>
            <Stack spacing={1.5}>
              <TextField
                name="username"
                label="Usuário"
                autoComplete="username"
                required
                value={username}
                onChange={(event) => {
                  setUsername(event.target.value);
                }}
              />
              <TextField
                name="password"
                label="Senha"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                }}
              />
              {error && <Alert severity="warning">{error}</Alert>}
              <Button
                variant="contained"
                type="submit"
                disabled={busy}
                sx={{ bgcolor: 'success.light', color: 'success.dark' }}
              >
                Entrar
              </Button>
            </Stack>
          </Box>
        </Paper>
      </Container>
    </>
  );
}
