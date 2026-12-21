import { Paper, Stack, Typography } from '@mui/material';
import { brl, formatDate } from '../format';
import type { PricePoint } from '../types';

export function HistorySection({ history, tz }: Readonly<{ history: PricePoint[]; tz: string }>) {
  if (history.length <= 1) return null;
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2">
        Histórico de preço
      </Typography>
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
        {history.map((point) => (
          <Stack
            component="li"
            key={`${point.seen_at ?? 'sem-data'}-${point.price ?? 'sem-preco'}`}
            direction="row"
            spacing={1}
            sx={{ alignItems: 'center', justifyContent: 'space-between' }}
          >
            <Typography variant="body2">{formatDate(point.seen_at, tz)}</Typography>
            <Typography variant="body2" component="b">
              R$ {brl(point.price)}
            </Typography>
          </Stack>
        ))}
      </Stack>
    </Paper>
  );
}
