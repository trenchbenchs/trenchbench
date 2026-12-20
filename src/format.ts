export const signed = (n: number, d = 2) => (n >= 0 ? '+' : '−') + Math.abs(n).toFixed(d)
export const money = (n: number) =>
  '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
export const mc = (n: number) =>
  '$' + (n >= 1000000 ? (n / 1e6).toFixed(2) + 'M' : (n / 1000).toFixed(1) + 'K')
export const clock = (time: number) => new Date(time).toISOString().slice(11, 19)
export const short = (ca: string) => (ca.length > 16 ? ca.slice(0, 6) + '…' + ca.slice(-5) : ca)
export const duration = (ms: number) => {
  const s = Math.floor(ms / 1000)
  return s >= 3600
    ? Math.floor(s / 3600) + 'h ' + Math.floor((s % 3600) / 60) + 'm'
    : Math.floor(s / 60) + 'm ' + String(s % 60).padStart(2, '0') + 's'
}
export const tone = (n: number) => (n >= 0 ? 'up' : 'down')
