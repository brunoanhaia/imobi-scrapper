import type { FormEvent } from 'react';
import { Box, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material';
import { AppButton as Button } from './AppButton';
import type { Callback } from '../callbacks';
import type { ListingDetail as ListingDetailData, MergeTarget } from '../types';

interface GroupCorrectionProps {
  listing: ListingDetailData;
  hasGroup: boolean;
  mergeSearch: string;
  mergeTargets: MergeTarget[];
  mergeInput: string;
  mergeTargetId: string;
  onMergeInput: Callback<[string]>;
  onSearch: Callback<[FormEvent]>;
  onMerge: Callback<[FormEvent]>;
  onSplit: () => void;
  onReset: () => void;
  onSelectTarget: Callback<[string]>;
}

export function GroupCorrection({
  listing,
  hasGroup,
  mergeSearch,
  mergeTargets,
  mergeInput,
  mergeTargetId,
  onMergeInput,
  onSearch,
  onMerge,
  onSplit,
  onReset,
  onSelectTarget,
}: Readonly<GroupCorrectionProps>) {
  return (
    <Paper component="section" variant="outlined" sx={{ p: 2, mb: 2 }}>
      <Typography variant="h6" component="h2">
        Corrigir agrupamento
      </Typography>
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', mb: 1 }}>
        {hasGroup && (
          <Button size="small" onClick={onSplit}>
            separar este anúncio
          </Button>
        )}
        {listing.group_key_override && (
          <Button size="small" onClick={onReset}>
            desfazer correção
          </Button>
        )}
      </Stack>
      <Box
        component="form"
        onSubmit={onSearch}
        sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}
      >
        <TextField
          name="mesclar_busca"
          label="Buscar anúncio para mesclar"
          placeholder="Título ou endereço"
          fullWidth
          value={mergeInput}
          required
          slotProps={{ htmlInput: { maxLength: 120 } }}
          onChange={(event) => {
            onMergeInput(event.target.value);
          }}
        />
        <Button variant="outlined" type="submit" sx={{ mt: 1 }}>
          Buscar
        </Button>
      </Box>
      {mergeTargets.length > 0 ? (
        <Box component="form" onSubmit={onMerge} sx={{ mt: 2 }}>
          <TextField
            select
            name="target_id"
            label="Anúncio para mesclar"
            fullWidth
            required
            value={mergeTargetId}
            onChange={(event) => {
              onSelectTarget(event.target.value);
            }}
          >
            <MenuItem value="">Selecione um anúncio</MenuItem>
            {mergeTargets.map((other) => (
              <MenuItem key={other.id} value={String(other.id)}>
                #{other.id} — {other.title} · {other.source_id}
              </MenuItem>
            ))}
          </TextField>
          <Button variant="outlined" type="submit" sx={{ mt: 1 }}>
            Mesclar
          </Button>
        </Box>
      ) : (
        mergeSearch && <Typography sx={{ mt: 1 }}>Nenhum outro anúncio encontrado.</Typography>
      )}
    </Paper>
  );
}
