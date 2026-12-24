import { useState, type FormEvent } from 'react';
import { Alert, Box, Stack, TextField } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import { Navigate } from 'react-router-dom';
import { api, ApiError } from '../api';
import { AuthLayout } from '../components/AuthLayout';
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
    <AuthLayout
      city={session?.city}
      title="Configuração inicial"
      subtitle="Crie a conta de administrador. Este formulário fica disponível apenas até a primeira conta ser criada."
    >
      <Box component="form" onSubmit={handleSubmit} autoComplete="off">
        <Stack spacing={2}>
          <TextField
            name="username"
            label="Usuário"
            required
            value={username}
            slotProps={{ htmlInput: { minLength: 3, maxLength: 64, pattern: String.raw`[A-Za-z0-9_.\-]+` } }}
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
    </AuthLayout>
  );
}
