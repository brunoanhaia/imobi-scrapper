import { useState, type FormEvent } from 'react';
import {
  Alert,
  AppBar,
  Box,
  Button,
  Container,
  Paper,
  Stack,
  TextField,
  Toolbar,
  Typography,
} from '@mui/material';
import { Navigate } from 'react-router-dom';
import { api, ApiError } from '../api';
import { useSafeNavigate } from '../navigation';
import { useSession } from '../state';

function setupErrorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return 'Não foi possível concluir a configuração.';
}

export function SetupPage() {
  const { session, loading, markConfigured } = useSession();
  const navigate = useSafeNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [token, setToken] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!loading && session?.configured) {
    return <Navigate to="/login" replace />;
  }

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api('/api/setup', {
        method: 'POST',
        json: { username, password, confirmation, token },
      });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 409)) {
        setError(setupErrorMessage(err));
        setBusy(false);
        return;
      }
    }
    markConfigured();
    navigate('/login', { replace: true });
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submit();
  };

  return (
    <>
      <AppBar position="sticky" sx={{ bgcolor: '#0f172a', color: 'common.white', border: 0 }}>
        <Toolbar sx={{ minHeight: 56, px: { xs: 1.5, sm: 2 } }}>
          <Typography component="span" sx={{ fontWeight: 700, fontSize: { xs: '0.95rem', sm: '1.05rem' } }}>
            Imóveis Rio Claro
          </Typography>
        </Toolbar>
      </AppBar>
      <Container maxWidth="xs" sx={{ pt: { xs: 3, sm: 6 } }}>
        <Paper variant="outlined" sx={{ p: { xs: 2.5, sm: 3 } }}>
          <Typography variant="h1" component="h1" sx={{ mb: 1 }}>
            Configuração inicial
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Crie a conta de administrador. Este formulário fica disponível apenas até a primeira
            conta ser criada.
          </Typography>
          <Box component="form" onSubmit={handleSubmit} autoComplete="off">
            <Stack spacing={1.5}>
              <TextField
                name="username"
                label="Usuário"
                required
                value={username}
                slotProps={{ htmlInput: { minLength: 3, maxLength: 64, pattern: '[A-Za-z0-9_.\\-]+' } }}
                onChange={(event) => {
                  setUsername(event.target.value);
                }}
              />
              <TextField
                name="password"
                label="Senha"
                type="password"
                required
                autoComplete="new-password"
                value={password}
                slotProps={{ htmlInput: { minLength: session?.min_password ?? 12 } }}
                onChange={(event) => {
                  setPassword(event.target.value);
                }}
              />
              <TextField
                name="confirmation"
                label="Confirme a senha"
                type="password"
                required
                autoComplete="new-password"
                value={confirmation}
                slotProps={{ htmlInput: { minLength: session?.min_password ?? 12 } }}
                onChange={(event) => {
                  setConfirmation(event.target.value);
                }}
              />
              <TextField
                name="token"
                label="Token de configuração"
                type="password"
                required
                autoComplete="off"
                value={token}
                slotProps={{ htmlInput: { spellCheck: false } }}
                onChange={(event) => {
                  setToken(event.target.value);
                }}
                helperText="O token fica em /app/data/setup_token no volume de estado. No container: docker compose exec app cat /app/data/setup_token."
              />
              {error && <Alert severity="warning">{error}</Alert>}
              <Button
                variant="contained"
                type="submit"
                disabled={busy}
                sx={{ bgcolor: 'success.light', color: 'success.dark' }}
              >
                Criar administrador
              </Button>
            </Stack>
          </Box>
        </Paper>
      </Container>
    </>
  );
}
