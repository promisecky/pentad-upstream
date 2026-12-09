import { useNow } from './useNow';

/**
 * 用服务端毫秒时钟校准本地 tick。
 * dataUpdatedAt 是查询完成的时间；服务端时间戳与它配对，避免浏览器时钟/时区漂移。
 */
export function useServerNow(serverNowMs?: number | null, dataUpdatedAt?: number): number {
  const now = useNow(1000);
  const localNow = now.getTime();
  if (serverNowMs == null) return localNow;
  const anchor = dataUpdatedAt && dataUpdatedAt > 0 ? dataUpdatedAt : null;
  if (anchor == null) return serverNowMs;
  return serverNowMs + Math.max(0, localNow - anchor);
}
