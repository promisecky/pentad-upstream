import { useEffect, useState } from 'react';

/** 本地时钟：默认每秒刷新；放在独立组件里，避免整页每秒重渲染。 */
export function useNow(intervalMs = 1000): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
  return now;
}
