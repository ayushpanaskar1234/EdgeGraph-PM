// Small outline drawings for the five documented machines. They are visual
// identifiers only; the graph API remains the source of topology and state.
const paths: Record<string, string> = {
  M01: '<rect x="10" y="15" width="25" height="18" rx="3"/><path d="M35 21h6v6h-6M14 33v4m17-4v4M16 20v8m5-8v8m5-8v8"/>',
  M02: '<circle cx="23" cy="24" r="11"/><path d="M23 18c5 0 8 3 8 6s-3 6-8 6c-4 0-6-2-6-5s2-4 5-4M23 13V8h12v6M12 24H6v9h9"/>',
  M03: '<circle cx="24" cy="24" r="3"/><circle cx="24" cy="24" r="17"/><path d="M25 20c1-7 7-10 11-7 1 4-2 8-9 9M27 25c7 1 10 7 7 11-4 1-8-2-9-9M22 27c-1 7-7 10-11 7-1-4 2-8 9-9M21 22c-7-1-10-7-7-11 4-1 8 2 9 9"/>',
  M04: '<rect x="7" y="18" width="34" height="13" rx="6"/><circle cx="14" cy="36" r="3"/><circle cx="34" cy="36" r="3"/><path d="M13 18v13m22-13v13M10 13h28"/>',
  M05: '<path d="M8 39V19l10 6v-6l10 6V11h9v28zM28 11V7h9M13 32h4m6 0h4m6 0h4"/>',
}

export function machineIconDataUri(machineId: string) {
  const drawing = paths[machineId] ?? paths.M05
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" stroke="#b7f3fa" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">${drawing}</svg>`
  return `data:image/svg+xml,${encodeURIComponent(svg)}`
}
