import { useSyncExternalStore } from 'react'
import { createMockArena } from './mockArenaEngine.ts'
export const stream = createMockArena()
export const connectArena = async () => {}
export const useArenaStream = () => useSyncExternalStore(stream.subscribe, stream.getSnapshot)
