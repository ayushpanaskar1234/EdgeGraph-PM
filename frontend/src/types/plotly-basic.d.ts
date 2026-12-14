declare module 'plotly.js-basic-dist-min' {
  const Plotly: {
    react: (element: HTMLElement, data: object[], layout: Record<string, unknown>, config: Record<string, unknown>) => Promise<unknown>
    purge: (element: HTMLElement) => void
    Plots: { resize: (element: HTMLElement) => Promise<unknown> }
  }
  export default Plotly
}
