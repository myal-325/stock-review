# -*- coding: utf-8 -*-
"""把复盘页改成「工作台」布局：左导航 + 顶栏 + 概览卡（温度/分布/涨跌停/板块榜）。"""
import io, os, re, sys
sys.stdout.reconfigure(encoding="utf-8")
P = r"D:\code\stock-review\frontend\app.js"
s = io.open(P, encoding="utf-8").read()
orig_len = len(s)

# ---------- 1) 数据加载：本地静态预览回退 ----------
old_fetch = """    onMounted(async () => {
      try {
        const r = await fetch('/api/data', { cache: 'no-store' });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        data.value = await r.json();
        date.value = data.value.asof;
      } catch (e) {
        err.value = '数据加载失败：' + e.message;
      }
    });
"""
new_fetch = """    const sectors = ref(null);
    async function grab(urls) {
      let last = null;
      for (const u of urls) {
        try {
          const r = await fetch(u, { cache: 'no-store' });
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return await r.json();
        } catch (e) { last = e; }
      }
      throw last || new Error('no endpoint');
    }
    onMounted(async () => {
      try {
        data.value = await grab(['/api/data', 'data/webdata.json']);
        date.value = data.value.asof;
      } catch (e) {
        err.value = '数据加载失败：' + e.message;
      }
      try { sectors.value = await grab(['/api/sectors', 'data/sectors.json']); } catch (e) { sectors.value = null; }
    });
"""
assert old_fetch in s, "fetch block not found"
s = s.replace(old_fetch, new_fetch)

# ---------- 2) 新增计算属性与方法 ----------
anchor_ret = "    return { data, err, date, win, zoom,"
assert anchor_ret in s, "return anchor not found"
new_code = r"""    /* ---------- 工作台：概览指标 ---------- */
    const temp = computed(() => {
      const b = breadth.value;
      const tot = (b.up || 0) + (b.down || 0) + (b.flat || 0);
      if (!tot) return null;
      return Math.round((b.up || 0) / tot * 100);
    });
    const tempWord = computed(() => {
      const t = temp.value;
      if (t == null) return '—';
      if (t >= 60) return '强势';
      if (t >= 45) return '中性偏强';
      if (t >= 30) return '中性偏弱';
      if (t >= 15) return '弱势';
      return '极弱';
    });
    const tempColor = computed(() => {
      const t = temp.value || 0;
      if (t >= 50) return 'var(--up)';
      if (t >= 30) return 'var(--gold)';
      return 'var(--down)';
    });
    const gaugeArc = computed(() => {
      const t = Math.max(0, Math.min(100, temp.value == null ? 0 : temp.value));
      const C = Math.PI * 72;
      return { C, fill: C * t / 100 };
    });
    const donut = computed(() => {
      const b = breadth.value;
      const up = b.up || 0, dn = b.down || 0, fl = b.flat || 0;
      const tot = up + dn + fl || 1;
      const R = 62, C = 2 * Math.PI * R;
      return { R, C, upLen: C * up / tot, dnLen: C * dn / tot, flLen: C * fl / tot,
               upPct: up / tot * 100, dnPct: dn / tot * 100, flPct: fl / tot * 100 };
    });
    const sectorsData = computed(() => {
      const x = sectors.value;
      if (!x) return null;
      const norm = (arr) => (arr || []).map((it) => ({ ...it }));
      const top = norm(x.top), bot = norm(x.bottom);
      const maxAbs = Math.max(1, ...[...top, ...bot].map((it) => Math.abs(it.chg || 0)));
      for (const it of top) it.w = Math.abs(it.chg || 0) / maxAbs * 100;
      for (const it of bot) it.w = Math.abs(it.chg || 0) / maxAbs * 100;
      return { ...x, top, bot };
    });
    const navItems = [
      { id: 'ov', label: '今日概览', sub: '市场全景' },
      { id: 'review', label: '盘后复盘', sub: '当日判定' },
      { id: 'watch', label: '观察名单', sub: '连板梯队' },
      { id: 'etf', label: '国家队', sub: 'ETF 持仓' },
      { id: 'gap', label: '护盘裂口', sub: '指数 − 个股' },
      { id: 'note', label: '口径说明', sub: '数据与边界' },
    ];
    const navActive = ref('ov');
    const goTo = (id) => {
      navActive.value = id;
      const el = document.getElementById(id);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };
    const onScroll = () => {
      let cur = navItems[0].id;
      for (const n of navItems) {
        const el = document.getElementById(n.id);
        if (el && el.getBoundingClientRect().top <= 130) cur = n.id;
      }
      navActive.value = cur;
    };
    const doPrint = () => window.print();
    const doReload = () => location.reload();
    const briefText = computed(() => {
      const b = breadth.value;
      const L = [];
      L.push('# 盘后早报 · ' + (data.value.asof || ''));
      L.push('');
      for (const t of tiles.value) L.push('- ' + (t.label || t.name) + '：' + (t.price == null ? '无数据' : fmtN(t.price)) + '（' + (t.chg == null ? '无数据' : fmtPct(t.chg)) + '）');
      L.push('');
      L.push('- 涨 / 跌 / 平：' + b.up + ' / ' + b.down + ' / ' + b.flat + '，个股中位 ' + fmtPct(b.median));
      L.push('- 涨停 / 跌停 / 炸板：' + b.lu + ' / ' + b.ld + ' / ' + b.broken + '，晋级率 ' + fmtN(b.promote, 2) + '，最高 ' + b.max_board + ' 板');
      L.push('- 两市成交：' + fmtN(b.amount_yi, 0) + ' 亿；护盘裂口 ' + (gapLast.value == null ? '—' : fmtN(gapLast.value, 2) + 'pp'));
      L.push('- 市场温度：' + temp.value + ' / 100（' + tempWord.value + '）');
      L.push('');
      L.push('## 复盘');
      L.push(cardText.value);
      return L.join('\n');
    });
    const exportBrief = () => {
      const blob = new Blob([briefText.value], { type: 'text/markdown;charset=utf-8' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = '早报_' + (data.value.asof || '') + '.md';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    };
    onMounted(() => window.addEventListener('scroll', onScroll, { passive: true }));

"""
s = s.replace(anchor_ret, new_code + anchor_ret)

