export function Icon({ name, className }: Readonly<{ name: string; className?: string }>) {
  const classes = className ? `icon ${className}` : 'icon';
  return (
    <svg className={classes} aria-hidden="true" focusable="false">
      <use href={`/static/icons.svg#${name}`} />
    </svg>
  );
}
