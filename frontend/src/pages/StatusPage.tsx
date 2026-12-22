import { useState, useCallback, useEffect, useRef } from 'react';
import {

  Alert,
  Box,
  Chip,
  CircularProgress,
  Link as MuiLink,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import { Link as RouterLink } from 'react-router-dom';
import { api, ApiError } from '../api';
import { formatDateTime } from '../format';
import { useSession, useToast } from '../state';
import type { DigestInfo, ImageStats, SourceHealth, StatusResponse } from '../types';

function SourceChip({ row }: Readonly<{ row: SourceHealth }>) {
  if (!row.enabled) return <Chip size="small" label="desligada" />;
  if (row.verdict === 'ok') return <Chip size="small" label="ok" />;
  if (row.verdict === 'missing') return <Chip size="small" label="sem run" />;
  return <Chip size="small" label={row.verdict} />;
}

function SourcesSection({ sources, tz }: Readonly<{ sources: SourceHealth[]; tz: string }>) {
  const withErrors = sources.filter((row) => row.error);
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2" sx={{ mb: 1 }}>
        Fontes
      </Typography>
      <Stack spacing={1} sx={{ display: { xs: 'flex', sm: 'none' } }}>
        {sources.map((row) => (
          <Paper key={row.id} variant="outlined" sx={{ p: 2 }}>
            <Stack direction="row" spacing={1} sx={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <Box sx={{ minWidth: 0 }}>
                <Typography variant="body2">{row.name}</Typography>
                <Typography variant="caption">{row.id}</Typography>
              </Box>
              <SourceChip row={row} />
            </Stack>
            <Typography variant="body2" sx={{ mt: 1 }}>
              Última coleta: {formatDateTime(row.last_run_at, tz)}
              {row.age_hours !== null && ` (${row.age_hours} h)`}
            </Typography>
            <Typography variant="body2">
              Kept: {row.kept} · Falhas: {row.failed_requests}
            </Typography>
          </Paper>
        ))}
      </Stack>
      <TableContainer sx={{ display: { xs: 'none', sm: 'block' } }}>
        <Table size="small" sx={{ minWidth: 520 }}>
          <TableHead>
            <TableRow>
              <TableCell>Fonte</TableCell>
              <TableCell>Status</TableCell>
              <TableCell>Última coleta</TableCell>
              <TableCell>Kept</TableCell>
              <TableCell>Falhas</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {sources.map((row) => (
              <TableRow key={row.id}>
                <TableCell>
                  <Typography variant="body2">{row.name}</Typography>
                  <Typography variant="caption" sx={{ display: 'block' }}>
                    {row.id}
                  </Typography>
                </TableCell>
                <TableCell>
                  <SourceChip row={row} />
                </TableCell>
                <TableCell>
                  {formatDateTime(row.last_run_at, tz)}
                  {row.age_hours !== null && ` (${row.age_hours} h)`}
                </TableCell>
                <TableCell>{row.kept}</TableCell>
                <TableCell>{row.failed_requests}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {withErrors.map((row) => (
        <Alert severity="warning" key={`${row.id}-error`} sx={{ mt: 1 }}>
          {row.id}: {row.error}
        </Alert>
      ))}
    </Paper>
  );
}

interface ImagesSectionProps {
  stats: ImageStats;
  clearing: boolean;
  onClear: () => void;
}

function ImagesSection({ stats, clearing, onClear }: Readonly<ImagesSectionProps>) {
  const hasStats = Object.keys(stats).length > 0;
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2" sx={{ mb: 1 }}>
        Imagens
      </Typography>
      {hasStats ? (
        <>
          <Typography variant="body2" sx={{ mb: 1 }}>
            cache {String(stats.cache_mb ?? 0)} MB · {String(stats.misses ?? 0)} falhas em cache ·
            sucessos {String(stats.success ?? 0)} · falhas {String(stats.failure ?? 0)} · rejeitadas{' '}
            {String(stats.rejected ?? 0)}
          </Typography>
          {stats.last_error && (
            <Typography variant="body2" sx={{ mb: 1 }}>
              Último erro: {stats.last_error}
            </Typography>
          )}
          <Button variant="outlined" disabled={clearing} onClick={onClear}>
            Limpar falhas de imagem
          </Button>
        </>
      ) : (
        <Typography variant="body2">Proxy de imagens indisponível.</Typography>
      )}
    </Paper>
  );
}

function DigestSection({ digest, tz }: Readonly<{ digest: DigestInfo | null; tz: string }>) {
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2" sx={{ mb: 1 }}>
        Digest
      </Typography>
      {digest ? (
        <Typography variant="body2" sx={{ mb: 1 }}>
          Último: {formatDateTime(digest.created_at, tz)} · {digest.channel} · {digest.status}
          {digest.error && (
            <>
              <br />
              <Typography component="span" variant="caption">
                {digest.error}
              </Typography>
            </>
          )}
        </Typography>
      ) : (
        <Typography variant="body2" sx={{ mb: 1 }}>
          Nenhum digest executado ainda.
        </Typography>
      )}
      <Button component={RouterLink} to="/configuracoes/telegram" variant="outlined">
        Configurar Telegram
      </Button>
    </Paper>
  );
}

function SourcesSummaryChips({ sources }: Readonly<{ sources: SourceHealth[] }>) {
  const enabled = sources.filter((row) => row.enabled);
  const ok = enabled.filter((row) => row.verdict === 'ok').length;
  const attention = enabled.length - ok;
  const off = sources.length - enabled.length;
  return (
    <>
      <Chip
        size="small"
        color={attention === 0 ? 'success' : 'warning'}
        label={`Fontes ok: ${ok}`}
      />
      {attention > 0 && (
        <Chip size="small" color="warning" label={`Fontes com atenção: ${attention}`} />
      )}
      {off > 0 && <Chip size="small" label={`Fontes desligadas: ${off}`} />}
    </>
  );
}

function ImagesSummaryChips({ stats }: Readonly<{ stats: ImageStats }>) {
  if (Object.keys(stats).length === 0) {
    return <Chip size="small" label="Imagens: indisponível" />;
  }
  const misses = Number(stats.misses ?? 0);
  return (
    <>
      <Chip size="small" label={`Imagens: ${String(stats.cache_mb ?? 0)} MB`} />
      {misses > 0 && <Chip size="small" color="warning" label={`Falhas em cache: ${misses}`} />}
    </>
  );
}

function DigestSummaryChip({ digest }: Readonly<{ digest: DigestInfo | null }>) {
  if (!digest) {
    return <Chip size="small" label="Digest: não executado" />;
  }
  const isSuccess = digest.status === 'ok' || digest.status === 'sent';
  const color = isSuccess ? 'success' : 'warning';
  return <Chip size="small" color={color} label={`Digest: ${digest.status ?? 'sem status'}`} />;
}

function StatusSummary({ data }: Readonly<{ data: StatusResponse }>) {
  return (
    <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 2 }}>
      <SourcesSummaryChips sources={data.sources} />
      <ImagesSummaryChips stats={data.image_stats} />
      <DigestSummaryChip digest={data.digest} />
    </Stack>
  );
}

