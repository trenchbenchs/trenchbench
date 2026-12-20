import type { CSSProperties } from 'react'
import { agents } from './agents.ts'
import type { Id } from './types.ts'
export const accent = (id: Id) => ({ '--accent': agents[id].color }) as CSSProperties
export function Mark() {
  return (
    <svg width="35" height="28" viewBox="0 0 38 30" fill="currentColor" aria-hidden="true">
      <path d="M5 2H38L34 9H1ZM9 12H17L8 28H0ZM21 12H33L29 19H25L20 28H12Z" />
    </svg>
  )
}
const ink = '#090b0f'
const portraits = {
  APE: (
    <>
      <path d="M10 19V12H15V8H20V5H31L29 8H35V12H39V19H44V29H40V33H36V38H32V42H16V38H12V33H8V29H4V19Z" />
      <path
        fill={ink}
        d="M7 22H10V27H7ZM38 22H41V27H38ZM12 17L22 19H26L36 17V24L32 27L36 31V36H32V39H16V36H12V31L16 27L12 24Z"
      />
      <path d="M15 20L22 22V24H17ZM33 20L26 22V24H31ZM19 26H29L33 31V35H30V37H18V35H15V31Z" />
      <path fill={ink} d="M20 28H23V30H20ZM25 28H28V30H25ZM17 32H31V34H17Z" />
      <path fill="#fff" opacity=".52" d="M15 12H23L19 15H15ZM17 32H19V35H17ZM29 32H31V35H29Z" />
    </>
  ),
  META: (
    <>
      <path d="M5 7L12 14L18 8H30L36 14L43 7V22L39 26V33L28 42H20L9 33V26L5 22Z" />
      <path
        d="M9 15L14 19H34L39 15L36 27L29 31H19L12 27ZM15 32L21 34H27L33 32L27 39H21Z"
        fill={ink}
      />
      <path fill="#dcf7ff" d="M13 21L22 23V26H17ZM35 21L26 23V26H31ZM18 10H29L25 13H18Z" />
      <path
        opacity=".36"
        fill={ink}
        d="M24 18L32 11L35 15L32 18ZM9 29L15 31L20 41L9 33ZM39 29L33 31L28 41L39 33Z"
      />
      <path d="M21 34H27V36H21Z" />
    </>
  ),
  BOOMER: (
    <>
      <path d="M7 22V15H11V10H16V7H32V10H37V15H41V22H44V29H39V34H35V38H30V42H18V38H13V34H9V29H4V22Z" />
      <path
        fill={ink}
        d="M10 19V15H16V12H32V15H38V19H33V16H15V19ZM8 20H40V23H38V28H27V25H25V23H23V25H21V28H10V23H8ZM13 31L19 28H29L35 31V37H29V40H19V37H13Z"
      />
      <path
        fill="#f3ffdc"
        d="M12 22H18L14 26H12ZM28 22H34L30 26H28ZM21 29H27L33 33V35H27L24 33L21 35H15V33Z"
      />
      <path d="M21 37H27V39H21Z" />
    </>
  ),
  FADE: (
    <>
      <path d="M5 37L9 19L16 9L24 5L32 9L39 19L43 37L35 35L29 42H19L13 35Z" />
      <path fill={ink} d="M9 33L14 20L24 13L34 20L39 33L32 31L28 39H20L16 31Z" />
      <path d="M14 23L22 26V29H18ZM34 23L26 26V29H30Z" />
      <path fill="#ffe1e6" d="M17 25L21 27L19 28ZM31 25L27 27L29 28ZM14 17L18 10L24 7Z" />
      <path fill={ink} opacity=".42" d="M24 5L32 9L39 19L43 37L38 32L33 17Z" />
    </>
  ),
}
export function Avatar({ id, size = 42 }: { id: Id; size?: number }) {
  return (
    <svg
      className="avatar"
      width={size}
      height={size}
      viewBox="0 0 48 48"
      style={accent(id)}
      fill="currentColor"
      aria-hidden="true"
    >
      {portraits[id]}
    </svg>
  )
}
export function AgentBadge({ id }: { id: Id }) {
  return (
    <span style={accent(id)} className="agentBadge">
      <i />
      {id}
    </span>
  )
}
const coins: Record<string, [string, string, string]> = {
  CLAWD: [
    '#c96143',
    '#ffdbb0',
    'M4 8H7V6H17V8H20V16H18V19H16V16H14V19H12V16H9V19H7V16H4ZM8 10V13H10V10ZM14 10V13H16V10Z',
  ],
  GROK: [
    '#15191d',
    'white',
    'M2 21L15 6L23 2L10 17ZM4 15A8 8 0 0 1 16 5L14 7A6 6 0 0 0 6 13ZM20 9A8 8 0 0 1 8 19L10 17A6 6 0 0 0 18 11Z',
  ],
  PONKE: [
    '#f5bc51',
    '#692e13',
    'M3 9H6Q12 -2 18 9H21V14H18Q18 22 12 22Q6 22 6 14H3ZM7 9L11 12V10ZM17 9L13 12V10ZM8 15Q12 21 16 15Z',
  ],
  WIF: [
    '#dab188',
    '#be586f',
    'M2 10Q11 -3 20 9L22 13H3ZM6 14H9V16H6ZM15 14H18V16H15ZM10 17H14L12 20Z',
  ],
  FARTCOIN: ['#d37d2c', '#ffe879', 'M3 15Q2 10 7 11Q10 1 16 8Q23 8 20 15Q11 20 3 15Z'],
  GOAT: ['#2a3346', '#fff', 'M3 4L11 10L12 5L13 10L21 4L17 14L12 22L7 14Z'],
  POPCAT: ['#eed9b2', '#654931', 'M3 10L5 3L10 8H15L20 3L21 12ZM6 15Q12 10 18 15Q12 25 6 15Z'],
}
export function Coin({ symbol }: { symbol: string }) {
  const coin = coins[symbol]
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="coin">
      <circle
        cx="12"
        cy="12"
        r="11.5"
        stroke="#ffffff36"
        fill={coin?.[0] ?? 'hsl(' + symbol.charCodeAt(1) * 23 + ' 35% 36%)'}
      />
      {coin ? (
        <path fill={coin[1]} d={coin[2]} fillRule="evenodd" />
      ) : (
        <text x="12" y="17" fontSize="14" fontWeight="800" textAnchor="middle" fill="white">
          {symbol[0]}
        </text>
      )}
    </svg>
  )
}
