document.querySelectorAll('.backup form[action$="/restore"]').forEach((form) => {
  form.addEventListener('submit', () => {
    form.querySelectorAll('button[type="submit"]').forEach((button) => {
      button.disabled = true;
      button.textContent = 'Processando…';
    });
  });
});
