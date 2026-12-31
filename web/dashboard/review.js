/* 盘后复盘 · Vue 3（无构建）· Apple-inspired Operate surface */
const { createApp, ref, reactive, computed, onMounted, onBeforeUnmount, watch, nextTick } = Vue;

const PALETTE_LIGHT = ['#0066cc', '#e06500', '#0a8f8f', '#8944ab'];
const PALETTE_DARK = ['#5aa9ff', '#ff9f0a', '#45c8c0', '#c08cff'];
const THEME_KEY = 'review-theme';
const themeMode = ref('light');
function storedTheme() {
  try { const v = localStorage.getItem(THEME_KEY); return v === 'dark' || v === 'light' ? v : ''; } catch (e) { return ''; }
}
function initialTheme() {
  return storedTheme() || ((window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light');
}
function applyTheme(mode) {
  document.documentElement.setAttribute('data-theme', mode);
  document.documentElement.style.colorScheme = mode;
  const m = document.querySelector('meta[name="theme-color"]');
  if (m) m.setAttribute('content', mode === 'dark' ? '#0d0d0f' : '#1d1d1f');
}
themeMode.value = initialTheme();
applyTheme(themeMode.value);
const NUM = /(?<![\dA-Za-z])([+−-]\d[\d,]*(?:\.\d+)?%?)/g;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

const fmtN = (v, d = 2) => {
  if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '—';
  return Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
};
const fmtPct = (v) => {
  if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '—';
  const n = Number(v);
  return (n > 0 ? '+' : '') + fmtN(n, 2) + '%';
};
const cls = (v) => {
  if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '';
  const n = Number(v);
  return n > 0 ? 'up' : n < 0 ? 'down' : '';
};

/* 把带正负号的数字染色，日期里的连字符不算 */
function colorParts(text) {
  const s = String(text == null ? '' : text);
  const parts = [];
  let last = 0;
  for (const m of s.matchAll(NUM)) {
    const tok = m[1];
    if (m.index > last) parts.push({ t: s.slice(last, m.index), cls: '' });
    const num = parseFloat(tok.replace('−', '-').replace(/,/g, ''));
    let c = '';
    if (tok[0] === '+' || tok[0] === '-' || tok[0] === '−') {
      if (num > 0) c = 'up'; else if (num < 0) c = 'down';
    }
    parts.push({ t: tok, cls: c });
    last = m.index + tok.length;
  }
  if (last < s.length) parts.push({ t: s.slice(last), cls: '' });
  return parts;
}

/* 按分隔符切分，括号里的分隔符不切 */
function splitTop(s, sep) {
  const out = [];
  let depth = 0, cur = '';
  for (const ch of String(s == null ? '' : s)) {
    if (ch === '（' || ch === '(') depth++;
    else if (ch === '）' || ch === ')') depth = Math.max(0, depth - 1);
    if (ch === sep && depth === 0) { out.push(cur); cur = ''; } else cur += ch;
  }
  out.push(cur);
  return out.map((x) => x.trim()).filter(Boolean);
}

/* ---------- 复盘正文渲染 ---------- */
function renderDoc(text) {
  const out = [];
  for (const raw of String(text || '').split('\n')) {
    const line = raw.replace(/\s+$/, '');
    const trimmed = line.trim();
    if (!trimmed) { out.push({ type: 'gap', raw: '', body: '', parts: [] }); continue; }
    let type = 'p', body = trimmed;
    if (/^【.*】$/.test(trimmed) || /^[▍■]/.test(trimmed)) {
      type = 'h';
      body = trimmed.replace(/^[▍■]\s*/, '');
    } else if (/^[·•\-]\s*/.test(trimmed)) {
      type = 'li';
      body = trimmed.replace(/^[·•\-]\s*/, '');
    }
    const indented = /^\s{2,}/.test(line) && type !== 'h';
    out.push({
      type, raw: trimmed, body, indented,
      parts: colorParts(body),
      marker: (type === 'li' && !/^[①-⑳]/.test(body)) ? 'dot' : '',
    });
  }
  return out;
}

const L1_TIP_HEAD = 'L1 = 全市场情绪分（0–10 分）：从 10 分起，按沪深300 单日跌幅（≤ -2.5% 扣 4 分）、跌停/涨停家数比（> 1.2 且连续两日触发扣 3 分）、高位大面家数（近 20 日涨停 ≥5 次且当日自盘中高点回落 ≥8% 的活跃股，≥8 家扣 1 分、≥15 家扣 3 分）扣分；括号内为较前一日变化。';
const L1_TIP_TAIL = '只作情绪读数，不是买卖信号。';
const CYCLE_TIP_HEAD = '周期位置：按最高连板、涨停家数和晋级率，把一轮情绪周期分为冰点 / 启动 / 发酵 / 加速 / 退潮。起点取最近一次「最高板 ≤ 2 或涨停不足 40 家」的交易日（当天算第 1 日），之后每个交易日推进一天。';
const CYCLE_TIP_TAIL = '只作情绪读数，不是买卖信号。';
const PHASE_META = {
  冰点: { color: 'var(--ph-ice)', rule: '冰点：涨停 < 40 家，或最高板 ≤ 2。' },
  启动: { color: 'var(--ph-start)', rule: '启动：排除冰点、加速、退潮后，最高板 ≤ 3。' },
  发酵: { color: 'var(--ph-ferment)', rule: '发酵：排除冰点、加速、退潮后，最高板 > 3。' },
  加速: { color: 'var(--ph-accel)', rule: '加速：未触发冰点，最高板 ≥ 本轮周期前高，且晋级率 ≥ 0.35。' },
  退潮: { color: 'var(--ph-ebb)', rule: '退潮：未触发冰点，最高板低于本轮周期前高，且晋级率 < 0.25。' },
};
const PHASE_ORDER = ['冰点', '启动', '发酵', '加速', '退潮'];
function phaseColor(name) { return (PHASE_META[name] && PHASE_META[name].color) || '#c7c7cc'; }

/* 从日卡开头解析：判定 / 周期位置 / 国家队 / ETF 变动 */
function parseIntro(card) {
  const rawLines = String(card || '').split('\n');
  const lines = [];
  for (const raw of rawLines) {
    const t = raw.trim();
    if (!t) continue;
    if (/^[▍■]/.test(t)) break;
    if (/^【.*】$/.test(t)) continue;
    lines.push(t);
  }
  const m = {
    titleRaw: '', titleParts: [], detail: '', facts: [], meta: [],
    fundSummary: null, etfMoves: [], extras: [], fallback: [], hasVerdict: false,
  };
  for (const t of lines) {
    if (/^判定[：:]/.test(t)) {
      const segs = splitTop(t.replace(/^判定[：:]\s*/, ''), '｜');
      if (segs.length) {
        const head = segs[0];
        const pm = head.match(/^(.*?)（([\s\S]*)）\s*$/);
        m.titleRaw = (pm ? pm[1] : head).trim();
        m.detail = pm ? pm[2].trim() : '';
        m.titleParts = m.titleRaw.split('/').map((x) => x.trim()).filter(Boolean);
        m.facts = segs.slice(1).map((x) => ({ parts: colorParts(x) }));
        m.hasVerdict = !!m.titleRaw;
      }
    } else if (/^周期位置/.test(t)) {
      const segs = splitTop(t.replace(/^周期位置\s*/, ''), '｜');
      m.meta = segs.filter((x) => !/^(最高|涨停|晋级率)/.test(x)).map((x) => ({ parts: colorParts(x) }));
    } else if (/^国家队/.test(t)) {
      const ci = t.search(/[：:]/);
      if (ci > 0) {
        const label = t.slice(0, ci).trim();
        const segs = splitTop(t.slice(ci + 1).trim(), '｜');
        const total = { raw: segs[0] || '', num: '', unit: '' };
        if (segs[0]) {
          const tm = segs[0].match(/^([\d,.]+)\s*(.*)$/);
          if (tm) { total.num = tm[1]; total.unit = tm[2] || ''; }
        }
        const facts = segs.slice(1).map((x) => ({ parts: colorParts(x.replace(/｜/g, ' · ')) }));
        m.fundSummary = { label, total, facts };
      } else {
        m.extras.push({ parts: colorParts(t) });
      }
    } else if (/^[·•]?\s*ETF\s*变动/.test(t)) {
      const mv = t.replace(/^[·•]?\s*ETF\s*变动\s*[：:]?\s*/, '');
      m.etfMoves = splitTop(mv, '、').map((s) => {
        const mm = s.match(/^([A-Za-z0-9]+)\s+(.+)$/);
        return mm ? { code: mm[1], parts: colorParts(mm[2]) } : { code: '', parts: colorParts(s) };
      });
    } else {
      m.extras.push({ parts: colorParts(t) });
    }
  }
  m.fallback = lines.map((t) => ({ parts: colorParts(t) }));
  return m;
}

/* 观察名单 */
function watchMeta(title) {
  let t = String(title || '').trim();
  let sub = '';
  const pm = t.match(/^(.*?)（([\s\S]*)）\s*$/);
  if (pm) { t = pm[1].trim(); sub = pm[2].trim(); }
  if (/结局/.test(t)) return { main: '昨日观察名单', sub: sub || '结局' };
  if (/昨天|昨日/.test(t)) return { main: '昨日观察名单', sub: sub || '兑现' };
  if (/今天|今日/.test(t)) return { main: '今日观察名单', sub: sub || '明天核对' };
  return { main: t, sub };
}

function parseStockHead(body) {
  let s = String(body || '').replace(/^\d+[.、]\s*/, '').trim();
  let lead = s, tagStr = '';
  const pm = s.match(/^(.*?)（([\s\S]*)）\s*$/);
  if (pm) { lead = pm[1].trim(); tagStr = pm[2]; }
  let name = '', code = '';
  const toks = lead.split(/\s+/).filter(Boolean);
  if (toks.length >= 2) { code = toks.pop(); name = toks.join(' '); }
  else if (toks.length === 1) {
    if (/^(?:(?:sh|sz|bj)\.?\d{5,6}|\d{5,6})$/i.test(toks[0])) code = toks[0]; else name = toks[0];
  }
  const tags = splitTop(tagStr, '｜').map((t) => {
    const tone = /^非主线$/.test(t) ? 'muted' : /主线$/.test(t) ? 'accent' : /^\d+板$/.test(t) ? 'strong' : '';
    return { parts: colorParts(t), tone };
  });
  return { name, code, tags };
}

function isStockHeadLine(body) {
  const s = String(body || '').trim();
  return /^\d+[.、]\s*\S+/.test(s) && /（[^）]*\d+\s*板/.test(s);
}

function buildWatch(sections) {
  const out = [];
  for (const sec of sections) {
    const meta = watchMeta(sec.title);
    const isResult = /结局|结果|回顾|兑现/.test(sec.title);
    const lines = sec.lines.filter((l) => l.type !== 'gap');
    if (isResult) {
      const rows = [];
      for (const l of lines) {
        const txt = l.body;
        if (!txt) continue;
        if (/^结果[：:]/.test(txt)) {
          rows.push({ kind: 'summary', label: '结果', parts: colorParts(txt.replace(/^结果[：:]\s*/, '')) });
        } else {
          rows.push({ kind: 'row', parts: colorParts(txt) });
        }
      }
      out.push(Object.assign({ kind: 'result', rows }, meta));
      continue;
    }
    const hasStocks = lines.some((l) => isStockHeadLine(l.body));
    if (!hasStocks) {
      out.push(Object.assign({ kind: 'note', notes: lines.map((l) => ({ parts: l.parts })) }, meta));
      continue;
    }
    const stocks = [];
    const preamble = [];
    let cur = null;
    for (const l of lines) {
      if (!l.body) continue;
      if (isStockHeadLine(l.body)) {
        cur = Object.assign(parseStockHead(l.body), { details: [] });
        stocks.push(cur);
      } else if (cur) {
        const dm = l.body.match(/^([^：:]{1,4})[：:]\s*([\s\S]*)$/);
        if (dm) cur.details.push({ label: dm[1].trim(), parts: colorParts(dm[2]) });
        else cur.details.push({ label: '', parts: l.parts });
      } else {
        preamble.push({ parts: l.parts });
      }
    }
    out.push(Object.assign({ kind: 'watch', stocks, preamble }, meta));
  }
  return out;
}

/* 图例末值：最新一期相对上一期的百分比涨跌 */
function periodChangeOf(series) {
  return (series || []).map((s) => {
    const vals = (s.vals || []).map((v) => (v == null ? null : Number(v)));
    let i = vals.length - 1;
    while (i >= 0 && vals[i] == null) i--;
    let j = i - 1;
    while (j >= 0 && vals[j] == null) j--;
    const prev = j >= 0 ? vals[j] : null;
    const val = i < 0 || prev == null || prev <= 1e-9 ? null : (vals[i] / prev - 1) * 100;
    return { name: s.name, color: s.color, val };
  });
}

/* ---------- 迷你折线图 ---------- */
const LineChart = {
  props: {
    dates: { type: Array, default: () => [] },
    series: { type: Array, default: () => [] },
    win: { type: Number, default: 5 },
    start: { type: Number, default: null },
    minWin: { type: Number, default: 2 },
    maxWin: { type: Number, default: 120 },
    mode: { type: String, default: 'pct' },
    basis: { type: String, default: 'first' },
    tipBasis: { type: String, default: '' },
    height: { type: Number, default: 260 },
    unit: { type: String, default: '' },
    label: { type: String, default: '' },
  },
  emits: ['update:win', 'update:start', 'reset'],
  setup(props, { emit }) {
    const wrap = ref(null);
    const svgEl = ref(null);
    const dragging = ref(false);
    const tip = ref(null);
    const W = ref(720);
    const hover = ref(-1);
    const H = computed(() => props.height);
    const palette = computed(() => (themeMode.value === 'dark' ? PALETTE_DARK : PALETTE_LIGHT));
    const L = 54, R = 14, T = 16, B = 30;
    let ro = null;
    let drag = null;
    let wheelAcc = 0;
    let wheelTimer = null;

    function range() {
      const n = (props.dates || []).length;
      if (!n) return { n: 0, k: 0, s: 0, maxStart: 0 };
      const k = clamp(Math.round(props.win || 5), 1, n);
      const maxStart = Math.max(0, n - k);
      const s = props.start == null ? maxStart : clamp(Math.round(props.start), 0, maxStart);
      return { n, k, s, maxStart };
    }
    function emitRange(nk, ns, n) {
      const maxStart = Math.max(0, n - nk);
      ns = clamp(Math.round(ns), 0, maxStart);
      emit('update:win', nk);
      emit('update:start', ns >= maxStart ? null : ns);
    }

    function measure() {
      if (!wrap.value) return;
      const w = wrap.value.clientWidth;
      if (w > 0) W.value = Math.max(280, Math.floor(w));
    }
    function onLeave() { if (!dragging.value) hover.value = -1; }

    const view = computed(() => {
      const dates = props.dates || [];
      const n = dates.length;
      const series = props.series || [];
      if (!n || !series.length) return null;
      const r = range();
      const k = r.k, start = r.s;
      if (k < 1) return null;
      const idx = [];
      for (let i = start; i < start + k; i++) idx.push(i);
      const plotW = W.value - L - R;
      const plotH = H.value - T - B;
      const xs = idx.map((_, j) => (k > 1 ? L + (j / (k - 1)) * plotW : L + plotW / 2));
      const ser = series.map((s, si) => {
        const prevMode = props.mode === 'pct' && props.basis === 'prev';
        const raw = idx.map((i) => (s.vals && s.vals[i] != null ? Number(s.vals[i]) : null));
        const base = props.mode === 'pct' && !prevMode ? raw.find((v) => v != null && v > 1e-9) : null;
        const yv = idx.map((i, j) => {
          const v = raw[j];
          if (v == null) return null;
          if (props.mode !== 'pct') return v;
          if (prevMode) {
            const p = i > 0 && s.vals && s.vals[i - 1] != null ? Number(s.vals[i - 1]) : null;
            return p == null || p <= 1e-9 ? null : (v / p - 1) * 100;
          }
          return base != null ? (v / base - 1) * 100 : null;
        });
        return { name: s.name, color: s.color || palette.value[si % palette.value.length], vals: yv };
      }).filter((s) => s.vals.filter((v) => v != null).length >= 2);
      if (!ser.length) return null;
      const all = ser.flatMap((s) => s.vals).filter((v) => v != null);
      let lo = Math.min.apply(null, all), hi = Math.max.apply(null, all);
      if (!isFinite(lo) || !isFinite(hi)) return null;
      if (props.mode === 'pct') { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
      if (hi - lo < 1e-9) { hi += 0.5; lo -= 0.5; }
      const pad = (hi - lo) * 0.12;
      lo -= pad; hi += pad;
      const y = (v) => T + (1 - (v - lo) / (hi - lo)) * plotH;
      const yticks = [];
      for (let i = 0; i < 5; i++) {
        const v = lo + ((hi - lo) * i) / 4;
        yticks.push({ v, y: y(v) });
      }
      const tickMax = W.value < 380 ? 3 : 4;
      const xt = [];
      let lastTickIdx = -1;
      for (let j = 0; j <= tickMax; j++) {
        const ti = k > 1 ? Math.round((j * (k - 1)) / tickMax) : 0;
        if (ti === lastTickIdx) continue;
        lastTickIdx = ti;
        xt.push({ x: xs[ti], label: (dates[idx[ti]] || '').slice(5) });
      }
      const paths = ser.map((s) => {
        let d = '', open = false;
        s.vals.forEach((v, j) => {
          if (v == null) { open = false; return; }
          d += (open ? 'L' : 'M') + xs[j].toFixed(1) + ' ' + y(v).toFixed(1) + ' ';
          open = true;
        });
        return d.trim();
      });
      let area = '';
      if (ser.length === 1 && paths[0]) {
        const y0 = y(clamp(0, lo, hi)).toFixed(1);
        area = paths[0] + ' L' + xs[k - 1].toFixed(1) + ' ' + y0 + ' L' + xs[0].toFixed(1) + ' ' + y0 + ' Z';
      }
      return { xs, ser, paths, area, y, yticks, xt, k, start, idx };
    });

    function onHover(ev) {
      const svg = svgEl.value;
      const r = svg ? svg.getBoundingClientRect() : null;
      const v = view.value;
      if (!v || !r || !r.width) return;
      const px = ((ev.clientX - r.left) / r.width) * W.value;
      let best = 0, dist = 1e9;
      v.xs.forEach((x, j) => { const d = Math.abs(x - px); if (d < dist) { dist = d; best = j; } });
      hover.value = best;
      const el = tip.value;
      if (el) {
        el.style.left = Math.max(8, Math.min(ev.clientX + 14, window.innerWidth - 196)) + 'px';
        el.style.top = Math.max(8, Math.min(ev.clientY + 14, window.innerHeight - 130)) + 'px';
      }
    }
    function onMove(ev) {
      if (dragging.value) { onDrag(ev); return; }
      onHover(ev);
    }
    function onDown(ev) {
      if (ev.pointerType === 'mouse' && ev.button !== 0) return;
      const v = view.value;
      if (!v || !svgEl.value) return;
      drag = { x: ev.clientX, start: v.start, k: v.k };
      dragging.value = true;
      hover.value = -1;
      try { svgEl.value.setPointerCapture(ev.pointerId); } catch (e) {}
      if (ev.pointerType === 'mouse') ev.preventDefault();
    }
    function onDrag(ev) {
      if (!drag || !svgEl.value) return;
      const r = svgEl.value.getBoundingClientRect();
      if (!r.width) return;
      const n = (props.dates || []).length;
      const plotW = W.value - L - R;
      const perIdx = (W.value / r.width) * (drag.k > 1 ? plotW / (drag.k - 1) : plotW);
      const shift = Math.round((ev.clientX - drag.x) / Math.max(1, perIdx));
      const maxStart = Math.max(0, n - drag.k);
      const ns = clamp(drag.start - shift, 0, maxStart);
      emit('update:start', ns >= maxStart ? null : ns);
    }
    function onUp(ev) {
      if (!drag && !dragging.value) return;
      drag = null;
      dragging.value = false;
      try { if (svgEl.value && ev && ev.pointerId != null) svgEl.value.releasePointerCapture(ev.pointerId); } catch (e) {}
    }
    function zoomAt(factor, clientX) {
      const v = view.value;
      const svg = svgEl.value;
      if (!v || !svg || dragging.value) return;
      const n = (props.dates || []).length;
      const minK = Math.max(1, Math.min(props.minWin || 2, n));
      const maxK = Math.max(minK, Math.min(props.maxWin || 120, n));
      let nk = Math.round(v.k * factor);
      if (nk === v.k) nk = factor > 1 ? v.k + 1 : v.k - 1;
      nk = clamp(nk, minK, maxK);
      if (nk === v.k) return;
      const r = svg.getBoundingClientRect();
      let frac = 0.5;
      if (clientX != null && r.width) {
        const px = ((clientX - r.left) / r.width) * W.value;
        frac = clamp((px - L) / Math.max(1, W.value - L - R), 0, 1);
      }
      const anchorIdx = clamp(Math.round(v.start + frac * (v.k - 1)), 0, n - 1);
      const ns = Math.round(anchorIdx - frac * (nk - 1));
      hover.value = -1;
      emitRange(nk, ns, n);
    }
    function onWheel(ev) {
      if (!view.value) return;
      ev.preventDefault();
      wheelAcc += ev.deltaY;
      if (Math.abs(wheelAcc) < 24) {
        if (wheelTimer) clearTimeout(wheelTimer);
        wheelTimer = setTimeout(() => { wheelAcc = 0; }, 200);
        return;
      }
      const dy = clamp(wheelAcc, -300, 300);
      wheelAcc = 0;
      zoomAt(Math.exp(dy * 0.0018), ev.clientX);
    }
    function onKey(ev) {
      const v = view.value;
      if (!v) return;
      const n = (props.dates || []).length;
      if (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') {
        ev.preventDefault();
        const ns = clamp(v.start + (ev.key === 'ArrowRight' ? 1 : -1), 0, Math.max(0, n - v.k));
        hover.value = -1;
        emitRange(v.k, ns, n);
      } else if (ev.key === '+' || ev.key === '=') {
        ev.preventDefault();
        zoomAt(0.8, null);
      } else if (ev.key === '-' || ev.key === '_') {
        ev.preventDefault();
        zoomAt(1.25, null);
      } else if (ev.key === '0' || ev.key === 'Home') {
        ev.preventDefault();
        hover.value = -1;
        emit('reset');
      }
    }
    function onDbl() {
      hover.value = -1;
      emit('reset');
    }
    function fmtTick(v) {
      if (v == null || !isFinite(v)) return '';
      if (props.mode === 'pct') return (v > 0 ? '+' : '') + v.toFixed(1) + '%';
      return (v > 0 ? '+' : '') + v.toFixed(1);
    }
    function fmtTip(v) {
      if (v == null || !isFinite(v)) return '—';
      if (props.mode === 'pct') return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
      return (v > 0 ? '+' : '') + v.toFixed(2) + (props.unit || '');
    }

    onMounted(() => {
      measure();
      if (typeof ResizeObserver !== 'undefined' && wrap.value) {
        ro = new ResizeObserver(measure);
        ro.observe(wrap.value);
      }
      window.addEventListener('resize', measure);
      window.addEventListener('scroll', onLeave, true);
    });
    onBeforeUnmount(() => {
      if (ro) ro.disconnect();
      if (wheelTimer) clearTimeout(wheelTimer);
      window.removeEventListener('resize', measure);
      window.removeEventListener('scroll', onLeave, true);
    });

    return { wrap, tip, svgEl, dragging, W, H, L, R, T, B, view, hover, onMove, onDown, onDrag, onUp, onWheel, onKey, onDbl, onLeave, fmtTick, fmtTip };
  },
  template: document.getElementById('chart-tpl').innerHTML,
};

/* ---------- 情绪周期（L1 情绪分 + 周期位置） ---------- */
function cycleAt(dates, byDate, i) {
  const rows = dates.slice(Math.max(0, i - 20), i + 1).map((d) => {
    const b = (byDate[d] && byDate[d].breadth) || {};
    return { d, mb: Number(b.max_board) || 0, lu: Number(b.lu) || 0, pr: Number(b.promote) || 0 };
  });
  if (!rows.length) return null;
  const last = rows[rows.length - 1];
  let start = null;
  for (let k = rows.length - 2; k >= 0; k--) {
    if (rows[k].mb <= 2 || rows[k].lu < 40) { start = k; break; }
  }
  const cyc = start == null ? rows : rows.slice(start);
  const day = start == null ? rows.length : rows.length - start;
  const mx = cyc.length > 1 ? Math.max.apply(null, cyc.slice(0, -1).map((r) => r.mb)) : 0;
  let phase;
  if (last.lu < 40 || last.mb <= 2) phase = '冰点';
  else if (last.mb >= mx && last.pr >= 0.35) phase = '加速';
  else if (last.mb < mx && last.pr < 0.25) phase = '退潮';
  else if (last.mb <= 3) phase = '启动';
  else phase = '发酵';
  return { phase, day, origin: cyc[0].d, maxBoard: last.mb, lu: last.lu, promote: last.pr };
}

const CycleChart = {
  props: { rows: { type: Array, default: () => [] } },
  setup(props) {
    const WIN = 10;
    const wrap = ref(null);
    const stage = ref(null);
    const tip = ref(null);
    const W = ref(720);
    const hover = ref(-1);
    const tipPos = ref({ left: '0px', top: '0px' });
    const startIdx = ref(Math.max(0, (props.rows || []).length - WIN));
    const endIdx = ref(Math.max(0, (props.rows || []).length - 1));
    const rangeBtn = ref(null);
    const calEl = ref(null);
    const calOpen = ref(false);
    const calYM = ref('');
    const calPos = ref({ left: '-9999px', top: '-9999px' });
    const draftStart = ref(startIdx.value);
    const draftEnd = ref(endIdx.value);
    const pickAnchor = ref(null);
    const calHover = ref(-1);
    const weekdays = ['一', '二', '三', '四', '五', '六', '日'];
    let touch = null;
    const L = 32, R = 12;
    const yTicks = [0, 2, 4, 6, 8, 10];
    const phases = PHASE_ORDER.map((name) => ({ name, color: PHASE_META[name].color, rule: PHASE_META[name].rule }));
    const viewRows = computed(() => {
      const all = props.rows || []; const n = all.length; if (!n) return [];
      const s = clamp(startIdx.value, 0, n - 1);
      const e = clamp(endIdx.value, s, n - 1);
      return all.slice(s, e + 1);
    });
    const dateIndex = computed(() => {
      const m = new Map();
      (props.rows || []).forEach((r, i) => m.set(r.date, i));
      return m;
    });
    const calMonths = computed(() => {
      const set = new Set();
      (props.rows || []).forEach((r) => set.add(r.date.slice(0, 7)));
      return Array.from(set).sort();
    });
    const calTitle = computed(() => {
      const p = calYM.value.split('-');
      return p.length === 2 ? p[0] + ' 年 ' + Number(p[1]) + ' 月' : '';
    });
    const canPrev = computed(() => calMonths.value.some((m) => m < calYM.value));
    const canNext = computed(() => calMonths.value.some((m) => m > calYM.value));
    const presets = computed(() => {
      const n = (props.rows || []).length;
      if (!n) return [];
      const list = [];
      [5, 10, 20].forEach((k) => {
        if (k < n) list.push({ key: 'd' + k, label: '近' + k + '日', s: n - k, e: n - 1 });
      });
      list.push({ key: 'all', label: '全部', s: 0, e: n - 1 });
      return list;
    });
    const activePreset = computed(() => {
      if (!calOpen.value) return '';
      const s = Math.min(draftStart.value, draftEnd.value);
      const e = Math.max(draftStart.value, draftEnd.value);
      const hit = presets.value.find((p) => p.s === s && p.e === e);
      return hit ? hit.key : '';
    });
    const rangeTriggerText = computed(() => {
      const all = props.rows || []; const n = all.length; if (!n) return '';
      const s = calOpen.value ? draftStart.value : startIdx.value;
      const e = calOpen.value ? draftEnd.value : endIdx.value;
      const a = all[clamp(s, 0, n - 1)]; const b = all[clamp(e, 0, n - 1)];
      if (!a || !b) return '';
      return a.date === b.date ? a.date : a.date + ' → ' + b.date;
    });
    const calCells = computed(() => {
      const mch = /^(\d{4})-(\d{2})$/.exec(calYM.value); if (!mch) return [];
      const y = Number(mch[1]); const m = Number(mch[2]);
      const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7;
      const days = new Date(y, m, 0).getDate();
      const cells = [];
      for (let i = 0; i < lead; i++) cells.push({ key: 'b' + i, blank: true });
      const all = props.rows || []; const map = dateIndex.value;
      let a = null; let b = null;
      if (all.length) {
        if (pickAnchor.value != null) {
          const h = calHover.value >= 0 ? calHover.value : pickAnchor.value;
          a = Math.min(pickAnchor.value, h); b = Math.max(pickAnchor.value, h);
        } else {
          a = Math.min(draftStart.value, draftEnd.value); b = Math.max(draftStart.value, draftEnd.value);
        }
        a = clamp(a, 0, all.length - 1); b = clamp(b, a, all.length - 1);
      }
      const aIso = all[a] ? all[a].date : ''; const bIso = all[b] ? all[b].date : '';
      for (let d = 1; d <= days; d++) {
        const iso = y + '-' + String(m).padStart(2, '0') + '-' + String(d).padStart(2, '0');
        const idx = map.get(iso); const has = idx !== undefined;
        const sel = has && !!aIso && (iso === aIso || iso === bIso);
        const range = !!aIso && iso > aIso && iso < bIso;
        let aria = iso;
        if (!has) aria += '，无复盘数据';
        else if (sel) aria += (iso === aIso && iso === bIso) ? '，已选为单日' : (iso === aIso ? '，已选为起始日' : '，已选为结束日');
        else if (range) aria += '，在所选区间内';
        cells.push({ key: iso, day: d, iso, idx: has ? idx : -1, has, sel, range, aria });
      }
      return cells;
    });
    const rangeLabel = computed(() => {
      const vis = viewRows.value; if (!vis.length) return '';
      const a = vis[0].date, b = vis[vis.length - 1].date;
      let span;
      if (a === b) span = a.slice(5);
      else if (a.slice(0, 4) === b.slice(0, 4)) span = a.slice(5) + ' 至 ' + b.slice(5);
      else span = a + ' 至 ' + b;
      return '显示 ' + span + ' · 共 ' + vis.length + ' 个交易日';
    });
    const geom = computed(() => {
      const w = Math.max(240, W.value);
      const cmp = w < 520;
      const rows = viewRows.value;
      const n = rows.length;
      const T = 10;
      const plotH = cmp ? 112 : 150;
      const plotW = Math.max(40, w - L - R);
      const stripY = T + plotH + 16;
      const stripH = cmp ? 12 : 14;
      const axisY = stripY + stripH + (cmp ? 18 : 20);
      const h = axisY + 5;
      const step = plotW / Math.max(1, n);
      const gap = Math.max(1.2, Math.min(3, step * 0.14));
      const cellW = Math.max(2, step - gap);
      const cx = (i) => L + (i + 0.5) * step;
      const y = (v) => T + plotH - clamp(Number(v) || 0, 0, 10) / 10 * plotH;
      return { w, cmp, n, T, plotH, plotW, stripY, stripH, axisY, h, step, gap, cellW, rx: Math.min(4, cellW / 2), cx, y, cellX: (i) => L + i * step + gap / 2 };
    });
    const nowPhase = computed(() => { const rows = props.rows || []; return rows.length ? rows[rows.length - 1].phase : ''; });
    const xTicks = computed(() => {
      const rows = viewRows.value; const n = rows.length; if (!n) return [];
      const max = geom.value.cmp ? 4 : 6;
      let idxs;
      if (n <= max) idxs = rows.map((_, i) => i);
      else {
        const m = Math.min(max, Math.floor((n - 1) / 2) + 1);
        const set = new Set();
        for (let j = 0; j < m; j++) set.add(Math.round(j * (n - 1) / (m - 1)));
        idxs = Array.from(set).sort((a, b) => a - b);
      }
      return idxs.map((i) => ({ i, label: rows[i].date.slice(5) }));
    });
    const linePath = computed(() => {
      const g = geom.value; let d = ''; let open = false; let any = false;
      viewRows.value.forEach((r, i) => {
        if (r.l1 == null) { open = false; return; }
        d += (open ? 'L' : 'M') + g.cx(i).toFixed(1) + ' ' + g.y(r.l1).toFixed(1) + ' ';
        open = true; any = true;
      });
      return any ? d.trim() : '';
    });
    const ariaLabel = computed(() => {
      const rows = props.rows || []; const vis = viewRows.value;
      if (!rows.length || !vis.length) return '情绪周期图：暂无数据';
      return '情绪周期图，共 ' + rows.length + ' 个交易日，当前显示 ' + vis[0].date + ' 至 ' + vis[vis.length - 1].date + '，共 ' + vis.length + ' 个交易日。可点击下方时间段按钮在日历中选择起止交易日；左右方向键查看当前时段每日读数。';
    });
    function fmtL1(r) {
      if (!r || r.l1 == null) return '—';
      if (r.delta == null) return fmtN(r.l1, 1);
      return fmtN(r.l1, 1) + '（' + (r.delta === 0 ? '0' : (r.delta > 0 ? '+' : '') + fmtN(r.delta, 1)) + '）';
    }
    function locate(ev) {
      const st = stage.value; const g = geom.value; if (!st || !g.n) return -1;
      const r = st.getBoundingClientRect();
      if (!r.width) return -1;
      const px = ev.clientX - r.left;
      if (px < L - 6 || px > g.w - R + 6) return -1;
      return Math.max(0, Math.min(g.n - 1, Math.floor((px - L) / g.step)));
    }
    function placeTip(clientX, clientY) {
      const el = tip.value;
      const tw = el ? el.offsetWidth : 210;
      const th = el ? el.offsetHeight : 110;
      let left = clientX + 14;
      if (left + tw > window.innerWidth - 8) left = clientX - tw - 14;
      left = Math.max(8, Math.min(left, window.innerWidth - tw - 8));
      let top = clientY + 14;
      if (top + th > window.innerHeight - 8) top = clientY - th - 12;
      top = Math.max(8, top);
      tipPos.value = { left: Math.round(left) + 'px', top: Math.round(top) + 'px' };
    }
    function positionTipForHover() {
      const st = stage.value; if (!st) return;
      const vis = viewRows.value; const row = vis[hover.value]; if (!row) return;
      const r = st.getBoundingClientRect(); const g = geom.value;
      const yv = row.l1 == null ? 5 : row.l1;
      placeTip(r.left + g.cx(hover.value) + 8, Math.min(r.top + g.y(yv) + 8, r.bottom - 8));
    }
    function onMove(ev) {
      if (calOpen.value) return;
      if (ev.pointerType === 'touch' && touch) {
        if (touch.swiped) return;
        if (Math.abs(ev.clientX - touch.x) > 8 || Math.abs(ev.clientY - touch.y) > 8) { touch.swiped = true; hover.value = -1; return; }
      }
      const i = locate(ev);
      if (i < 0) { hover.value = -1; return; }
      hover.value = i;
      placeTip(ev.clientX, ev.clientY);
    }
    function onDown(ev) {
      if (calOpen.value) return;
      if (ev.pointerType === 'mouse' && ev.button !== 0) return;
      touch = ev.pointerType === 'touch' ? { x: ev.clientX, y: ev.clientY, swiped: false } : null;
      const i = locate(ev);
      if (i < 0) return;
      hover.value = i;
      placeTip(ev.clientX, ev.clientY);
    }
    function onUp() { touch = null; }
    function onLeave(ev) {
      if (ev && ev.type === 'scroll') { hover.value = -1; if (calOpen.value) closeCal(false); return; }
      if (ev && ev.pointerType === 'touch') return;
      hover.value = -1;
    }
    function onKey(d) {
      if (calOpen.value) return;
      const vis = viewRows.value; const n = vis.length; if (!n) return;
      if (hover.value < 0) { hover.value = n - 1; positionTipForHover(); return; }
      const next = Math.max(0, Math.min(n - 1, hover.value + d));
      hover.value = next;
      positionTipForHover();
    }
    function positionCal() {
      const b = rangeBtn.value; const el = calEl.value; if (!b || !el) return;
      const r = b.getBoundingClientRect(); const w = el.offsetWidth; const h = el.offsetHeight;
      const vw = window.innerWidth; const vh = window.innerHeight;
      let left = r.left;
      if (left + w > vw - 12) left = vw - w - 12;
      if (left < 12) left = 12;
      let top = r.bottom + 8;
      if (top + h > vh - 12) top = r.top - h - 8;
      if (top < 12) top = Math.max(12, Math.min(vh - h - 12, r.bottom + 8));
      calPos.value = { left: Math.round(left) + 'px', top: Math.round(top) + 'px' };
    }
    function openCal() {
      const all = props.rows || []; const n = all.length; if (!n) return;
      draftStart.value = clamp(startIdx.value, 0, n - 1);
      draftEnd.value = clamp(endIdx.value, draftStart.value, n - 1);
      pickAnchor.value = null; calHover.value = -1; hover.value = -1;
      calYM.value = all[draftEnd.value].date.slice(0, 7);
      calOpen.value = true;
      nextTick(() => {
        positionCal();
        const el = calEl.value; if (!el) return;
        const target = el.querySelector('.cald.sel:not(:disabled)') || el.querySelector('.cald.has:not(:disabled)') || el.querySelector('.cycle-cal-ok');
        if (target && target.focus) target.focus({ preventScroll: true });
      });
    }
    function closeCal(refocus) {
      if (!calOpen.value) return;
      calOpen.value = false; pickAnchor.value = null; calHover.value = -1;
      if (refocus) nextTick(() => { if (rangeBtn.value) rangeBtn.value.focus({ preventScroll: true }); });
    }
    function toggleCal() {
      if (calOpen.value) { closeCal(false); return; }
      openCal();
    }
    function calShift(dir) {
      const p = calYM.value.split('-'); if (p.length !== 2) return;
      const d = new Date(Number(p[0]), Number(p[1]) - 1 + dir, 1);
      calYM.value = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
      calHover.value = -1;
      nextTick(() => {
        positionCal();
        const el = calEl.value; if (!el) return;
        const t = el.querySelector('.cald.sel:not(:disabled)') || el.querySelector('.cald.has:not(:disabled)') || el.querySelector('.calnav:not(:disabled)') || el.querySelector('.cycle-cal-ok');
        if (t) t.focus({ preventScroll: true });
      });
    }
    function calPick(c) {
      if (!c || !c.has || c.idx < 0) return;
      if (pickAnchor.value == null) {
        pickAnchor.value = c.idx; draftStart.value = c.idx; draftEnd.value = c.idx; calHover.value = -1;
        return;
      }
      const a = pickAnchor.value;
      draftStart.value = Math.min(a, c.idx); draftEnd.value = Math.max(a, c.idx);
      pickAnchor.value = null; calHover.value = -1;
    }
    function calHoverDay(c) {
      if (pickAnchor.value != null && c && c.has && c.idx >= 0) calHover.value = c.idx;
    }
    function applyPreset(p) {
      const n = (props.rows || []).length; if (!n) return;
      draftStart.value = clamp(p.s, 0, n - 1);
      draftEnd.value = clamp(p.e, draftStart.value, n - 1);
      pickAnchor.value = null; calHover.value = -1; hover.value = -1;
      startIdx.value = draftStart.value; endIdx.value = draftEnd.value;
      closeCal(true);
    }
    function confirmCal() {
      const n = (props.rows || []).length; if (!n) { closeCal(false); return; }
      let s; let e;
      if (pickAnchor.value != null) {
        s = e = clamp(pickAnchor.value, 0, n - 1);
      } else {
        s = Math.min(draftStart.value, draftEnd.value); e = Math.max(draftStart.value, draftEnd.value);
      }
      s = clamp(s, 0, n - 1); e = clamp(e, s, n - 1);
      draftStart.value = s; draftEnd.value = e;
      startIdx.value = s; endIdx.value = e; hover.value = -1;
      closeCal(true);
    }
    function onDocKey(ev) {
      if (calOpen.value && ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeCal(true); }
    }
    function onDocDown(ev) {
      const st = stage.value;
      if (st && !st.contains(ev.target)) hover.value = -1;
      if (calOpen.value && calEl.value && !calEl.value.contains(ev.target) && !(rangeBtn.value && rangeBtn.value.contains(ev.target))) closeCal(false);
    }
    let ro = null;
    function measure() {
      const el = wrap.value;
      if (!el) return;
      const w = Math.round(el.clientWidth);
      if (w > 0) W.value = w;
    }
    function onWinResize() { measure(); if (calOpen.value) closeCal(false); }
    onMounted(() => {
      measure();
      if (typeof ResizeObserver !== 'undefined' && wrap.value) {
        ro = new ResizeObserver(measure);
        ro.observe(wrap.value);
      }
      window.addEventListener('resize', onWinResize);
      window.addEventListener('scroll', onLeave, true);
      document.addEventListener('pointerdown', onDocDown, true);
      document.addEventListener('keydown', onDocKey, true);
    });
    onBeforeUnmount(() => {
      if (ro) ro.disconnect();
      window.removeEventListener('resize', onWinResize);
      window.removeEventListener('scroll', onLeave, true);
      document.removeEventListener('pointerdown', onDocDown, true);
      document.removeEventListener('keydown', onDocKey, true);
    });
    watch(() => props.rows, () => {
      const n = (props.rows || []).length;
      startIdx.value = Math.max(0, n - WIN);
      endIdx.value = Math.max(0, n - 1);
      hover.value = -1;
      calOpen.value = false; pickAnchor.value = null; calHover.value = -1;
      draftStart.value = startIdx.value; draftEnd.value = endIdx.value;
    });
    return { wrap, stage, tip, rangeBtn, calEl, W, hover, tipPos, L, R, yTicks, phases, nowPhase, geom, xTicks, linePath, ariaLabel, fmtN, fmtL1, phaseColor, viewRows, startIdx, endIdx, rangeLabel, rangeTriggerText, calOpen, calYM, calPos, calTitle, canPrev, canNext, calCells, presets, activePreset, weekdays, toggleCal, closeCal, calShift, calPick, calHoverDay, applyPreset, confirmCal, onDown, onUp, onMove, onLeave, onKey };
  },
  template: document.getElementById('cycle-tpl').innerHTML,
};

/* ---------- 当日主线行业（取自复盘原文「主线 …」） ---------- */
const CSRC_NAMES = {
  C13: '农副食品加工业', C14: '食品制造业', C15: '酒、饮料和精制茶制造业',
  C18: '纺织服装、服饰业', C26: '化学原料和化学制品制造业', C30: '非金属矿物制品业',
  C33: '金属制品业', C34: '通用设备制造业', C35: '专用设备制造业', C36: '汽车制造业',
  C38: '电气机械和器材制造业', C39: '计算机、通信和其他电子设备制造业',
  D44: '电力、热力生产和供应业', F51: '批发业', I65: '软件和信息技术服务业', N78: '公共设施管理业',
};
function parseMainline(text) {
  const m = /主线\s*([^\n]+)/.exec(String(text || ''));
  if (!m) return [];
  const raw = m[1].trim();
  const items = [];
  const re = /([^()]+?)\((\d+)\s*只\)/g;
  let hit;
  while ((hit = re.exec(raw))) {
    let label = hit[1].replace(/^[、,，\s]+/, '').trim();
    if (!label || /^[?？—\-–]+$/.test(label)) continue;
    let code = '', name = label;
    const cm = label.match(/^([A-Z]\d{2})\s*(.*)$/);
    if (cm) { code = cm[1]; name = (cm[2] || '').replace(/[…\.]+$/, '').trim(); }
    if (code && CSRC_NAMES[code]) name = CSRC_NAMES[code];
    const count = parseInt(hit[2], 10);
    if (!name || !isFinite(count)) continue;
    items.push({ code, name, count });
  }
  items.sort((a, b) => b.count - a.count);
  const max = Math.max(1, ...items.map((x) => x.count));
  return items.slice(0, 3).map((x) => Object.assign({}, x, { w: Math.round(x.count / max * 100) }));
}

/* ---------- 根组件 ---------- */
createApp({
  components: { LineChart, CycleChart },
  setup() {
    const data = ref(null);
    const err = ref('');
    const date = ref('');
    const dateList = ref([]);
    const calOpen = ref(false);
    const calYM = ref('');
    const win = reactive({ gap: 5, etf: 60 });
    const chartStart = reactive({ gap: null, etf: null });
    const GAP_WIN_DEFAULT = 5;
    const efreq = ref('daily');
    const efreqGap = ref('daily');
    const sectors = ref(null);
    const navActive = ref('overview');
    const isDark = computed(() => themeMode.value === 'dark');
    const mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
    function onSchemeChange(e) {
      if (storedTheme()) return;
      themeMode.value = e.matches ? 'dark' : 'light';
      applyTheme(themeMode.value);
    }
    function toggleTheme() {
      themeMode.value = isDark.value ? 'light' : 'dark';
      try { localStorage.setItem(THEME_KEY, themeMode.value); } catch (e) {}
      applyTheme(themeMode.value);
    }
    const weekdays = ['一', '二', '三', '四', '五', '六', '日'];
    const freqOpts = ['daily', 'month', 'quarter'];
    const FREQ_LABEL = { daily: '日', month: '月', quarter: '季' };
    const ETF_BASIS = { daily: '较前一日', month: '较上月', quarter: '较上季' };
    const freqLabel = (f) => FREQ_LABEL[f] || f;

    async function grab(urls) {
      let last = null;
      for (const u of urls) {
        try {
          const r = await fetch(u, { cache: 'no-cache' });
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return await r.json();
        } catch (e) { last = e; }
      }
      throw last || new Error('no endpoint');
    }

    onMounted(async () => {
      try {
        const d = await grab(['/api/data', 'data/webdata.json']);
        data.value = d;
        dateList.value = (d && d.dates) || [];
        date.value = (d && d.asof) || '';
        const deep = new URLSearchParams(location.search).get('date');
        if (deep && (d.dates || []).includes(deep)) date.value = deep;
      } catch (e) {
        err.value = '数据加载失败：' + (e && e.message ? e.message : '网络异常');
      }
      try { sectors.value = await grab(['/api/sectors', 'data/sectors.json']); } catch (e) { sectors.value = null; }
      if (location.hash && data.value) {
        nextTick(() => {
          const el = document.getElementById(location.hash.slice(1));
          if (el) el.scrollIntoView({ behavior: 'instant', block: 'start' });
          onScroll();
        });
      }
    });

    function onScroll() {
      const items = navItems.value;
      if (!items.length) return;
      let cur = items[0].id;
      for (const n of items) {
        const el = document.getElementById(n.id);
        if (el && el.getBoundingClientRect().top <= 140) cur = n.id;
      }
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) cur = items[items.length - 1].id;
      navActive.value = cur;
    }
    function onKey(e) {
      if (e.key === 'Escape' && calOpen.value) calOpen.value = false;
    }
    onMounted(() => {
      window.addEventListener('scroll', onScroll, { passive: true });
      window.addEventListener('keydown', onKey);
      if (mq) {
        if (mq.addEventListener) mq.addEventListener('change', onSchemeChange);
        else if (mq.addListener) mq.addListener(onSchemeChange);
      }
    });
    onBeforeUnmount(() => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('keydown', onKey);
      if (mq) {
        if (mq.removeEventListener) mq.removeEventListener('change', onSchemeChange);
        else if (mq.removeListener) mq.removeListener(onSchemeChange);
      }
    });

    const charts = computed(() => (data.value && data.value.charts) || {});
    const cardText = computed(() => (data.value && data.value.cards && data.value.cards[date.value]) || '');
    const daySnap = computed(() => {
      const h = data.value && data.value.hist;
      return (h && h.byDate && h.byDate[date.value]) || null;
    });
    const isPast = computed(() => !!(data.value && date.value && data.value.asof && date.value !== data.value.asof));
    const isHist = computed(() => !!(isPast.value && daySnap.value));
    const overviewDate = computed(() => (isHist.value ? date.value : ((data.value && data.value.asof) || date.value)));
    const chartAsof = computed(() => {
      const a = charts.value && charts.value.asof;
      return (a && String(a).slice(0, 10)) || overviewDate.value;
    });
    const builtParts = computed(() => {
      const raw = data.value && data.value.built ? String(data.value.built).trim() : '';
      const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/);
      if (!m) return { full: raw || '—', short: raw || '—', title: raw ? '数据上次更新时间：' + raw : '数据上次更新时间暂缺' };
      return {
        full: m[1] + '-' + m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5],
        short: m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5],
        title: '数据上次更新时间：' + m[1] + '-' + m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5] + (m[6] ? ':' + m[6] : ''),
      };
    });
    const builtText = computed(() => builtParts.value.full);
    const builtShort = computed(() => builtParts.value.short);
    const builtTitle = computed(() => builtParts.value.title);
    const palette = computed(() => (isDark.value ? PALETTE_DARK : PALETTE_LIGHT));
    const pastNote = computed(() => {
      if (!isPast.value) return '';
      if (isHist.value) {
        return '历史快照：主要指数与市场宽度取 ' + date.value + ' 日卡口径；行业板块与资金图表为 ' + data.value.asof + ' 数据。';
      }
      return '历史复盘：当前仅复盘文字为 ' + date.value + '；主要指数、市场宽度、行业板块与资金图表均为最新交易日 ' + data.value.asof + ' 数据。';
    });

    /* 日历 */
    const calMonth = computed(() => {
      const base = calYM.value || (date.value || '').slice(0, 7) || (dateList.value[0] || '').slice(0, 7);
      return base;
    });
    const calTitle = computed(() => {
      const ym = calMonth.value;
      if (!/^\d{4}-\d{2}$/.test(ym)) return '';
      const p = ym.split('-');
      return p[0] + ' 年 ' + Number(p[1]) + ' 月';
    });
    const calCells = computed(() => {
      const has = new Set(dateList.value);
      const ym = calMonth.value;
      if (!/^\d{4}-\d{2}$/.test(ym)) return [];
      const parts = ym.split('-').map(Number);
      const y = parts[0], m = parts[1];
      const first = new Date(y, m - 1, 1);
      const lead = (first.getDay() + 6) % 7;
      const days = new Date(y, m, 0).getDate();
      const cells = [];
      for (let i = 0; i < lead; i++) cells.push({ key: 'b' + i, blank: true });
      for (let d = 1; d <= days; d++) {
        const iso = y + '-' + String(m).padStart(2, '0') + '-' + String(d).padStart(2, '0');
        cells.push({ key: iso, day: d, iso, has: has.has(iso), sel: iso === date.value });
      }
      return cells;
    });
    function calShift(n) {
      const parts = calMonth.value.split('-').map(Number);
      const d = new Date(parts[0], parts[1] - 1 + n, 1);
      calYM.value = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
    }
    function calToggle() {
      if (!calOpen.value) calYM.value = (date.value || '').slice(0, 7);
      calOpen.value = !calOpen.value;
    }
    function calPick(c) {
      if (!c || c.blank || !c.has) return;
      date.value = c.iso;
      calOpen.value = false;
    }
    function calClickAway() { calOpen.value = false; }

    watch(date, (d) => {
      if (!d) return;
      try {
        const u = new URL(location.href);
        if (data.value && d === data.value.asof) u.searchParams.delete('date');
        else u.searchParams.set('date', d);
        history.replaceState(null, '', u.pathname + u.search + u.hash);
      } catch (e) {}
    });

    /* 概览 */
    const tiles = computed(() => {
      const hs = daySnap.value;
      const t = isHist.value && hs.tiles && hs.tiles.length ? hs.tiles : ((data.value && data.value.tiles) || []);
      return t.map((x, i) => Object.assign({ kind: 'one', label: x.label || x.name || x.code || '' }, x));
    });
    const breadth = computed(() => (isHist.value && daySnap.value.breadth) || (data.value && data.value.breadth) || {});
    const dist = computed(() => {
      const b = breadth.value;
      const up = Number(b.up) || 0, dn = Number(b.down) || 0, fl = Number(b.flat) || 0;
      const tot = up + dn + fl;
      return {
        up, dn, fl, tot,
        upPct: tot ? up / tot * 100 : 0,
        dnPct: tot ? dn / tot * 100 : 0,
        flPct: tot ? fl / tot * 100 : 0,
      };
    });
    const distAria = computed(() => {
      if (!dist.value.tot) return '暂无涨跌分布数据';
      return '上涨 ' + dist.value.up + ' 家，占 ' + fmtN(dist.value.upPct, 1) + '%；下跌 ' + dist.value.dn + ' 家，占 ' + fmtN(dist.value.dnPct, 1) + '%；平盘 ' + dist.value.fl + ' 家。';
    });
    const temp = computed(() => {
      const d = dist.value;
      if (!d.tot) return null;
      return Math.round(d.up / d.tot * 100);
    });
    const tempWord = computed(() => {
      const t = temp.value;
      if (t == null) return '暂无读数';
      if (t >= 60) return '强势';
      if (t >= 45) return '中性偏强';
      if (t >= 30) return '中性偏弱';
      if (t >= 15) return '弱势';
      return '极弱';
    });
    const tempTone = computed(() => {
      const t = temp.value;
      if (t == null) return 'mid';
      return t >= 50 ? 'hot' : t >= 30 ? 'mid' : 'cold';
    });
    const tempCaption = computed(() => {
      if (isHist.value) return '历史快照 · 上涨家数占比';
      if (isPast.value) return '最新交易日 · 上涨家数占比';
      return '上涨家数占比';
    });
    const tempFill = computed(() => (temp.value == null ? 0 : clamp(temp.value, 0, 100)) + '%');

    /* 涨停结构：前一日（上一交易日快照）对比 */
    const limitCompare = computed(() => {
      const b = breadth.value || {};
      const hist = (data.value && data.value.hist && data.value.hist.byDate) || {};
      const prevDay = b.prev_day || '';
      const prevB = (prevDay && hist[prevDay] && hist[prevDay].breadth) || null;
      const num = (v) => (v === null || v === undefined || v === '' || !isFinite(Number(v)) ? null : Number(v));
      const prevOf = (k) => (prevB ? num(prevB[k]) : null);
      const delta = (curRaw, prevRaw, digits, unit) => {
        const c = num(curRaw), p = num(prevRaw);
        const f = (v) => fmtN(v, digits) + unit;
        const span = prevDay ? '（' + prevDay + '）' : '';
        if (p == null) return { text: '—', cls: '', title: '前一日数据暂缺' };
        if (c == null) return { text: '—', cls: '', title: '前一日' + span + '：' + f(p) };
        const pow = Math.pow(10, digits);
        const d = Math.round(c * pow - p * pow) / pow;
        const zero = Math.abs(d) < 1e-9;
        const txt = zero ? '持平' : (d > 0 ? '+' : '-') + fmtN(Math.abs(d), digits) + unit;
        return {
          text: txt,
          cls: zero ? '' : (d > 0 ? 'up' : 'down'),
          title: '前一日' + span + '：' + f(p) + ' → 今日 ' + f(c) + (zero ? '，持平' : '，较前日 ' + txt),
        };
      };
      const prevLu = prevOf('lu'), prevLd = prevOf('ld');
      const prevTitle = (name, val) => (prevB && val != null
        ? '前一日' + (prevDay ? '（' + prevDay + '）' : '') + '：' + name + ' ' + fmtN(val, 0) + ' 家'
        : name + '前一日数据暂缺');
      return {
        prevDay,
        prevLuText: prevLu == null ? '—' : fmtN(prevLu, 0),
        prevLdText: prevLd == null ? '—' : fmtN(prevLd, 0),
        prevLuTitle: prevTitle('涨停', prevLu),
        prevLdTitle: prevTitle('跌停', prevLd),
        broken: delta(b.broken, prevOf('broken'), 0, ''),
        promote: delta(b.promote, prevOf('promote'), 2, ''),
        amount: delta(b.amount_yi, prevOf('amount_yi'), 0, ' 亿'),
      };
    });

    /* 涨跌分布：较前一日变化（家数 / 个股中位 / 均值） */
    const distCompare = computed(() => {
      const b = breadth.value || {};
      const hist = (data.value && data.value.hist && data.value.hist.byDate) || {};
      const prevDay = b.prev_day || '';
      const prevB = (prevDay && hist[prevDay] && hist[prevDay].breadth) || null;
      const num = (v) => (v === null || v === undefined || v === '' || !isFinite(Number(v)) ? null : Number(v));
      const prevOf = (k) => (prevB ? num(prevB[k]) : null);
      const span = prevDay ? '（' + prevDay + '）' : '';
      const mk = (curRaw, prevRaw, digits, unit) => {
        const c = num(curRaw), p = num(prevRaw);
        const f = (v) => fmtN(v, digits) + unit;
        if (p == null) return { text: '—', cls: '', title: '前一日数据暂缺' };
        if (c == null) return { text: '—', cls: '', title: '前一日' + span + '：' + f(p) };
        const pow = Math.pow(10, digits);
        const d = Math.round(c * pow - p * pow) / pow;
        const zero = Math.abs(d) < 1e-9;
        return {
          text: zero ? '持平' : (d > 0 ? '+' : '-') + fmtN(Math.abs(d), digits) + unit,
          cls: zero ? '' : (d > 0 ? 'up' : 'down'),
        };
      };
      const up = mk(b.up, prevOf('up'), 0, '');
      const down = mk(b.down, prevOf('down'), 0, '');
      const flat = mk(b.flat, prevOf('flat'), 0, '');
      const median = mk(b.median, prevOf('median'), 2, ' pp');
      const mean = mk(b.mean, prevOf('mean'), 2, ' pp');
      const tot = (num(b.up) || 0) + (num(b.down) || 0) + (num(b.flat) || 0);
      const ptot = prevB ? ((num(prevB.up) || 0) + (num(prevB.down) || 0) + (num(prevB.flat) || 0)) : 0;
      for (const [k, name, o] of [['up', '上涨', up], ['down', '下跌', down], ['flat', '平盘', flat]]) {
        const pv = prevOf(k), cv = num(b[k]);
        let t = '前一日' + span + '：' + (prevB && pv != null ? name + ' ' + fmtN(pv, 0) + ' 家' : name + ' —');
        if (prevB && pv != null && cv != null) {
          t += ' → 今日 ' + name + ' ' + fmtN(cv, 0) + ' 家';
          if (ptot && tot) {
            const pPct = Math.round(pv / ptot * 1000) / 10;
            const cPct = Math.round(cv / tot * 1000) / 10;
            const pp = Math.round((cPct - pPct) * 10) / 10;
            t += '；占比 ' + fmtN(pPct, 1) + '% → ' + fmtN(cPct, 1) + '%（' + (pp > 0 ? '+' : '') + fmtN(pp, 1) + ' pp）';
          }
          t += o.text === '持平' ? '，持平' : '，较前日 ' + o.text + ' 家';
        }
        o.title = t;
      }
      for (const [k, name, o] of [['median', '个股中位', median], ['mean', '均值', mean]]) {
        const pv = prevOf(k), cv = num(b[k]);
        let t = '前一日' + span + '：' + (prevB && pv != null ? name + ' ' + fmtPct(pv) : name + ' —');
        if (prevB && pv != null && cv != null) {
          t += ' → 今日 ' + fmtPct(cv) + (o.text === '持平' ? '，持平' : '，较前日 ' + o.text);
        }
        o.title = t;
      }
      return { up, down, flat, median, mean };
    });

    /* 情绪周期：L1 情绪分（日卡读数）+ 周期位置（按 daily.py 同口径，用历史宽度逐日复算） */
    const cycleSeries = computed(() => {
      const hist = (data.value && data.value.hist && data.value.hist.byDate) || {};
      const cards = (data.value && data.value.cards) || {};
      const allDates = Object.keys(hist).sort();
      const l1Keys = Object.keys(cards).sort();
      const l1By = {};
      for (const d of l1Keys) {
        const m = String(cards[d] || '').match(/L1\s+([\d.]+)/);
        if (m) l1By[d] = Number(m[1]);
      }
      const prevL1 = (d) => {
        let i = l1Keys.indexOf(d);
        while (i > 0) { i--; if (l1By[l1Keys[i]] != null) return l1By[l1Keys[i]]; }
        return null;
      };
      const cyc = {};
      for (let i = 0; i < allDates.length; i++) cyc[allDates[i]] = cycleAt(allDates, hist, i);
      const sel = date.value || '';
      const win = ((data.value && data.value.dates) || []).filter((d) => (!sel || d <= sel) && hist[d]);
      win.sort();
      return win.map((d) => {
        const c = cyc[d] || {};
        const l1 = l1By[d] == null ? null : l1By[d];
        const p = prevL1(d);
        return {
          date: d, l1, delta: l1 != null && p != null ? Math.round((l1 - p) * 10) / 10 : null,
          phase: c.phase || '', day: c.day || 0, origin: c.origin || '',
          maxBoard: c.maxBoard, lu: c.lu, promote: c.promote,
        };
      });
    });
    const cycleMeta = computed(() => {
      const n = cycleSeries.value.length;
      return n ? 'L1 情绪分与周期位置 · 共 ' + n + ' 个交易日' : 'L1 情绪分与周期位置';
    });
    const cycleNow = computed(() => { const r = cycleSeries.value; return r.length ? r[r.length - 1] : null; });
    const cycleDeltaText = computed(() => {
      const r = cycleNow.value;
      if (!r || r.delta == null) return '';
      return '（' + (r.delta === 0 ? '0' : (r.delta > 0 ? '+' : '') + fmtN(r.delta, 1)) + '）';
    });
    const cycleL1Tip = L1_TIP_HEAD + L1_TIP_TAIL;
    const cycleCycleTip = CYCLE_TIP_HEAD + CYCLE_TIP_TAIL;

    /* 资金面 */
    const etfSeries = computed(() => {
      const e = charts.value.etf && charts.value.etf[efreq.value];
      if (!e) return [];
      const groups = Array.isArray(e.groups) ? e.groups : [];
      return groups.map((g, i) => ({ name: g.name || g.key || ('系列 ' + (i + 1)), vals: g.vals || [], color: palette.value[i % palette.value.length] }));
    });
    const etfDates = computed(() => {
      const e = charts.value.etf && charts.value.etf[efreq.value];
      return (e && e.dates) || [];
    });
    const etfLegend = computed(() => periodChangeOf(etfSeries.value));
    const etfBasisLabel = computed(() => ETF_BASIS[efreq.value] || '较上一期');
    const etfTotal = computed(() => {
      const e = charts.value.etf && charts.value.etf.daily;
      const groups = (e && Array.isArray(e.groups)) ? e.groups : [];
      const lastOf = (arr) => (arr || []).filter((v) => v != null).pop() || 0;
      return groups.reduce((a, g) => a + lastOf(g.vals), 0);
    });
    const gapSeries = computed(() => {
      const g = charts.value.gap && charts.value.gap[efreqGap.value];
      return g ? [{ name: '护盘裂口', vals: g.vals || [], color: palette.value[0] }] : [];
    });
    const gapDates = computed(() => {
      const g = charts.value.gap && charts.value.gap[efreqGap.value];
      return (g && g.dates) || [];
    });
    const gapLast = computed(() => {
      const g = charts.value.gap && charts.value.gap.daily;
      if (!g || !g.vals || !g.vals.length) return null;
      return g.vals[g.vals.length - 1];
    });
    const etfAsof = computed(() => {
      const e = charts.value.etf && charts.value.etf.daily;
      const d = (e && e.dates) || [];
      return d.length ? d[d.length - 1] : chartAsof.value;
    });
    const gapAsof = computed(() => {
      const d = gapDates.value;
      return d.length ? d[d.length - 1] : chartAsof.value;
    });
    const etfTip = computed(() => '四宽基（沪深300 / 上证50 / 中证500 / 中证1000）场内 ETF 规模合计。曲线为各宽基' + etfBasisLabel.value + '的涨跌幅：日频较前一交易日，月频较上月，季频较上季；规模按基金季报净资产、用对应指数涨跌推算到每日。数据截至 ' + etfAsof.value + '。');
    const gapTip = computed(() => '沪深300 当日涨跌 % 减去全市场个股涨跌中位数（pp）。为正说明指数被权重股托住、个股更弱；为负说明个股强于指数。数值越大，护盘痕迹越重。图表序列最新可得日期为 ' + gapAsof.value + '；当日复盘文字中的裂口读数以正文为准。');
    watch(efreq, (f) => { win.etf = etfDefaultWin(f); chartStart.etf = null; });
    watch(efreqGap, () => { win.gap = GAP_WIN_DEFAULT; chartStart.gap = null; });
    function etfDefaultWin(f) { return f === 'daily' ? 60 : f === 'month' ? 24 : 12; }
    function resetChart(k) {
      if (k === 'gap') { win.gap = GAP_WIN_DEFAULT; chartStart.gap = null; }
      else { win.etf = etfDefaultWin(efreq.value); chartStart.etf = null; }
    }
    /* 护盘裂口默认 5 个时段；拖动平移、滚轮/按钮缩放、双击回最新 */
    function zoom(k, dir) {
      const total = k === 'gap' ? gapDates.value.length : etfDates.value.length;
      if (!total) return;
      const min = k === 'gap' ? 2 : 6;
      const max = Math.max(min, Math.min(120, total));
      const cur = clamp(Math.round(win[k]), min, max);
      let next;
      if (k === 'gap') {
        next = dir === 'in'
          ? (cur <= 8 ? cur - 1 : Math.max(cur - 2, Math.round(cur * 0.8)))
          : (cur < 8 ? cur + 1 : Math.max(cur + 2, Math.round(cur * 1.25)));
      } else {
        next = cur + (dir === 'in' ? -12 : 12);
      }
      next = clamp(next, min, max);
      if (next === cur) return;
      const s = chartStart[k] == null ? Math.max(0, total - cur) : clamp(Math.round(chartStart[k]), 0, Math.max(0, total - cur));
      const atLatest = chartStart[k] == null || s >= total - cur;
      win[k] = next;
      if (atLatest) { chartStart[k] = null; return; }
      const anchor = s + (cur - 1) / 2;
      let ns = Math.round(anchor - (next - 1) / 2);
      ns = clamp(ns, 0, Math.max(0, total - next));
      chartStart[k] = ns >= total - next ? null : ns;
    }
    function rangeText(ds, winVal, startVal, unit) {
      const n = ds.length;
      if (!n) return '';
      const k = clamp(Math.round(winVal), 1, n);
      const maxStart = Math.max(0, n - k);
      const s = startVal == null ? maxStart : clamp(Math.round(startVal), 0, maxStart);
      const a = ds[s], b = ds[s + k - 1];
      const span = a && b ? (a.slice(0, 4) === b.slice(0, 4) ? a.slice(5) + ' 至 ' + b.slice(5) : a + ' 至 ' + b) : '';
      return '显示 ' + span + ' · 共 ' + k + ' ' + unit;
    }
    const gapRangeLabel = computed(() => rangeText(gapDates.value, win.gap, chartStart.gap, { daily: '个交易日', month: '个月', quarter: '个季度' }[efreqGap.value] || '个时段'));
    const etfRangeLabel = computed(() => rangeText(etfDates.value, win.etf, chartStart.etf, { daily: '个交易日', month: '个月', quarter: '个季度' }[efreq.value] || '个时段'));

    /* 行业板块 */
    const sectorsData = computed(() => {
      const x = sectors.value;
      if (!x || !Array.isArray(x.top) || !Array.isArray(x.bottom)) return null;
      const top = x.top.map((it) => Object.assign({}, it));
      const bot = x.bottom.map((it) => Object.assign({}, it));
      const maxAbs = Math.max(1, top.concat(bot).map((it) => Math.abs(Number(it.chg) || 0)).reduce((a, b) => Math.max(a, b), 0));
      for (const it of top) it.w = Math.abs(Number(it.chg) || 0) / maxAbs * 100;
      for (const it of bot) it.w = Math.abs(Number(it.chg) || 0) / maxAbs * 100;
      return Object.assign({}, x, { top, bot });
    });

    /* 当日主线行业：从所选交易日的复盘原文解析；涨停股名单来自 webdata.sectorStocks（按行业代码关联），缺标签时为空 */
    const mainline = computed(() => {
      const items = parseMainline(cardText.value);
      if (!items.length) return items;
      const pool = (data.value && data.value.sectorStocks && data.value.sectorStocks[date.value]) || {};
      return items.map((it) => Object.assign({}, it, { stocks: it.code && Array.isArray(pool[it.code]) ? pool[it.code] : [] }));
    });
    const mainlineMeta = computed(() => date.value + ' · 按涨停股所属行业统计');

    /* 当日主线题材：按同花顺涨停原因标签归并（webdata.themes；构建见 tools/build_themes.py）。
       鼠标悬停预览、点击锁定、滚轮滚动排行/名单；无 themes 数据时回退到上面的行业卡片。 */
    const themeDay = computed(() => (data.value && data.value.themes && data.value.themes[date.value]) || null);
    const themeList = computed(() => (themeDay.value && Array.isArray(themeDay.value.themes)) ? themeDay.value.themes : []);
    const themeIdx = ref(0);
    const themePinned = ref(0);
    const themeRail = ref(null);
    const themeStockBox = ref(null);
    const themeActive = computed(() => themeList.value[themeIdx.value] || null);
    const themeMax = computed(() => Math.max(1, ...themeList.value.map((t) => Number(t.count) || 0)));
    const themeMeta = computed(() => date.value + ' · 按同花顺涨停原因标签统计');
    const themeCountText = computed(() => {
      const d = themeDay.value;
      const shown = themeList.value.length;
      const total = Math.max(shown, Number(d && d.themeCount) || shown);
      return total > shown ? '共 ' + total + ' 个题材 · 展示前 ' + shown + ' 个' : '共 ' + total + ' 个题材';
    });
    const themePct = (n) => Math.max(4, Math.round((Number(n) || 0) / themeMax.value * 100)) + '%';
    function themeScrollRow() {
      const box = themeRail.value;
      if (!box) return;
      const row = box.querySelector('.theme-row.on');
      if (!row) return;
      const rb = row.getBoundingClientRect(), cb = box.getBoundingClientRect();
      if (rb.top < cb.top) box.scrollTop -= (cb.top - rb.top) + 8;
      else if (rb.bottom > cb.bottom) box.scrollTop += (rb.bottom - cb.bottom) + 8;
    }
    function themeHover(i) {
      if (i >= 0 && i < themeList.value.length) themeIdx.value = i;
    }
    function themePick(i) {
      if (i < 0 || i >= themeList.value.length) return;
      themeIdx.value = i;
      themePinned.value = i;
    }
    function themeLeave() {
      themeIdx.value = Math.min(themePinned.value, Math.max(0, themeList.value.length - 1));
    }
    function themeStep(d) {
      const n = themeList.value.length;
      if (!n) return;
      const next = (themeIdx.value + d + n) % n;
      themeIdx.value = next;
      themePinned.value = next;
      nextTick(() => {
        themeScrollRow();
        const box = themeStockBox.value; if (box) box.scrollTop = 0;
        const rail = themeRail.value;
        if (rail && rail.contains(document.activeElement)) {
          const row = rail.querySelector('.theme-row.on');
          if (row && row !== document.activeElement) row.focus({ preventScroll: true });
        }
      });
    }
    watch(date, () => {
      themeIdx.value = 0; themePinned.value = 0;
      nextTick(() => { const box = themeStockBox.value; if (box) box.scrollTop = 0; });
    });
    watch(themeList, () => {
      themeIdx.value = 0; themePinned.value = 0;
      nextTick(() => { const box = themeStockBox.value; if (box) box.scrollTop = 0; });
    });
    watch(themeIdx, () => {
      nextTick(() => { const box = themeStockBox.value; if (box) box.scrollTop = 0; });
    });

    /* 复盘正文分段 */
    const docSects = computed(() => {
      const out = [];
      let cur = { title: '', lines: [] };
      for (const l of renderDoc(cardText.value)) {
        if (l.type === 'h') { out.push(cur); cur = { title: l.parts.map((p) => p.t).join(''), lines: [] }; }
        else cur.lines.push(l);
      }
      out.push(cur);
      return out
        .filter((x) => x.title || x.lines.some((l) => l.type !== 'gap'))
        .map((x) => {
          let a = 0, b = x.lines.length;
          while (a < b && x.lines[a].type === 'gap') a++;
          while (b > a && x.lines[b - 1].type === 'gap') b--;
          const lines = x.lines.slice(a, b);
          return {
            title: /^【.*】$/.test(x.title) ? '' : x.title,
            lines,
            text: lines.map((l) => l.body || '').join('').replace(/[\s\u3000]/g, ''),
          };
        });
    });
    const isStockBlock = (x) => x.lines.some((l) => l.type !== 'gap' && isStockHeadLine(l.body));
    const isWatchNoteSec = (x) => /观察名单/.test(x.title)
      && !/结局|结果|回顾/.test(x.title)
      && x.lines.filter((l) => l.type !== 'gap').length <= 2
      && !/购买建议|回测|降级|规则/.test(x.title + x.text);
    const watchSects = computed(() => docSects.value.filter((x) =>
      (/观察名单/.test(x.title) && (/结局|结果|回顾/.test(x.title) || isStockBlock(x))) || isWatchNoteSec(x)));
    const acctSect = computed(() => docSects.value.find((x) => /模拟账户|模拟仓|模拟盘/.test(x.title)) || null);
    const notesSects = computed(() => docSects.value.filter((x) => /口径与局限|口径说明|口径与边界/.test(x.title)));
    const bodySects = computed(() => docSects.value
      .filter((x) => x.title
        && !watchSects.value.includes(x)
        && !/模拟账户|模拟仓|模拟盘/.test(x.title)
        && !/口径与局限|口径说明|口径与边界/.test(x.title)
        && (x.text || '').length > 3)
      .map((x) => Object.assign({}, x, { isMetrics: /实际发生|发生了什么|盘面数据/.test(x.title) })));

    const hero = computed(() => parseIntro(cardText.value));
    const latestIntro = computed(() => parseIntro((data.value && data.value.cards && data.value.cards[data.value.asof]) || ''));
    const fundSummary = computed(() => latestIntro.value.fundSummary);
    const etfMoves = computed(() => latestIntro.value.etfMoves);
    const watchView = computed(() => buildWatch(watchSects.value));
    const reportNotes = computed(() => {
      const out = [];
      for (const s of notesSects.value) {
        for (const l of s.lines) {
          if (l.type === 'gap' || !l.body) continue;
          if (/^不构成投资建议[。.]?$/.test(l.body)) continue;
          out.push(l);
        }
      }
      return out;
    });
    const acctView = computed(() => {
      const sec = acctSect.value;
      if (!sec) return null;
      const pm = sec.title.match(/^(.*?)（([\s\S]*)）\s*$/);
      return {
        main: pm ? pm[1].trim() : sec.title,
        sub: pm ? pm[2].trim() : '',
        lines: sec.lines.filter((l) => l.type !== 'gap'),
      };
    });

    function metricSegs(l) {
      const raw = l.body || '';
      if (raw.indexOf('｜') < 0) return [{ parts: l.parts }];
      return splitTop(raw, '｜').map((t) => ({ parts: colorParts(t) }));
    }

    const generalNotes = [
      '数据来源：腾讯行情快照（收盘）；涨停 / 跌停 / 炸板 / 连板梯队取同花顺口径。每个交易日 15:30 收盘后生成，页面顶部显示数据上次更新时间，不含实时行情。',
      '市场温度 = 上涨家数 ÷（上涨 + 下跌 + 平盘）× 100，只作读数，不作买卖信号。',
      '行业板块来自腾讯行业分类当日收盘（当前 124 个行业）；历史交易日不可回溯，查看历史复盘时板块与资金图表仍为最新交易日数据。',
      '护盘裂口 = 沪深300 涨跌幅 − 全市场个股涨跌幅中位数（pp）；数值越大，权重护盘越明显。',
      '复盘文字由当日收盘数据自动生成，含判定、纪律与历史回填；回填命中率按档位设 10 日样本门槛。',
      '页面仅作复盘辅助，不构成投资建议；市场有风险，决策需独立判断。',
    ];

    const navItems = computed(() => {
      const items = [
        { id: 'overview', label: '概览' },
        { id: 'sectors', label: '板块' },
        { id: 'funds', label: '资金' },
        { id: 'review', label: '复盘' },
      ];
      if (watchView.value.length) items.push({ id: 'watch', label: '观察' });
      items.push({ id: 'notes', label: '说明' });
      return items;
    });

    function goTo(id, ev) {
      if (ev && ev.preventDefault) ev.preventDefault();
      navActive.value = id;
      calOpen.value = false;
      const el = document.getElementById(id);
      if (el) {
        const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
      }
      try {
        const u = new URL(location.href);
        u.hash = id;
        history.replaceState(null, '', u.pathname + u.search + u.hash);
      } catch (e) {}
    }

    const doReload = () => location.reload();
    const briefText = computed(() => {
      const b = breadth.value;
      const L = [];
      L.push('# 盘后早报 · ' + (date.value || ''));
      L.push('');
      if (isPast.value) { L.push('> ' + pastNote.value); L.push(''); }
      for (const t of tiles.value) {
        L.push('- ' + (t.label || t.name) + '：' + (t.price == null ? '无数据' : fmtN(t.price)) + '（' + (t.chg == null ? '无数据' : fmtPct(t.chg)) + '）');
      }
      L.push('');
      L.push('- 涨 / 跌 / 平：' + (b.up == null ? '—' : b.up) + ' / ' + (b.down == null ? '—' : b.down) + ' / ' + (b.flat == null ? '—' : b.flat) + '，个股中位 ' + fmtPct(b.median) + '，均值 ' + fmtPct(b.mean));
      L.push('- 涨停 / 跌停 / 炸板：' + (b.lu == null ? '—' : b.lu) + ' / ' + (b.ld == null ? '—' : b.ld) + ' / ' + (b.broken == null ? '—' : b.broken) + '，晋级率 ' + fmtN(b.promote, 2) + '，最高 ' + (b.max_board == null ? '—' : b.max_board + ' 板'));
      L.push('- 两市成交：' + (b.amount_yi == null ? '—' : fmtN(b.amount_yi, 0) + ' 亿') + '；护盘裂口（图表截至 ' + gapAsof.value + '）' + (gapLast.value == null ? '—' : fmtN(gapLast.value, 2) + 'pp'));
      L.push('- 市场温度：' + (temp.value == null ? '—' : temp.value + ' / 100（' + tempWord.value + '）'));
      L.push('');
      L.push('## 复盘');
      L.push(cardText.value);
      return L.join('\n');
    });
    const exportBrief = () => {
      const blob = new Blob([briefText.value], { type: 'text/markdown;charset=utf-8' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = '早报_' + (date.value || '') + '.md';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    };

    const etfChartLabel = computed(() => '国家队 ETF 持仓走势折线图，' + freqLabel(efreq.value) + '频，各宽基' + etfBasisLabel.value + '的涨跌幅。可拖动平移、滚轮缩放、双击回到最新。');
    const gapChartLabel = computed(() => '护盘裂口走势折线图，' + freqLabel(efreqGap.value) + '频，单位百分点；默认显示最近 5 个时段。可拖动平移、滚轮缩放、双击回到最新。');

    return {
      data, err, date, dateList, calOpen, calYM, calTitle, calCells, calShift, calToggle, calPick, calClickAway, weekdays,
      isDark, toggleTheme, builtText, builtShort, builtTitle,
      fmtN, fmtPct, cls,
      hero, latestIntro, fundSummary, etfMoves, bodySects, watchView, acctView, reportNotes, generalNotes,
      tiles, breadth, dist, distAria, temp, tempWord, tempTone, tempCaption, tempFill, limitCompare, distCompare, cycleSeries, cycleMeta, cycleNow, cycleDeltaText, cycleL1Tip, cycleCycleTip, phaseColor,
      overviewDate, chartAsof, isPast, isHist, pastNote,
      efreq, efreqGap, freqOpts, freqLabel, win, chartStart, zoom, resetChart, gapRangeLabel, etfRangeLabel, etfSeries, etfDates, etfLegend, etfBasisLabel, etfTotal, gapSeries, gapDates, gapLast, etfAsof, gapAsof, etfTip, gapTip, etfChartLabel, gapChartLabel,
      sectorsData, navItems, navActive, goTo, doReload, exportBrief, metricSegs, mainline, mainlineMeta,
      themeDay, themeList, themeIdx, themePinned, themeRail, themeStockBox, themeActive, themeMax, themeMeta, themeCountText, themePct, themeHover, themePick, themeLeave, themeStep,
    };
  },
  template: document.getElementById('review-tpl').innerHTML,
}).mount('#app');

