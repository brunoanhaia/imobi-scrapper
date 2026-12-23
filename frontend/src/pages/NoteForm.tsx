import { Paper, TextField } from '@mui/material';
import { AppButton as Button } from '../components/AppButton';
import type { useDetailData, useNoteForm } from './detailHooks';

export function NoteForm({
  detail,
  noteForm,
}: Readonly<{
  detail: ReturnType<typeof useDetailData>;
  noteForm: ReturnType<typeof useNoteForm>;
}>) {
  return (
    <Paper
      component="form"
      variant="outlined"
      onSubmit={(event) => {
        event.preventDefault();
        void noteForm.saveNotes();
      }}
      sx={{ p: 2, mb: 2 }}
    >
      <TextField
        id="notes"
        name="notes"
        label="Nota"
        fullWidth
        multiline
        minRows={3}
        maxRows={8}
        placeholder="Ex.: pedir desconto, condomínio alto, ligar amanhã…"
        value={detail.notes}
        slotProps={{ htmlInput: { maxLength: 2000 } }}
        onChange={(event) => {
          detail.setNotes(event.target.value);
        }}
      />
      <Button
        variant="outlined"
        type="submit"
        disabled={noteForm.savingNotes}
        sx={{ mt: 1 }}
      >
        Salvar nota
      </Button>
    </Paper>
  );
}
