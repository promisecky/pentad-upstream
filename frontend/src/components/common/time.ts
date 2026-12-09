const pad = (value: number): string => String(value).padStart(2, '0');

/** 剩余毫秒 → MM:SS / HH:MM:SS / N天 HH:MM:SS；负数按 0 处理。 */
export function fmtDuration(ms: number): string {
  const total = Math.max(0, Math.ceil(ms / 1000));
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  if (days > 0) return `${days}天 ${pad(hours)}:${pad(minutes)}:${pad(seconds)}`;
  if (hours > 0) return `${pad(hours)}:${pad(minutes)}:${pad(seconds)}`;
  return `${pad(minutes)}:${pad(seconds)}`;
}

const shanghaiClock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour12: false,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

/** epoch 毫秒 → Asia/Shanghai 的 HH:MM:SS。 */
export function fmtShanghaiClock(ms?: number | null): string {
  if (ms == null || !Number.isFinite(ms)) return '—';
  return shanghaiClock.format(new Date(ms));
}