/* ⓘ 说明气泡：挂到 body 的单一浮层 */
(function () {
  const box = document.createElement('div');
  box.className = 'gtip';
  document.body.appendChild(box);
  let anchor = null;
  function place(el) {
    anchor = el;
    const text = el.getAttribute('data-tip') || '';
    if (!text) return;
    box.textContent = text;
    box.classList.add('measuring');
    const r = el.getBoundingClientRect();
    const w = box.offsetWidth, h = box.offsetHeight;
    const vw = window.innerWidth, vh = window.innerHeight;
    let left = r.left + r.width / 2 - w / 2;
    left = Math.max(10, Math.min(left, vw - w - 10));
    let top = r.bottom + 8;
    if (top + h > vh - 8) top = Math.max(8, r.top - h - 8);
    box.style.left = left + 'px';
    box.style.top = top + 'px';
    box.classList.remove('measuring');
    box.classList.add('on');
  }
  function hide() { box.classList.remove('on'); anchor = null; }
  function keepOnScroll() {
    if (anchor && document.activeElement === anchor) place(anchor);
    else hide();
  }
  const show = (e) => {
    const t = e.target;
    const el = t && t.closest ? t.closest('.info') : null;
    if (el) place(el);
    else if (e.type === 'click' || e.type === 'touchstart') hide();
  };
  const leave = (e) => {
    const t = e.target;
    const el = t && t.closest ? t.closest('.info') : null;
    if (el) hide();
  };
  ['mouseover', 'focusin', 'focus', 'touchstart', 'click'].forEach((ev) => document.addEventListener(ev, show, true));
  ['mouseout', 'focusout'].forEach((ev) => document.addEventListener(ev, leave, true));
  window.addEventListener('scroll', keepOnScroll, true);
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); });
})();
