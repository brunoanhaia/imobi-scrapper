import { Accordion, AccordionDetails, AccordionSummary, Stack, Typography } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import type { BulkPreview } from '../types';
import type { Callback } from '../callbacks';

interface BulkPanelProps {
  onPreview: Callback<[BulkPreview['decision']]>;
}

export function BulkPanel({ onPreview }: Readonly<BulkPanelProps>) {
  return (
    <Accordion variant="outlined" disableGutters>
      <AccordionSummary expandIcon={<ExpandMoreRoundedIcon />}>
        <Typography>Ações em lote</Typography>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="body2" sx={{ mb: 1 }}>
          Aplica aos imóveis não vistos com os filtros atuais. Você confirma a quantidade na próxima
          tela.
        </Typography>
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('yes');
            }}
          >
            Aprovar todos
          </Button>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('no');
            }}
          >
            Remover todos
          </Button>
          <Button
            variant="outlined"
            size="small"
            onClick={() => {
              onPreview('maybe');
            }}
          >
            Marcar todos como talvez
          </Button>
        </Stack>
      </AccordionDetails>
    </Accordion>
  );
}
