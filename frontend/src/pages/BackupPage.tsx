import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import {

  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  CircularProgress,
  Divider,
  Link as MuiLink,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import { api, ApiError, downloadFile } from '../api';
import { formatBytes, formatDateTime } from '../format';
import { useSession } from '../state';
import type { BackupInfo, SafetyDump } from '../types';
import type { Callback } from '../callbacks';

function SafetyItem({
  item,
  tz,
  onRestored,
}: Readonly<{
  item: SafetyDump;
  tz: string;
  onRestored: () => Promise<void>;
}>) {
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const restore = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/api/backup/safety/${encodeURIComponent(item.name)}/restore`, {
        method: 'POST',
        json: { password, confirmation },
      });
      setPassword('');
      setConfirmation('');
      await onRestored();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível restaurar.');
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void restore();
  };

  return (
    <Paper component="li" variant="outlined" sx={{ p: 2, listStyle: 'none' }}>
      <MuiLink href={`/api/backup/safety/${encodeURIComponent(item.name)}`}>{item.name}</MuiLink>
      <Typography variant="body2">
        {formatDateTime(item.when, tz)} — {formatBytes(item.size)}
      </Typography>
      <Accordion variant="outlined" disableGutters sx={{ mt: 1 }}>
        <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
          <Typography variant="body2">Restaurar este dump</Typography>
        </AccordionSummary>
        <AccordionDetails>
          <Box component="form" onSubmit={handleSubmit}>
            <Stack spacing={1.5}>
              <TextField
                label="Senha do admin"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value);
                }}
              />
              <TextField
                label="Digite RESTAURAR"
                autoComplete="off"
                required
                value={confirmation}
                onChange={(event) => {
                  setConfirmation(event.target.value);
                }}
              />
              {error && <Alert severity="warning">{error}</Alert>}
              <Button variant="outlined" color="error" type="submit" disabled={busy}>
                {busy ? 'Processando…' : 'Restaurar safety dump'}
              </Button>
            </Stack>
          </Box>
        </AccordionDetails>
      </Accordion>
    </Paper>
  );
}

function useBackupInfo() {
  const [info, setInfo] = useState<BackupInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const response = await api<BackupInfo>('/api/backup');
    setInfo(response);
  }, []);

  useEffect(() => {
    let cancelled = false;
    api<BackupInfo>('/api/backup')
      .then((response) => {
        if (!cancelled) setInfo(response);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Backup indisponível.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { info, loading, error, setError, load };
}

function BackupRestoreForm({
  maxMb,
  busy,
  onRestore,
}: Readonly<{
  maxMb: number;
  busy: boolean;
  onRestore: Callback<[File, string, string], Promise<boolean>>;
}>) {
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const fileRef = useRef<HTMLInputElement | null>(null);

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!file) {
      setFileError('Escolha um arquivo .dump antes de restaurar.');
      fileRef.current?.focus();
      return;
    }
    setFileError(null);
    void onRestore(file, password, confirmation).then((ok) => {
      if (!ok) return;
      setPassword('');
      setConfirmation('');
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
    });
  };

  return (
    <Box component="form" onSubmit={handleSubmit}>
      <Stack spacing={1.5}>
        <Box>
          <Button
            variant="outlined"
            component="label"
            sx={{
              position: 'relative',
              '&:focus-within': {
                outline: '2px solid',
                outlineColor: 'primary.main',
                outlineOffset: 2,
              },
            }}
          >
            Escolher arquivo .dump (máx. {maxMb} MB)
            <Box
              component="input"
              ref={fileRef}
              type="file"
              accept=".dump,application/octet-stream"
              aria-label="Arquivo .dump"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setFileError(null);
              }}
              sx={{
                position: 'absolute',
                width: 1,
                height: 1,
                p: 0,
                m: -1,
                overflow: 'hidden',
                clip: 'rect(0 0 0 0)',
                whiteSpace: 'nowrap',
                border: 0,
              }}
            />
          </Button>
          <Typography variant="body2" sx={{ mt: 1 }}>
            {file ? file.name : 'Nenhum arquivo escolhido'}
          </Typography>
          {fileError && (
            <Alert severity="warning" sx={{ mt: 1 }}>
              {fileError}
            </Alert>
          )}
        </Box>
        <TextField
          label="Senha do admin"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
          }}
        />
        <TextField
          label="Digite RESTAURAR para confirmar"
          autoComplete="off"
          required
          value={confirmation}
          onChange={(event) => {
            setConfirmation(event.target.value);
          }}
        />
        <Box>
          <Button variant="outlined" color="error" type="submit" disabled={busy}>
            {busy ? 'Processando…' : 'Restaurar'}
          </Button>
        </Box>
      </Stack>
    </Box>
  );
}

export function BackupPage() {
  const { session, refresh } = useSession();
  const tz = session?.tz ?? 'America/Sao_Paulo';
  const backup = useBackupInfo();
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState<string | null>(null);

  const download = async () => {
    setBusy(true);
    backup.setError(null);
    try {
      await downloadFile('/api/backup/download', 'imovel.dump');
    } catch (err) {
      backup.setError(err instanceof ApiError ? err.message : 'Não foi possível baixar o backup.');
    } finally {
      setBusy(false);
    }
  };

  const restore = async (
    file: File,
    password: string,
    confirmation: string,
  ): Promise<boolean> => {
    setBusy(true);
    backup.setError(null);
    setOk(null);
    const form = new FormData();
    form.append('file', file);
    form.append('password', password);
    form.append('confirmation', confirmation);
    try {
      const response = await api<{ message: string }>('/api/backup/restore', {
        method: 'POST',
        form,
      });
      setOk(response.message);
      await refresh().catch(() => undefined);
      await backup.load().catch(() => undefined);
      return true;
    } catch (err) {
      backup.setError(err instanceof ApiError ? err.message : 'Não foi possível restaurar.');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const handleRestored = async () => {
    setOk('Backup restaurado com sucesso.');
    backup.setError(null);
    await refresh().catch(() => undefined);
    await backup.load().catch(() => undefined);
  };

  const info = backup.info;

  return (
    <Box sx={{ maxWidth: 680, mx: 'auto', py: 2 }}>
      <Typography variant="h4" component="h1" sx={{ mb: 2 }}>
        Backup
      </Typography>
      {backup.error && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {backup.error}
        </Alert>
      )}
      {ok && (
        <Alert severity="success" sx={{ mb: 2 }}>
          {ok}
        </Alert>
      )}
      <Stack spacing={2}>
        <Paper component="section" variant="outlined" sx={{ p: 2 }}>
          <Typography variant="h6" component="h2">
            Baixar backup
          </Typography>
          <Divider sx={{ my: 1 }} />
          <Typography variant="body2" sx={{ mb: 1.5 }}>
            O backup baixa um arquivo <code>.dump</code> para o seu computador. Guarde-o em um lugar
            seguro: ele contém todos os anúncios e a sua triagem.
          </Typography>
          <Button
            variant="contained"
            disabled={busy}
            onClick={() => {
              void download();
            }}
          >
            Baixar backup agora
          </Button>
        </Paper>

        <Accordion variant="outlined" disableGutters>
          <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
            <Typography variant="h6" component="h2">
              Restaurar backup
            </Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Alert severity="warning" sx={{ mb: 2 }}>
              A restauração substitui todos os dados atuais pelos dados do arquivo enviado. Um safety
              dump do estado atual é criado automaticamente antes da restauração.
            </Alert>
            <BackupRestoreForm maxMb={info?.max_mb ?? 512} busy={busy} onRestore={restore} />
          </AccordionDetails>
        </Accordion>

        {backup.loading && !info && (
          <Stack sx={{ alignItems: 'center', py: 3 }}>
            <CircularProgress aria-label="Carregando…" />
          </Stack>
        )}

        {info && info.safety.length > 0 && (
          <Paper component="section" variant="outlined" sx={{ p: 2 }}>
            <Typography variant="h6" component="h2">
              Safety dumps
            </Typography>
            <Divider sx={{ my: 1 }} />
            <Typography variant="body2" sx={{ mb: 1.5 }}>
              {info.safety.length === 1
                ? '1 estado anterior à última restauração, disponível para download.'
                : `Os ${info.safety.length} estados anteriores à última restauração, disponíveis para download.`}
            </Typography>
            <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
              {info.safety.map((item) => (
                <SafetyItem key={item.name} item={item} tz={tz} onRestored={handleRestored} />
              ))}
            </Stack>
          </Paper>
        )}
      </Stack>
    </Box>
  );
}
