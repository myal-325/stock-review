// yal — 页脚年份
const yearEl = document.getElementById("y");

if (yearEl) {
  yearEl.textContent = new Date().getFullYear();
}
