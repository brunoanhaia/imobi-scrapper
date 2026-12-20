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
import { ThemeModeToggle } from '../components/ThemeModeToggle';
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
      <AppBar position="sticky">
        <Toolbar>
          <MuiLink
            component={RouterLink}
            to="/novos"
            underline="none"
            color="primary"
            sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5, mr: 'auto' }}
          >
            <Typography variant="subtitle1" component="span" sx={{ fontWeight: 700 }}>
              Imóveis Rio Claro
            </Typography>
            <Typography
              component="span"
              variant="caption"
              sx={{ color: 'text.secondary', display: { xs: 'none', sm: 'inline' } }}
            >
              v{session?.version ?? ''}
            </Typography>
          </MuiLink>
          <ThemeModeToggle />
        </Toolbar>
      </AppBar>
      <Container maxWidth="xs" sx={{ pt: { xs: 4, sm: 8 } }}>
        <Paper
          variant="outlined"
          sx={{ p: { xs: 3, sm: 4 }, boxShadow: '0 4px 12px rgba(0, 0, 0, 0.06)' }}
        >
          <Typography variant="h4" component="h1" sx={{ mb: 1 }}>
            Entrar
          </Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3 }}>
            Acesse os imóveis e a sua triagem.
          </Typography>
          <Box component="form" onSubmit={handleSubmit}>
            <Stack spacing={2}>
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
              <Button variant="contained" size="large" type="submit" disabled={busy}>
                Entrar
              </Button>
            </Stack>
          </Box>
        </Paper>
      </Container>
    </>
  );
}
