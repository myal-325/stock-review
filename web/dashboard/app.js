/* 盘后看板 · Vue 3（无构建，直接跑） */
const { createApp, ref, reactive, computed, onMounted, watch, nextTick } = Vue;

const PALETTE = ['#2563eb', '#d13a30', '#0d8a4f', '#7c3aed', '#b45309', '#0891b2'];
const fmtN = (v, d = 2) =>
  v === null || v === undefined || Number.isNaN(v) ? '—'
    : Number(v).toLocaleString('zh-CN', { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtPct = (v) => (v === null || v === undefined ? '—' : (v > 0 ? '+' : '') + fmtN(v, 2) + '%');
const cls = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : '');

/* ---------- 迷你折线图 ---------- */
const LineChart = {
  props: { dates: Array, series: Array, win: { type: Number, default: 5 }, mode: { type: String, default: 'pct' }, height: { type: Number, default: 240 } },
  setup(props) {
    const W = 760, L = 64, R = 34, T = 12, B = 26;
    const H = computed(() => props.height);
    const tip = ref(null);

    const view = computed(() => {
      const n = props.dates.length;
      if (!n) return null;
      const k = Math.max(3, Math.min(props.win || 5, n));
      const start = Math.max(0, n - k);
      const idx = [];
      for (let i = start; i < n; i++) idx.push(i);
      const xs = idx.map((_, j) => L + (idx.length > 1 ? (j / (idx.length - 1)) * (W - L - R) : 0));
      const ser = props.series.map((s, si) => {
        const raw = idx.map((i) => (s.vals[i] == null ? null : Number(s.vals[i])));
        const base = props.mode === 'pct' ? raw.find((v) => v != null && v > 1e-9) : null;
        const yv = raw.map((v) => (v == null ? null : props.mode === 'pct' ? (v / base - 1) * 100 : v));
        return { name: s.name, color: s.color || PALETTE[si % PALETTE.length], vals: yv, last: yv[yv.length - 1], raw, ok: base != null || props.mode !== 'pct' };
      }).filter((s) => s.ok && s.vals.filter((v) => v != null).length >= 2);
      const all = ser.flatMap((s) => s.vals).filter((v) => v != null);
      let lo = Math.min(...all), hi = Math.max(...all);
      if (!isFinite(lo) || !isFinite(hi)) { lo = -1; hi = 1; }
      if (hi - lo < 1e-9) { hi += 0.5; lo -= 0.5; }
      const pad = (hi - lo) * 0.12; lo -= pad; hi += pad;
      const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H.value - T - B);
      const yticks = [];
      for (let i = 0; i < 5; i++) {
        const v = lo + ((hi - lo) * i) / 4;
        yticks.push({ v, y: y(v) });
      }
      const xt = [];
      const step = Math.max(1, Math.round((idx.length - 1) / 4));
      for (let j = 0; j < idx.length; j += step) xt.push({ x: xs[j], label: (props.dates[idx[j]] || '').slice(5) });
      if (xt.length && xt[xt.length - 1].x < xs[xs.length - 1] - 2) {
        xt.push({ x: xs[xs.length - 1], label: (props.dates[idx[idx.length - 1]] || '').slice(5) });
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
      const area = paths[0]
        ? paths[0] + ` L${xs[xs.length - 1].toFixed(1)} ${y(Math.max(lo, Math.min(hi, 0))).toFixed(1)} L${xs[0].toFixed(1)} ${y(Math.max(lo, Math.min(hi, 0))).toFixed(1)} Z`
        : '';
      return { xs, ser, y, yticks, xt, paths, area, lo, hi, k };
    });

    const hover = ref(-1);
    function onMove(ev) {
      const svg = ev.currentTarget;
      const r = svg.getBoundingClientRect();
      const v = view.value;
      if (!v) return;
      const px = ((ev.clientX - r.left) / r.width) * W;
      let best = 0, dist = 1e9;
      v.xs.forEach((x, j) => { const d = Math.abs(x - px); if (d < dist) { dist = d; best = j; } });
      hover.value = best;
      const el = tip.value;
      if (el) {
        el.style.left = ev.clientX + 12 + 'px';
        el.style.top = ev.clientY + 14 + 'px';
      }
    }
    return { W, L, R, T, B, H, view, hover, onMove, tip, fmtPct, fmtN };
  },
  template: `
  <div class="cw">
    <svg :viewBox="'0 0 '+W+' '+H" @mousemove="onMove" @mouseleave="hover=-1" preserveAspectRatio="none">
      <g>
        <line v-for="(t,i) in (view?view.yticks:[])" :key="'g'+i" :x1="L" :x2="W-R" :y1="t.y" :y2="t.y"
              stroke="#eceef2" stroke-width="1"/>
        <text v-for="(t,i) in (view?view.yticks:[])" :key="'y'+i" :x="L-8" :y="t.y+4" text-anchor="end"
              fill="#838a94" font-size="10.5">{{ fmtN(t.v,1) }}{{ mode==='pct'?'%':'' }}</text>
        <text v-for="(t,i) in (view?view.xt:[])" :key="'x'+i" :x="t.x" :y="H-8" text-anchor="middle"
              fill="#838a94" font-size="10.5">{{ t.label }}</text>
        <path v-if="view&&view.ser.length===1" :d="view.area" fill="rgba(209,58,48,.10)" stroke="none"/>
        <path v-for="(p,i) in (view?view.paths:[])" :key="'p'+i" :d="p" fill="none"
              :stroke="view.ser[i].color" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>
        <circle v-if="hover>=0&&view" :cx="view.xs[hover]" cy="T" :r="1" />
        <line v-if="hover>=0&&view" :x1="view.xs[hover]" :x2="view.xs[hover]" :y1="T" :y2="H-B"
              stroke="#c8ccd2" stroke-dasharray="3 3"/>
        <circle v-for="(s,i) in (hover>=0&&view?view.ser:[])" :key="'h'+i" v-show="s.vals[hover]!=null"
                :cx="view.xs[hover]" :cy="view.y(s.vals[hover])" r="3" :fill="s.color"/>
      </g>
    </svg>
    <Teleport to="body"><div class="tip" :class="{on:hover>=0&&view}" ref="tip">
      <template v-if="hover>=0&&view">
        <div style="color:#c9ced6;margin-bottom:3px">{{ dates[dates.length-view.k+hover] }}</div>
        <div v-for="(s,i) in view.ser" :key="'t'+i">
          <i :style="{background:s.color}"></i>{{ s.name }} {{ s.vals[hover]==null?'—':fmtN(s.vals[hover],2) }}{{ mode==='pct'?'%':'' }}
        </div>
      </template>
    </div>
  </div>`,
};


/* 图例末值：窗口内相对首点的百分比（或原始值） */
/* 把「· xxx」/「1. xxx」开头的行连同其缩进续行归为一张股票卡 */
function groupStocks(lines) {
  const blocks = [];
  let cur = null;
  for (const l of lines) {
    if (l.type === 'gap') continue;
    const txt = (l.parts || []).map((p) => p.t).join('').trim();
    if (/^结果/.test(txt)) { cur = null; blocks.push({ lines: [l], head: false }); continue; }
    const isHead = /^[·•]\s/.test(txt) || /^\d+[.、]/.test(txt);
    if (isHead) { cur = { lines: [l], head: true }; blocks.push(cur); }
    else if (cur) cur.lines.push(l);
    else { cur = { lines: [l], head: false }; blocks.push(cur); }
  }
  return blocks;
}

function legendOf(series, win, mode) {
  return (series || []).map((s) => {
    const vals = s.vals || [];
    const start = Math.max(0, vals.length - win);
    const slice = vals.slice(start).map((v) => (v == null ? null : Number(v)));
    const base = mode === 'pct' ? slice.find((v) => v != null) : null;
    const last = slice.filter((v) => v != null).pop();
    const val = last == null ? null : mode === 'pct' ? (last / base - 1) * 100 : last;
    return { name: s.name, color: s.color, val };
  });
}

/* ---------- 复盘文本渲染 ---------- */
const NUM = /([+\-−]\d[\d,]*(?:\.\d+)?%?)/g;
function renderDoc(text) {
  const out = [];
  for (const raw of String(text || '').split('\n')) {
    const line = raw.replace(/\s+$/, '');
    if (!line.trim()) { out.push({ type: 'gap' }); continue; }
    let type = 'p';
    if (/^【.*】$/.test(line.trim()) || /^[▍■]/.test(line.trim())) type = 'h';
    else if (/^[·•\-]\s/.test(line.trim())) type = 'li';
    const body = type === 'h' ? line.replace(/^[▍■]\s*/, '').trim() : line;
    const parts = [];
    let last = 0;
    for (const m of body.matchAll(NUM)) {
      const s = m[1];
      if (m.index > last) parts.push({ t: body.slice(last, m.index) });
      const neg = s.startsWith('-') || s.startsWith('−');
      parts.push({ t: s, cls: neg ? 'down' : 'up' });
      last = m.index + s.length;
    }
    if (last < body.length) parts.push({ t: body.slice(last) });
    out.push({ type, parts });
  }
  return out;
}

/* ---------- 根组件 ---------- */
createApp({
  components: { LineChart },
  setup() {
    const data = ref(null);
    const err = ref('');
    const date = ref('');
    const win = reactive({ idx: 5, gap: 5, etf: 5 });
    const efreq = ref('daily');
    const eview = ref('group');  // 只保留分组视图（单只数据源不可靠）

    onMounted(async () => {
      try {
        const r = await fetch('/api/data', { cache: 'no-store' });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        data.value = await r.json();
        date.value = data.value.asof;
      } catch (e) {
        err.value = '数据加载失败：' + e.message;
      }
    });

    const charts = computed(() => (data.value && data.value.charts) || {});
    const cardText = computed(() => (data.value && data.value.cards && data.value.cards[date.value]) || '');

    const tiles = computed(() => {
      const t = (data.value && data.value.tiles) || [];
      const by = Object.fromEntries(t.map((x) => [x.code, x]));
      const one = (code, label) => {
        const x = by[code] || {};
        return { kind: 'one', label: label || x.name, ...x };
      };
      return [
        one('sh000001'), one('sz399001'), one('bj899050'),
        one('sz399006', '创业板指'), one('sh000688', '科创50'),
        one('sh000300'),
      ];
    });

    const breadth = computed(() => (data.value && data.value.breadth) || {});
    const verdict = computed(() => {
      const m = /判定[：:]\s*([^\n｜|（(]+)/.exec(cardText.value);
      const word = m ? m[1].trim() : '';
      const b = breadth.value;
      if (!word) return '';
      if (b.lu == null || b.ld == null) return word;
      return `${word}（涨停 ${b.lu} 家、跌停 ${b.ld} 家）`;
    });
    const gapLast = computed(() => {
      const g = charts.value.gap && charts.value.gap.daily;
      if (!g || !g.vals.length) return null;
      return g.vals[g.vals.length - 1];
    });

    const idxSeries = computed(() => {
      const s = (charts.value.idx && charts.value.idx.series) || [];
      return s.map((x, i) => ({ name: x.name || x.key, vals: x.vals, color: PALETTE[i % PALETTE.length] }));
    });
    const idxDates = computed(() => (charts.value.idx && charts.value.idx.dates) || []);

    const gapSeries = computed(() => {
      const g = charts.value.gap && charts.value.gap[efreqGap.value];
      return g ? [{ name: '护盘裂口', vals: g.vals, color: PALETTE[1] }] : [];
    });
    const gapDates = computed(() => {
      const g = charts.value.gap && charts.value.gap[efreqGap.value];
      return (g && g.dates) || [];
    });
    const efreqGap = ref('daily');

    const etfSeries = computed(() => {
      const e = charts.value.etf && charts.value.etf[efreq.value];
      if (!e) return [];
      const groups = Array.isArray(e.groups) ? e.groups : [];
      if (eview.value === 'single') {
        const etfs = e.etfs || {};
        const codes = Object.keys(etfs);
        if (codes.length) {
          const lastOf = (a) => (a || []).filter((v) => v != null).pop() || 0;
          return codes
            .sort((a, b) => lastOf(etfs[b]) - lastOf(etfs[a]))
            .slice(0, 8)
            .map((k, i) => ({ name: (e.names && e.names[k]) || k, vals: etfs[k], color: PALETTE[i % PALETTE.length] }));
        }
      }
      return groups.map((g, i) => ({ name: g.name || g.key, vals: g.vals, color: PALETTE[i % PALETTE.length] }));
    });
    const etfDates = computed(() => {
      const e = charts.value.etf && charts.value.etf[efreq.value];
      return (e && e.dates) || [];
    });
    const etfTotal = computed(() => {
      const e = charts.value.etf && charts.value.etf.daily;
      const groups = (e && Array.isArray(e.groups)) ? e.groups : [];
      const last = (arr) => arr.filter((v) => v != null).pop();
      return groups.reduce((a, g) => a + (last(g.vals) || 0), 0);
    });

    const etfMode = computed(() => (eview.value === 'single' ? 'raw' : 'pct'));
    const etfLegend = computed(() => legendOf(etfSeries.value, win.etf, etfMode.value));
    const doc = computed(() => renderDoc(cardText.value));
    /* 按 【小节标题】 切分，观察名单两节合并成左右分栏 */
    const docSects = computed(() => {
      const out = []; let cur = { title: '', lines: [] };
      for (const l of doc.value) {
        if (l.type === 'h') { out.push(cur); cur = { title: l.parts.map(p => p.t).join(''), lines: [] }; }
        else cur.lines.push(l);
      }
      out.push(cur);
      return out
        .filter((x) => x.title || x.lines.some((l) => l.type !== 'gap'))
        .map((x) => ({ title: /^【.*】$/.test(x.title) ? '' : x.title, lines: x.lines }));
    });
    const obsSects = computed(() => docSects.value
      .filter((x) => /观察名单/.test(x.title))
      .map((x) => ({ ...x, blocks: groupStocks(x.lines) })));
    const bodySects = computed(() => docSects.value.filter((x) => !/观察名单/.test(x.title) && !/模拟账户|模拟仓|模拟盘/.test(x.title)));
    const railRows = computed(() => {
      const b = breadth.value;
      return [
        ['护盘裂口', gapLast.value == null ? '—' : fmtN(gapLast.value, 2) + 'pp'],
        ['最高连板', b.max_board == null ? '—' : b.max_board + ' 板'],
        ['晋级率', b.promote == null ? '—' : fmtN(b.promote, 2)],
      ];
    });

    const zoom = (k, dir) => {
      const cur = win[k];
      win[k] = dir === 'in' ? Math.max(3, cur - 1) : Math.min(120, cur + 1);
    };
    const long = (label, val) => label + ' ' + (val == null ? '—' : fmtN(val, 2));

    return { data, err, date, win, zoom, efreq, eview, efreqGap, tiles, breadth, charts, idxSeries, idxDates,
             gapSeries, gapDates, etfSeries, etfDates, etfTotal, etfLegend, etfMode, doc, docSects, obsSects, bodySects, railRows, verdict, fmtN, fmtPct, cls, long };
  },
  template: `
<div v-if="err" class="boot">{{ err }}</div>
<template v-else-if="data">
  <div class="topbar">
    <div class="brand">盘后看板<span class="dot">·</span><span class="phase">盘后</span>
      <span class="hd-sub">{{ data.asof }} · 数据构建 {{ data.built.slice(5,16) }}</span>
    </div>
    <div class="topright">
      <span class="cnote">复盘口径 · 无实时行情</span>
      <span class="chip state" v-if="verdict">{{ verdict }}</span>
    </div>
  </div>

  <div class="wb">
    <div class="main">
      <div class="secttl"><h2>今日大盘</h2></div>
      <div class="mkt">
        <div v-for="(t,i) in tiles" :key="i" class="mt">
          <div class="mk">{{ t.label }}</div>
          <div class="mv" :class="cls(t.chg)">{{ t.price==null ? '无数据' : fmtN(t.price) }}</div>
          <div class="mc" :class="t.chg==null ? 'na' : cls(t.chg)">{{ t.chg==null ? '无数据' : fmtPct(t.chg) }}</div>
          <div class="mnote">前值 {{ t.pre==null ? '无数据' : fmtN(t.pre) }}</div>
        </div>
      </div>

      <div class="bmp">
        <div class="bm"><div class="mk">涨 / 跌 / 平</div>
          <div class="mv nowrap"><span class="up">{{ breadth.up ?? '—' }}</span> / <span class="down">{{ breadth.down ?? '—' }}</span> / <span>{{ breadth.flat ?? '—' }}</span></div></div>
        <div class="bm"><div class="mk">个股中位</div>
          <div class="mv" :class="cls(breadth.median)">{{ fmtPct(breadth.median) }}</div></div>
        <div class="bm"><div class="mk">涨停 / 跌停 / 炸板</div>
          <div class="mv nowrap"><span class="up">{{ breadth.lu ?? '—' }}</span> / <span class="down">{{ breadth.ld ?? '—' }}</span> / <span>{{ breadth.broken ?? '—' }}</span></div></div>
        <div class="bm"><div class="mk">两市成交</div>
          <div class="mv">{{ breadth.amount_yi ? fmtN(breadth.amount_yi,0) + ' 亿' : '—' }}</div>
          <div class="mnote" v-if="breadth.prev_day">前一日 {{ breadth.prev_day }}</div></div>
      </div>

      <div class="two" style="margin-top:12px">
        <section class="card etfsec">
          <div class="chead">
            <h2>国家队持仓<span class="htot" v-if="etfTotal">{{ fmtN(etfTotal,0) }} 亿</span>
              <i class="info" data-tip="四宽基（沪深300 / 上证50 / 中证500 / 中证1000）场内 ETF 规模合计，单位亿元。规模按基金季报净资产、用对应指数涨跌推算到每日，所以曲线是阶梯 + 日频波动。">i</i>
            </h2>
            <div class="cctl">
              <div class="seg"><button v-for="f in ['daily','month','quarter']" :key="f" :class="{on:efreq===f}" @click="efreq=f">{{ {daily:'日',month:'月',quarter:'季'}[f] }}</button></div>
              <div class="zctl"><button @click="zoom('etf','in')">＋</button><button @click="zoom('etf','out')">－</button></div>
            </div>
          </div>
          <div class="elegend">
            <span v-for="(s,i) in etfLegend" :key="i" class="elast">
              <i :style="{background:s.color}"></i>{{ s.name }}<b :class="cls(s.val)" style="margin-left:5px">{{ s.val==null?'—':(etfMode==='pct'?fmtPct(s.val):fmtN(s.val,0)+' 亿') }}</b>
            </span>
          </div>
          <line-chart :dates="etfDates" :series="etfSeries" :win="win.etf" :mode="etfMode" :height="230"/>
        </section>

        <section class="card gapsec">
          <div class="chead">
            <h2>护盘裂口
              <i class="info" data-tip="沪深300 当日涨跌 % 减去全市场个股涨跌中位数（pp）。为正说明指数被权重股托住、个股更弱；为负说明个股强于指数。数值越大，护盘痕迹越重。">i</i>
            </h2>
            <div class="cctl">
              <div class="seg"><button v-for="f in ['daily','month','quarter']" :key="f" :class="{on:efreqGap===f}" @click="efreqGap=f">{{ {daily:'日',month:'月',quarter:'季'}[f] }}</button></div>
              <div class="zctl"><button @click="zoom('gap','in')">＋</button><button @click="zoom('gap','out')">－</button></div>
            </div>
          </div>
          <div class="elegend"><span class="elast"><i style="background:#d13a30"></i>护盘裂口（pp）</span></div>
          <line-chart :dates="gapDates" :series="gapSeries" :win="win.gap" mode="raw" :height="230"/>
        </section>
      </div>

      <div class="secttl"><h2>{{ date }} 盘后复盘</h2><span class="cnote">同花顺 / 本地双口径</span></div>
      <div class="sects">
        <template v-for="(sec,si) in bodySects" :key="'b'+si">
          <section class="sect">
            <h3 v-if="sec.title">{{ sec.title }}</h3>
            <div class="doc">
              <template v-for="(l,i) in sec.lines" :key="i">
                <span v-if="l.type==='gap'">&nbsp;</span>
                <span v-else-if="l.type==='h'" class="h">{{ l.parts.map(p=>p.t).join('') }}</span>
                <span v-else :class="l.type==='li'?'li':'p'"><span v-for="(p,j) in l.parts" :key="j" :class="p.cls">{{ p.t }}</span></span>
              </template>
            </div>
          </section>
        </template>

        <div class="grid2" v-if="obsSects.length">
          <section class="sect" v-for="(sec,si) in obsSects" :key="'o'+si">
            <h3>{{ sec.title }}</h3>
            <div class="doc">
              <template v-for="(blk,bi) in sec.blocks" :key="bi">
                <div v-if="blk.head" class="stk">
                  <template v-for="(l,i) in blk.lines" :key="i">
                    <div :class="i===0 ? 'sn' : 'sr'"><span v-for="(p,j) in l.parts" :key="j" :class="p.cls">{{ p.t }}</span></div>
                  </template>
                </div>
                <div v-else class="splain">
                  <template v-for="(l,i) in blk.lines" :key="i">
                    <span :class="l.type==='li'?'li':'p'"><span v-for="(p,j) in l.parts" :key="j" :class="p.cls">{{ p.t }}</span></span>
                  </template>
                </div>
              </template>
            </div>
          </section>
        </div>
      </div>
    </div>

    <aside class="rail">
      <section class="card railcard">
        <div class="selwrap"><select v-model="date">
          <option v-for="d in data.dates" :key="d" :value="d">{{ d }}</option>
        </select></div>
        <div class="rl" v-for="(r,i) in railRows" :key="i"><span>{{ r[0] }}</span><b>{{ r[1] }}</b></div>
      </section>
    </aside>
  </div>
</template>`,
}).mount('#app');

/* ⓘ 说明气泡：挂到 body 的单一浮层，避开卡片 backdrop-filter 造成的 fixed 定位基准偏移 */
(function(){
  const box = document.createElement('div');
  box.className = 'gtip';
  document.body.appendChild(box);

  function place(el){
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
  function hide(){ box.classList.remove('on'); }

  const show = (e) => {
    const t = e.target;
    const el = t && t.closest ? t.closest('.info') : null;
    if (el) place(el);
  };
  const leave = (e) => {
    const t = e.target;
    const el = t && t.closest ? t.closest('.info') : null;
    if (el) hide();
  };
  ['mouseover','focusin','touchstart','click'].forEach(ev => document.addEventListener(ev, show, true));
  ['mouseout','focusout'].forEach(ev => document.addEventListener(ev, leave, true));
  window.addEventListener('scroll', hide, true);
})();
