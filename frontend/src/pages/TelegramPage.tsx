import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  FormControlLabel,
  Link as MuiLink,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import { api, ApiError } from '../api';
import { formatDateTime } from '../format';
import { useSession } from '../state';
import type { TelegramSettings } from '../types';
import { sectionPaperSx } from '../ui';

function TelegramBadge({ data }: Readonly<{ data: TelegramSettings }>) {
  if (data.ready) return <Chip size="small" label="ativo" color="success" />;
  if (data.enabled) return <Chip size="small" label="incompleto" color="error" />;
  return <Chip size="small" label="inativo" />;
}

function TelegramStatus({ data, tz }: Readonly<{ data: TelegramSettings; tz: string }>) {
  return (
    <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
      <Stack direction="row" sx={{ flexWrap: 'wrap', alignItems: 'center', gap: 0.75 }}>
        <TelegramBadge data={data} />
        <Typography variant="body2">
          · Token: {data.token_source}
          {data.hint ? ` (${data.hint})` : ''} · Último teste: {data.last_test}
        </Typography>
      </Stack>
      {data.digest && (
        <Typography variant="body2" sx={{ mt: 1 }}>
          Último digest: {formatDateTime(data.digest.created_at, tz)} · {data.digest.status}
          {data.digest.error && (
            <>
              <br />
              <Typography component="span" variant="caption" color="text.secondary">
                {data.digest.error}
              </Typography>
            </>
          )}
        </Typography>
      )}
    </Paper>
  );
}

