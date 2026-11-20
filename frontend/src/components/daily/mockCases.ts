import type { KlineBar, SharesPoint } from '../../api/types';
import type { FactorMeta } from './factorMeta';

export interface MockCase {
  bars: KlineBar[];
  shares: SharesPoint[];
}

function noise(i: number, seed: number): number {
  const x = Math.sin(i * 12.9898 + seed * 78.233) * 43758.5453;
  return (x - Math.floor(x)) * 2 - 1;
}

function businessDates(count: number): string[] {
  const out: string[] = [];
  const d = new Date(Date.UTC(2025, 0, 1));
  while (out.length < count) {
    const day = d.getUTCDay();
    if (day !== 0 && day !== 6) out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}

function ema(values: number[], span: number): number[] {
  const k = 2 / (span + 1);
  const out: number[] = [];
  values.forEach((v, i) => out.push(i === 0 ? v : v * k + out[i - 1] * (1 - k)));
  return out;
}

function attachMacd(bars: KlineBar[]): void {
  const closes = bars.map((b) => b.close as number);
  const e12 = ema(closes, 12);
  const e26 = ema(closes, 26);
  const dif = closes.map((_, i) => e12[i] - e26[i]);
  const dea = ema(dif, 9);
  bars.forEach((b, i) => {
    b.dif = dif[i];
    b.dea = dea[i];
    b.hist = 2 * (dif[i] - dea[i]);
  });
}

function basePath(meta: FactorMeta, favorable: boolean): number[] {
  const n = 320;
  const out: number[] = [];
  for (let i = 0; i < n; i += 1) {
    let p: number;
    if (meta.key === 'dd60') {
      p = favorable ? 0.85 + 0.0007 * i + 0.004 * Math.sin(i / 7) : 1.3 - 0.0015 * i + 0.004 * Math.sin(i / 7);
    } else if (meta.key === 'z20') {
      const drift = i >= n - 20 ? (i - (n - 20)) * (favorable ? 0.0012 : -0.0012) : 0;
      p = 1.0 + 0.0002 * i + 0.003 * Math.sin(i / 6) + 0.006 * noise(i, 6) + drift;
    } else if (meta.key === 'r250') {
      p = favorable ? 0.75 + 0.0015 * i : 1.5 - 0.0018 * i;
    } else if (meta.key === 'vol20') {
      p = favorable
        ? 1.0 + 0.0002 * i + 0.002 * Math.sin(i / 7) + 0.004 * noise(i, 1)
        : 1.0 + 0.0001 * i + 0.05 * Math.sin(i / 2.5) + 0.02 * noise(i, 1);
    } else if (meta.key === 'flow_z_60') {
      const turn = i > n - 20 ? (i - (n - 20)) * (favorable ? 0.002 : -0.006) : 0;
      p = 1.0 + 0.0002 * i + 0.004 * Math.sin(i / 6) + 0.002 * noise(i, 2) + turn;
    } else if (meta.key === 'amount_z_60') {
      p = favorable ? 0.9 + 0.0005 * i + 0.003 * Math.sin(i / 6) : 0.9 + 0.0012 * i + 0.003 * Math.sin(i / 6);
    } else if (meta.key === 'hist_norm') {
      p = favorable
        ? 0.9 + 0.0005 * i + 0.000002 * i * i + 0.001 * Math.sin(i / 8)
        : 1.3 - 0.0005 * i - 0.000002 * i * i + 0.001 * Math.sin(i / 8);
    } else {
      // zero_cross_age: 正面=长期单边, 负面=频繁震荡
      p = favorable ? 0.9 + 0.0004 * i + 0.0000035 * i * i + 0.001 * Math.sin(i / 6) : 1.0 + 0.0001 * i + 0.03 * Math.sin(i / 3);
    }
    out.push(Math.max(0.2, p));
  }
  return out;
}

export function buildMockCase(meta: FactorMeta, favorable: boolean): MockCase {
  const dates = businessDates(320);
  const closes = basePath(meta, favorable);
  const bars: KlineBar[] = closes.map((close, i) => {
    const prev = i === 0 ? close : closes[i - 1];
    const open = prev * (1 + 0.002 * noise(i, 3));
    const high = Math.max(open, close) * (1 + 0.004 * Math.abs(noise(i, 4)));
    const low = Math.min(open, close) * (1 - 0.004 * Math.abs(noise(i, 4)));
    const volume = 1e6 * (1 + 0.25 * Math.abs(noise(i, 5)));
    return { date: dates[i], open, close, high, low, volume, dif: null, dea: null, hist: null };
  });

  if (meta.key === 'amount_z_60') {
    const baseVol = 1e6;
    for (let i = 0; i < bars.length; i += 1) {
      bars[i].volume = i >= bars.length - 5 ? baseVol * (favorable ? 0.25 : 4.0) : baseVol;
    }
  }

  attachMacd(bars);

  const shares: SharesPoint[] = dates.map((date, i) => ({
    date,
    shares_yi: 10 * (1 + 0.03 * Math.sin(i / 30) + 0.01 * noise(i, 7)),
  }));
  if (meta.key === 'flow_z_60') {
    shares.length = 0;
    for (let j = 0; j < 60; j += 1) {
      const trend = favorable ? 1 - 0.0006 * j : 1 + 0.0006 * j;
      const lastFive = j >= 55 ? (favorable ? 1 - 0.01 * (j - 54) : 1 + 0.01 * (j - 54)) : 1;
      shares.push({ date: dates[dates.length - 60 + j], shares_yi: 10 * trend * lastFive });
    }
  }

  return { bars, shares };
}

/** 正/负案例的 mock 截面 z: 正向因子拿 +0.9; 反向因子拿 -0.9 才是有利。 */
export function mockZ(meta: FactorMeta, favorable: boolean): number {
  if (meta.weight > 0) return favorable ? 0.9 : -0.9;
  return favorable ? -0.9 : 0.9;
}