old_ret = """    return { data, err, date, win, zoom, efreq, eview, efreqGap, tiles, breadth, charts, idxSeries, idxDates,
             gapSeries, gapDates, etfSeries, etfDates, etfTotal, etfLegend, etfMode, doc, docSects, obsSects, bodySects, railRows, verdict, fmtN, fmtPct, cls, long };"""
new_ret = """    return { data, err, date, win, zoom, efreq, eview, efreqGap, tiles, breadth, charts, idxSeries, idxDates,
             gapSeries, gapDates, etfSeries, etfDates, etfTotal, etfLegend, etfMode, doc, docSects, obsSects, bodySects, railRows, verdict, fmtN, fmtPct, cls, long,
             sectors, sectorsData, temp, tempWord, tempColor, gaugeArc, donut, navItems, navActive, goTo,
             doPrint, doReload, exportBrief };"""
assert old_ret in s, "return list not found"
s = s.replace(old_ret, new_ret)

# ---------- 3) 模板：头部 topbar + wb + mkt + bmp -> shell/side/tb/overview ----------
i0 = s.index('  <div class="topbar">')
i1 = s.index('      <div class="two" style="margin-top:12px">')
head_new = """  <div class="shell">
    <aside class="side">
      <div class="sdcap">盘后看板</div>
      <div class="sdbrand">股市分析工作台</div>
      <div class="sdsub">A股情绪周期 · {{ data.asof }}</div>
      <nav class="sdnav">
        <button v-for="n in navItems" :key="n.id" class="sdi" :class="{ on: navActive === n.id }" @click="goTo(n.id)">
          <span class="sddot"></span>
          <span class="sdl"><span class="sdname">{{ n.label }}</span><span class="sdhint">{{ n.sub }}</span></span>
        </button>
      </nav>
      <div class="sdfoot"><div>复盘口径 · 无实时行情</div><div>构建 {{ data.built.slice(5, 16) }}</div></div>
    </aside>
    <div class="content">
      <header class="tb">
        <div class="tbl">
          <div class="tbdate">交易日 <b>{{ data.asof }}</b>
            <select class="tbsel" v-model="date"><option v-for="d in data.dates" :key="d" :value="d">{{ d }}</option></select>
          </div>
          <span class="tbtag">市场温度 {{ temp }} · {{ tempWord }}</span>
          <span class="tbsrc">收盘数据 · 复盘用 · 非投资建议</span>
        </div>
        <div class="tbr">
          <span class="tbchips">
            <span class="tchip">判定 <b>{{ verdict || '—' }}</b></span>
            <span class="tchip">裂口 <b>{{ railRows[0][1] }}</b></span>
            <span class="tchip">最高 <b>{{ railRows[1][1] }}</b></span>
            <span class="tchip">晋级 <b>{{ railRows[2][1] }}</b></span>
          </span>
          <button class="tbtn" @click="exportBrief">导出早报</button>
          <button class="tbtn" @click="doPrint">打印</button>
          <button class="tbtn primary" @click="doReload">刷新数据</button>
        </div>
      </header>

      <section id="ov" class="ovhd">
        <div>
          <h1>今日概览 · 市场全景看板</h1>
          <p>收盘后自动汇总：市场温度、涨跌分布、涨跌停结构、板块强弱与成交，一屏看全。</p>
        </div>
        <span class="ovbadge">真实收盘数据</span>
      </section>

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

      <div class="ov3">
        <section class="card ovcard">
          <div class="chead"><h2>市场温度</h2><span class="cnote">上涨家数占比</span></div>
          <div class="gauge">
            <svg viewBox="0 0 180 108" class="gg" aria-hidden="true">
              <path d="M18 96 A72 72 0 0 1 162 96" class="gtrack"/>
              <path d="M18 96 A72 72 0 0 1 162 96" class="gfill" :style="{ strokeDasharray: gaugeArc.C, strokeDashoffset: gaugeArc.C - gaugeArc.fill }" :stroke="tempColor"/>
              <circle cx="90" cy="96" r="3.6" class="gdot"/>
            </svg>
            <div class="gnum"><b :style="{ color: tempColor }">{{ temp }}</b><span>/ 100 · {{ tempWord }}</span></div>
          </div>
        </section>
        <section class="card ovcard">
          <div class="chead"><h2>涨跌分布</h2><span class="cnote">上涨家数</span></div>
          <div class="donut">
            <svg viewBox="0 0 160 160" class="dg" aria-hidden="true">
              <g transform="rotate(-90 80 80)">
                <circle cx="80" cy="80" :r="donut.R" class="dtrack"/>
                <circle cx="80" cy="80" :r="donut.R" class="dseg up" :stroke-dasharray="donut.upLen + ' ' + donut.C" stroke-dashoffset="0"/>
                <circle cx="80" cy="80" :r="donut.R" class="dseg down" :stroke-dasharray="donut.dnLen + ' ' + donut.C" :stroke-dashoffset="-donut.upLen"/>
                <circle cx="80" cy="80" :r="donut.R" class="dseg flat" :stroke-dasharray="donut.flLen + ' ' + donut.C" :stroke-dashoffset="-(donut.upLen + donut.dnLen)"/>
              </g>
            </svg>
            <div class="dnum"><b>{{ fmtN(breadth.up) }}</b><span>上涨家数</span></div>
          </div>
          <div class="dleg">
            <span><i class="k up"></i>上涨 {{ breadth.up }} 家 · {{ fmtN(donut.upPct,1) }}%</span>
            <span><i class="k down"></i>下跌 {{ breadth.down }} 家 · {{ fmtN(donut.dnPct,1) }}%</span>
            <span><i class="k flat"></i>平盘 {{ breadth.flat }} 家 · {{ fmtN(donut.flPct,1) }}%</span>
          </div>
        </section>
        <section class="card ovcard">
          <div class="chead"><h2>涨停 / 跌停</h2><span class="cnote">结构</span></div>
          <div class="lu">
            <div class="lucol"><span class="luk up">▲</span><b class="up">{{ breadth.lu ?? '—' }}</b><span class="lul">涨停</span></div>
            <div class="lucol"><span class="luk down">▼</span><b class="down">{{ breadth.ld ?? '—' }}</b><span class="lul">跌停</span></div>
          </div>
          <div class="lumeta">
            <div><span>炸板</span><b>{{ breadth.broken ?? '—' }}</b></div>
            <div><span>晋级率</span><b>{{ fmtN(breadth.promote, 2) }}</b></div>
            <div><span>最高板</span><b>{{ breadth.max_board ?? '—' }}</b></div>
            <div><span>成交</span><b>{{ breadth.amount_yi ? fmtN(breadth.amount_yi,0) + ' 亿' : '—' }}</b></div>
          </div>
        </section>
      </div>

      <div class="sbl">
        <section class="card sbc">
          <div class="chead"><h2>板块涨幅榜</h2><span class="cnote">{{ sectorsData ? sectorsData.close_date + ' · ' + sectorsData.n + ' 个行业' : '无数据' }}</span></div>
          <template v-if="sectorsData">
            <div class="sbrow" v-for="x in sectorsData.top.slice(0,6)" :key="x.code">
              <span class="sbn">{{ x.name }}</span>
              <span class="sbbar"><i class="up" :style="{ width: x.w + '%' }"></i></span>
              <b class="up">{{ fmtPct(x.chg) }}</b>
            </div>
          </template>
          <div v-else class="nodata">无数据 · 需生成 data/sectors.json</div>
        </section>
        <section class="card sbc">
          <div class="chead"><h2>板块跌幅榜</h2><span class="cnote">收盘口径</span></div>
          <template v-if="sectorsData">
            <div class="sbrow" v-for="x in sectorsData.bot.slice(0,6)" :key="x.code">
              <span class="sbn">{{ x.name }}</span>
              <span class="sbbar"><i class="down" :style="{ width: x.w + '%' }"></i></span>
              <b class="down">{{ fmtPct(x.chg) }}</b>
            </div>
          </template>
          <div v-else class="nodata">无数据</div>
        </section>
      </div>

"""
s = s[:i0] + head_new + s[i1:]