function useTelegramSettings() {
  const [data, setData] = useState<TelegramSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [enabled, setEnabled] = useState(false);
  const [chatId, setChatId] = useState('');
  const [token, setToken] = useState('');
  const [hour, setHour] = useState('8');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const apply = useCallback((response: TelegramSettings) => {
    setData(response);
    setEnabled(response.enabled);
    setChatId(response.chat_id);
    setHour(String(response.hour));
    if (response.message) setMessage(response.message);
  }, []);

  const load = useCallback(async () => {
    const response = await api<TelegramSettings>('/api/settings/telegram');
    apply(response);
  }, [apply]);

  useEffect(() => {
    let cancelled = false;
    api<TelegramSettings>('/api/settings/telegram')
      .then((response) => {
        if (!cancelled) apply(response);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : 'Erro ao carregar.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [apply]);

  const run = async (action: () => Promise<TelegramSettings>, fallbackError: string) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const response = await action();
      apply(response);
      if (response.message) setMessage(response.message);
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : fallbackError);
      await load().catch(() => undefined);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    void run(
      () =>
        api<TelegramSettings>('/api/settings/telegram', {
          method: 'PUT',
          json: { enabled, chat_id: chatId, token, hour: Number(hour) },
        }),
      'Não foi possível salvar a configuração.',
    ).then((ok) => {
      if (ok) setToken('');
    });
  };

  const runSimple = (action: () => Promise<TelegramSettings>, fallbackError: string) => {
    void run(action, fallbackError);
  };

  return {
    data,
    loading,
    enabled,
    setEnabled,
    chatId,
    setChatId,
    token,
    setToken,
    hour,
    setHour,
    busy,
    error,
    message,
    save,
    test: () => {
      runSimple(
        () => api<TelegramSettings>('/api/settings/telegram/test', { method: 'POST', json: {} }),
        'Não foi possível enviar o teste.',
      );
    },
    disable: () => {
      runSimple(
        () =>
          api<TelegramSettings>('/api/settings/telegram/disable', {
            method: 'POST',
            json: {},
          }),
        'Não foi possível desativar.',
      );
    },
    removeToken: () => {
      runSimple(
        () =>
          api<TelegramSettings>('/api/settings/telegram/token', {
            method: 'DELETE',
          }),
        'Não foi possível remover o token.',
      );
    },
  };
}

export function TelegramPage() {
  const { session } = useSession();
  const tz = session?.tz ?? 'America/Sao_Paulo';
  const settings = useTelegramSettings();
  const { data } = settings;

  if (settings.loading && !data) {
    return (
      <Stack sx={{ alignItems: 'center', py: 4 }}>
        <CircularProgress />
      </Stack>
    );
  }

  return (
    <Box>
      <Stack
        direction="row"
        spacing={1}
        sx={{ alignItems: 'center', justifyContent: 'space-between', mb: 1 }}
      >
        <Typography variant="h1" component="h1">
          Bot do Telegram
        </Typography>
        <MuiLink component={RouterLink} to="/status">
          status
        </MuiLink>
      </Stack>
      {settings.message && (
        <Alert severity="success" sx={{ mb: 1.5 }}>
          {settings.message}
        </Alert>
      )}
      {settings.error && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          {settings.error}
        </Alert>
      )}
      {data?.env_disabled && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          Envio desabilitado pelo ambiente (<code>DIGEST_ENABLED=false</code>).
        </Alert>
      )}
      {data && <TelegramStatus data={data} tz={tz} />}

      <Paper
        component="form"
        variant="outlined"
        onSubmit={settings.save}
        sx={{ ...sectionPaperSx, mb: 1.5 }}
      >
        <Stack spacing={1.5}>
          <FormControlLabel
            control={
              <Checkbox
                disabled={settings.busy}
                checked={settings.enabled}
                onChange={(event) => {
                  settings.setEnabled(event.target.checked);
                }}
              />
            }
            label="Ativar envio pelo Telegram"
          />
          <TextField
            label="Token do bot"
            disabled={settings.busy}
            type="password"
            autoComplete="off"
            value={settings.token}
            onChange={(event) => {
              settings.setToken(event.target.value);
            }}
            placeholder={data?.hint ? `•••••••• ${data.hint}` : '123456789:AA...'}
            helperText="Crie um bot com @BotFather. O token é cifrado no banco e nunca é exibido."
            slotProps={{ htmlInput: { spellCheck: false } }}
          />
          <TextField
            label="Chat ID"
            disabled={settings.busy}
            value={settings.chatId}
            onChange={(event) => {
              settings.setChatId(event.target.value);
            }}
            placeholder="-1001234567890"
            helperText="Envie /start para o bot e informe o chat id numérico ou @canal."
          />
          <TextField
            select
            label="Horário do digest"
            disabled={settings.busy}
            value={settings.hour}
            onChange={(event) => {
              settings.setHour(event.target.value);
            }}
            sx={{ maxWidth: { sm: 220 } }}
          >
            {Array.from({ length: 24 }, (_, index) => index).map((value) => (
              <MenuItem key={value} value={String(value)}>
                {String(value).padStart(2, '0')}:00
              </MenuItem>
            ))}
          </TextField>
          <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
            <Button variant="contained" type="submit" disabled={settings.busy} sx={{ bgcolor: 'success.light', color: 'success.dark' }}>
              Salvar
            </Button>
            <Button variant="outlined" color="inherit" type="button" disabled={settings.busy} onClick={settings.test}>
              Enviar teste
            </Button>
          </Stack>
        </Stack>
      </Paper>

      <Paper component="section" variant="outlined" sx={{ ...sectionPaperSx, mb: 1.5 }}>
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', mb: 1 }}>
          <Button
            variant="outlined"
            disabled={settings.busy}
            onClick={settings.disable}
            sx={{ bgcolor: 'grey.200', color: 'grey.700', borderColor: 'grey.300' }}
          >
            Desativar envio
          </Button>
          <Button variant="outlined" color="inherit" disabled={settings.busy} onClick={settings.removeToken}>
            Remover token
          </Button>
        </Stack>
        <Typography variant="body2" color="text.secondary">
          Desativar mantém o token salvo; remover token apaga o segredo do banco.
        </Typography>
      </Paper>
    </Box>
  );
}
