import { useLayoutEffect, useRef, type ReactNode } from 'react'
export function Flash({ value, children }: { value: number; children: ReactNode }) {
  const node = useRef<HTMLElement>(null)
  const last = useRef(value)
  useLayoutEffect(() => {
    const previous = last.current
    last.current = value
    if (previous === value || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const color = value > previous ? '#00e58f' : '#ff536e'
    const animation = node.current?.animate([{ color, backgroundColor: color + '26' }, {}], {
      duration: 520,
      easing: 'ease-out',
    })
    return () => animation?.cancel()
  }, [value])
  return (
    <em ref={node} style={{ fontStyle: 'normal' }}>
      {children}
    </em>
  )
}
