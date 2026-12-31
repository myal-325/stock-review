// 解 DSH session 日志：多帧 zstd 拼接，按魔数 28 b5 2f fd 切帧逐帧解
const fs = require('fs');
const zlib = require('zlib');

const src = process.argv[2];
const dst = process.argv[3];
const buf = fs.readFileSync(src);
const MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd]);
const starts = [];
let i = 0;
while (true) {
  const k = buf.indexOf(MAGIC, i);
  if (k < 0) break;
  starts.push(k);
  i = k + 4;
}
const parts = [];
for (let n = 0; n < starts.length; n++) {
  const s = starts[n];
  const e = n + 1 < starts.length ? starts[n + 1] : buf.length;
  try {
    parts.push(zlib.zstdDecompressSync(buf.subarray(s, e)));
  } catch (err) {
    // 帧边界误判时跳过
  }
}
const text = Buffer.concat(parts).toString('utf8');
fs.writeFileSync(dst, text);
console.log(`frames=${starts.length} ok=${parts.length} bytes=${text.length} lines=${text.split('\n').length}`);