export function StatusPage() {
  const { session } = useSession();
  const { showToast } = useToast();
  const [data, setData] = useState<StatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);
  const tz = session?.tz ?? 'America/Sao_Paulo';

  const loadWithCounter = useCallback(async () => {
    const requestId = ++loadCounter.current;
    try {
      const response = await api<StatusResponse>('/api/status');
      if (requestId === loadCounter.current) {
        setData(response);
      }
    } catch (err) {
      if (requestId === loadCounter.current) {
        throw err;
      }
    }
  }, []);

  const loadCounter = useRef(0);

  useEffect(() => {
    let cancelled = false;
    api<StatusResponse>('/api/status')
      .then((response) => {
        if (!cancelled) setData(response);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        showToast(err instanceof ApiError ? err.message : 'Não foi possível carregar o status.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [showToast]);

  const refresh = async () => {
    setLoading(true);
    try {
      await loadWithCounter();
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível carregar o status.');
    } finally {
      setLoading(false);
    }
  };

  const clearMisses = async () => {
    setClearing(true);
    try {
      const { ok } = await api<{ ok: boolean }>('/api/images/clear-misses', {
        method: 'POST',
        json: {},
      });
      showToast(
        ok ? 'Falhas de imagem limpas' : 'Não foi possível limpar todas as falhas de imagem.',
      );
      await loadWithCounter().catch(() => undefined);
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : 'Não foi possível limpar.');
    } finally {
      setClearing(false);
    }
  };

  return (
    <Box>
      <Stack
        direction="row"
        spacing={1}
        sx={{ alignItems: 'center', justifyContent: 'space-between', mb: 2 }}
      >
        <Typography variant="h4" component="h1">
          Status
        </Typography>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Button
            variant="outlined"
            size="small"
            startIcon={<RefreshRoundedIcon />}
            disabled={loading}
            onClick={() => {
              void refresh();
            }}
          >
            Atualizar
          </Button>
          <MuiLink component={RouterLink} to="/configuracoes/telegram">
            Telegram
          </MuiLink>
        </Stack>
      </Stack>
      {data?.banner && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {data.banner}
        </Alert>
      )}
      {data && <StatusSummary data={data} />}
      <SourcesSection sources={data?.sources ?? []} tz={tz} />
      {loading && !data && (
        <Stack sx={{ alignItems: 'center', py: 3 }}>
          <CircularProgress aria-label="Carregando…" />
        </Stack>
      )}
      <ImagesSection
        stats={data?.image_stats ?? {}}
        clearing={clearing}
        onClear={() => {
          void clearMisses();
        }}
      />
      <DigestSection digest={data?.digest ?? null} tz={tz} />
    </Box>
  );
}
