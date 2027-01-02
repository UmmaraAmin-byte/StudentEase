import { useEffect } from 'react'
import { useLocation } from 'react-router'

const KEY = 'examready-place'
const START = import.meta.env.BASE_URL
// Streamlit shows the website in a frame, so a reload would always open its first page.
const inFrame = window.parent !== window

/** Opens the page that this tab showed before the reload. Call it before the router starts. */
export function returnToPlace() {
  if (!inFrame || window.location.pathname !== START) return
  try {
    const place = window.sessionStorage.getItem(KEY)
    if (place?.startsWith(START)) window.history.replaceState(null, '', place)
  } catch {
    // Without storage, the website opens at the start.
  }
}

/** Remembers the open page for as long as the tab is open. */
export function KeepPlace() {
  const { pathname, search } = useLocation()
  useEffect(() => {
    if (!inFrame) return
    try {
      window.sessionStorage.setItem(KEY, START + (pathname + search).slice(1))
    } catch {
      // See above.
    }
  }, [pathname, search])
  return null
}
