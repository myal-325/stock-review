# fonts/ — 自托管等宽字体

| 文件 | 用途 | 大小 |
| --- | --- | --- |
| `jetbrains-mono-latin-400.woff2` | 字重 400（正文、副标题） | 21,168 B |
| `jetbrains-mono-latin-700.woff2` | 字重 700（大标题） | 21,908 B |
| `OFL.txt` | SIL Open Font License 1.1 原文 | 4,399 B |

## 来源与许可

- 字体：**JetBrains Mono**（JetBrains / The JetBrains Mono Project Authors）
- 许可：**SIL Open Font License 1.1**——允许网页嵌入、再分发与商用，字体本身不得单独售卖；原文见 `OFL.txt`
- 版权行：`Copyright 2020 The JetBrains Mono Project Authors (https://github.com/JetBrains/JetBrainsMono)`
- 取得方式：`@fontsource/jetbrains-mono@5.2.5` 的 `files/jetbrains-mono-latin-400-normal.woff2` / `-700-normal.woff2`

只含 **latin 子集**（拉丁字母、数字、常用西文标点）。中文字形不在本字体中，由 `style.css` 的 `--font-mono` 字体栈回退到访客系统字体（PingFang SC / 微软雅黑 / Noto Sans CJK），不随站点分发——这样既没有版权风险，也不会为中文等宽字体多下载几 MB。

## 替换 / 升级

1. 从 `https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@<版本>/files/` 下载对应 `-normal.woff2`
2. 覆盖同名文件（若改文件名，同步修改 `style.css` 里 `@font-face` 的 `src`）
3. 同步更新 `OFL.txt` 与上表大小

## 引用方式

`style.css` 顶部有 400 / 700 两个 `@font-face`，通过 `--font-mono` 应用到 `body`；页面不需要额外的 `<link>`，浏览器按需下载字体文件。