# ---------- 4) 把两张图表块移到复盘之后 ----------
j0 = s.index('      <div class="two" style="margin-top:12px">')
j1 = s.index('      <div class="secttl"><h2>{{ date }} 盘后复盘</h2>')
two_block = s[j0:j1]
s = s[:j0] + s[j1:]

# ---------- 5) 尾部：去掉 aside.rail，补「口径说明」+ 图表 + 收壳 ----------
k0 = s.index('    <aside class="rail">')
k1 = s.index('</template>`', k0)
tail_new = """      <div class="secttl" id="note"><h2>口径与说明</h2><span class="cnote">数据与边界</span></div>
      <section class="card note">
        <ul class="notel">
          <li>数据：腾讯行情快照（收盘）＋同花顺口径的涨停/跌停/炸板/连板梯队；收盘后构建，非实时。</li>
          <li>市场温度＝上涨家数 ÷（涨＋跌＋平）×100，只作读数，不作买卖信号。</li>
          <li>板块涨跌榜来自新浪行业（49 个一级行业）当日收盘，历史日不可回溯。</li>
          <li>护盘裂口＝沪深300 涨跌% − 个股中位涨跌%，数值越大说明权重护盘越明显。</li>
          <li>复盘文字为当日自动生成：含判定（杀跌/修复/分化/缩量）与三条纪律，回填命中率按档位设 10 日样本门槛。</li>
        </ul>
      </section>

""" + two_block + """    </div>
  </div>
"""
s = s[:k0] + tail_new + s[k1:]

# ---------- 6) 锚点 id ----------
s = s.replace('<div class="secttl"><h2>{{ date }} 盘后复盘</h2>', '<div class="secttl" id="review"><h2>{{ date }} 盘后复盘</h2>')
s = s.replace('<div class="grid2" v-if="obsSects.length">', '<div class="grid2" id="watch" v-if="obsSects.length">')
s = s.replace('<section class="card etfsec">', '<section class="card etfsec" id="etf">')
s = s.replace('<section class="card gapsec">', '<section class="card gapsec" id="gap">')

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("patched:", orig_len, "->", len(s), "bytes")
print("checks:", s.count('class="shell"'), s.count('id="ov"'), s.count('id="review"'), s.count('id="watch"'), s.count('id="note"'), s.count('exportBrief'), s.count('sectorsData'))
