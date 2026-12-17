import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'

const focusable = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

/** Focus handling for the custom overlay dialogs used by the dashboard. */
export function useModalFocus(open: boolean, dialog: RefObject<HTMLElement | null>, onDismiss: () => void, restoreFocus?: RefObject<HTMLElement | null>) {
  const dismissRef = useRef(onDismiss)
  dismissRef.current = onDismiss
  useEffect(() => {
    if (!open || !dialog.current) return
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const root = dialog.current
    const controls = () => [...root.querySelectorAll<HTMLElement>(focusable)].filter(item => !item.closest('[hidden]'))
    ;(controls()[0] ?? root).focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); dismissRef.current(); return }
      if (event.key !== 'Tab') return
      const items = controls()
      if (!items.length) { event.preventDefault(); root.focus(); return }
      const first = items[0], last = items[items.length - 1]
      if (event.shiftKey && (document.activeElement === first || !root.contains(document.activeElement))) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && (document.activeElement === last || !root.contains(document.activeElement))) { event.preventDefault(); first.focus() }
    }
    const onFocus = (event: FocusEvent) => { if (!root.contains(event.target as Node)) (controls()[0] ?? root).focus() }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('focusin', onFocus)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('focusin', onFocus)
      ;(restoreFocus?.current ?? previous)?.focus()
    }
  }, [open, dialog, restoreFocus])
}
