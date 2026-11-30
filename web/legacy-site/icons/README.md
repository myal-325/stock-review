# icons — 图标目录

站点的全部图标集中在这里，按用途分类：

| 目录 | 用途 | 文件 | 说明 |
| --- | --- | --- | --- |
| `favicon/` | 浏览器标签页 / 书签图标 | `favicon.svg` | 矢量版，现代浏览器优先使用（绿色圆角方块 + 白色旗帜） |
| | | `favicon.ico` | 16/24/32/48/64/128/256 多尺寸，兼容旧浏览器 |
| | | `favicon-32.png` | 32×32 PNG，供不支持 SVG 图标的浏览器/工具调用 |
| `apple/` | iOS 添加到主屏幕 | `apple-touch-icon.png` | 180×180，不透明方图（iOS 自行裁圆角） |
| `fontawesome/` | 图标源文件 | `fa-flag-solid.svg` | Font Awesome Free 5.15.4 `flag`（solid）字形原件 |

> 因为图标统一收进 `icons/`，站点根目录不再放 `/favicon.ico`；浏览器按 `index.html` 里的 `<link rel="icon">` 声明加载图标。

## 引用方式

`index.html` 头部：

```html
<link rel="icon" href="icons/favicon/favicon.svg" type="image/svg+xml" />
<link rel="icon" type="image/png" sizes="32x32" href="icons/favicon/favicon-32.png" />
<link rel="alternate icon" href="icons/favicon/favicon.ico" sizes="any" />
<link rel="apple-touch-icon" href="icons/apple/apple-touch-icon.png" />
```

## 换图标

1. 从 Font Awesome 5.15.4 的 `svgs/solid/` 选一个字形（或自绘 SVG），保持 `viewBox="0 0 512 512"`；
2. 替换 `favicon/favicon.svg` 里的 `<path>`；
3. 按同样图形重出 `favicon.ico`（多尺寸）与 `favicon-32.png`；
4. 重出 `apple/apple-touch-icon.png`（180×180 不透明方图）。

## 版权

图标字形来自 [Font Awesome Free 5.15.4](https://fontawesome.com) by @fontawesome，Icons 采用 [CC BY 4.0](https://fontawesome.com/license/free)。
