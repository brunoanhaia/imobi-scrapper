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
import { ThemeModeToggle } from '../components/ThemeModeToggle';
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
      <AppBar position="sticky">
        <Toolbar>
          <Typography variant="subtitle1" component="span" color="primary" sx={{ fontWeight: 700, mr: 'auto' }}>
            Imóveis Rio Claro
          </Typography>
          <ThemeModeToggle />
        </Toolbar>
      </AppBar>
      <Container maxWidth="xs" sx={{ pt: { xs: 4, sm: 8 } }}>
        <Paper
          variant="outlined"
          sx={{ p: { xs: 3, sm: 4 }, boxShadow: '0 4px 12px rgba(0, 0, 0, 0.06)' }}
        >
          <Typography variant="h4" component="h1" sx={{ mb: 1 }}>
            Configuração inicial
          </Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3 }}>
            Crie a conta de administrador. Este formulário fica disponível apenas até a primeira
            conta ser criada.
          </Typography>
          <Box component="form" onSubmit={handleSubmit} autoComplete="off">
            <Stack spacing={2}>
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
              <Button variant="contained" size="large" type="submit" disabled={busy}>
                Criar administrador
              </Button>
            </Stack>
          </Box>
        </Paper>
      </Container>
    </>
  );
}
