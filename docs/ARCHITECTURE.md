# 架构与实现思路

## 1. 设计目标

1. **输出与原模板一致**：行程单是 PDF，账单是位图截图；不重新排版整页，而是在空白模板上按实测坐标/字号/颜色回填，保证字体、字重、基线和原版一致。
2. **单文件便携**：最终交付一个 exe + 一个 `WebView2Loader.dll`，不要求用户安装 Python / Node / .NET。
3. **可维护**：PDF 处理、账单渲染、界面、Tauri 壳分层；生成核心可以独立命令行运行与冒烟测试。
4. **隐私优先**：仓库不含真实用户数据；示例数据全部虚拟；应用离线运行，状态只存本机。

## 2. 总体架构

```
┌──────────────────────────── Tauri 2 窗口 ────────────────────────────┐
│  Vue 3 单页 (src/App.vue + style.css)                                │
│   ├─ 模板/表单/校验/历史/主题/缩放/分栏/弹窗                          │
│   └─ invoke('generate' | 'open_path' | 'open_folder' | 'open_url'…)  │
│                                                                       │
│  Rust 壳 (src-tauri/src/main.rs)                                     │
│   ├─ include_bytes!(itinerary_gen.exe) 运行时释放到                     │
│   │   %LOCALAPPDATA%\ExpenseStudio\itinerary_gen.exe                 │
│   ├─ 写临时 data-*.json，调用生成器，读 result-*.json (UTF-8)          │
│   ├─ 读 PNG 转 base64 data URL 回传前端用于预览                        │
│   └─ ZIP 模式：读预览后删除散落文件，只留压缩包                        │
└───────────────────────────────┬───────────────────────────────────────┘
                                │ 子进程 CLI
┌───────────────────────────────▼───────────────────────────────────────┐
│  Python 生成核心 (generator/gen.py → itinerary_gen.exe, PyInstaller)   │
│   ├─ gaode_fill.py / didi_fill.py + pdf_retype.py  → 行程单 PDF + PNG  │
│   ├─ bill_gen.py + bill_render.py                  → 支付宝账单 PNG     │
│   └─ 校验、ZIP 打包、结果 JSON 输出                                    │
└───────────────────────────────────────────────────────────────────────┘
```

## 3. 生成核心 IPC 协议

入口：`generator/gen.py`，打包后为 `build/gen/itinerary_gen.exe`。

```text
itinerary_gen.exe --kind gaode|didi|bill_gaode|bill_didi
                  --data data.json --out-dir DIR
                  [--result-file result.json]
                  [--with-bill] [--bill-base-time "YYYY-MM-DD HH:MM:SS"]
                  [--zip]
```

- `--kind gaode|didi`：生成行程单；`--with-bill` 额外生成对应渠道账单 PNG；`--zip` 把 PDF、PNG（及账单）压成一个 ZIP。
- `--kind bill_gaode|bill_didi`：独立生成账单 PNG（`data.json` 含 `金额` / `支付时间`，高德另有 `乘车时间`）。
- 结果同时写 `--result-file`（UTF-8 JSON）并打印 `RESULT_*` 行。宿主优先读文件，避免 Windows 管道 cp936 编码问题。
- 退出码非 0 时 stderr 为 `数据错误: …`，且在校验阶段失败时不会写出任何半成品。

结果 JSON 字段：

```json
{
  "kind": "gaode",
  "pdf": ".../示例出行_2026-12-06_行程单.pdf",
  "png": ".../示例出行_2026-12-06_行程单.png",
  "bill_png": ".../高德打车_2026-12-06_账单详情.png",
  "zip": ".../示例出行_2026-12-06_行程单及支付截图.zip",
  "bill_platform": "高德打车",
  "bill_amount": "-166.80",
  "bill_pay_time": "2026-12-06 21:40:00",
  "bill_base": "2026-12-06 21:36:48",
  "bill_offset_seconds": 192
}
```

### 校验顺序

1. 行程起止合法性（高德可到秒/到分；滴滴按日期，结束 23:59:59 为当天末尾）。
2. 每行上车时间必须落在 `[开始, 结束]` 内（到分精度按分钟粒度比较，避免 `09:00` 与 `09:00:05` 误判）。
3. 若 `--with-bill`：支付基准时间必须可解析（高德默认取行程结束时间；滴滴必须由前端/参数传入下车时间），在写任何文件前完成校验。
4. 再调用对应填充器；账单生成后再按需打 ZIP。

## 4. 行程单 PDF 填充

模板：`generator/assets/gaode_template.pdf`、`didi_template.pdf`，由原始行程单擦除数值得到，保留表头/标签/说明/页脚与内嵌字体子集。

流程（`pdf_retype.py` + `gaode_fill.py` / `didi_fill.py`）：

1. 用 `page.get_text("rawdict")` 读取 span 的坐标、字号、颜色与字宽，统计文档内字宽表 `adv`（中位数，覆盖默认值）。
2. 枚举页面所有字体：读取 `ToUnicode` 反查 unicode→CID；滴滴还要读 `DescendantFonts → CIDToGIDMap` 得到 unicode→GID；用 fontTools 重建 cmap 生成候选字体，按“所需字符覆盖数 + 字宽合理度”打分选主字体。
3. 若主字体缺字，才加载兜底字体（高德：Noto Sans SC Light 300；滴滴：系统 Microsoft YaHei，缺失时回退 Noto），避免无谓增大 PDF。
4. 擦除：
   - 文字：按字符/span 的 bbox 略微内缩后 `add_redact_annot` + `apply_redactions(images=0, graphics=0)`，避免擦掉表格边框；
   - 行/块：`graphics=1` 时按矩形整块清理（滴滴多行裁掉）。
5. 在 redaction 之后插入字体（redaction 会重建页面资源），资源名用 `fresh()` 自动去重（`PRIM`, `PRIM1`, …）。
6. 逐项写回：
   - 信息行沿用 span 颜色（高德 #000；滴滴信息行 #333333、表格行 #666666），字号取实测（高德信息 7.71pt / 行 7.26pt；滴滴信息 9pt / 表头 7.5pt / 行 6pt）；
   - 表格列按表头列中心居中；行距固定（高德 30.8pt，滴滴 35.775pt）；滴滴行边框用浅灰填充条克隆；
   - 滴滴时间拆两行（`MM-DD HH:MM[:SS]`，按输入精度 + 自动星期），超宽时按比例缩字号；
   - 高德 1–10 行自动画行边框，页脚三条说明整体下移 `(N-1)*30.8pt`；
   - 时间精度由输入是否带秒决定：带秒显示 `HH:MM:SS`，不带秒显示 `HH:MM`（高德信息行/表格行与滴滴表格行均如此）。
7. `subset_fonts()` + `save(garbage=3, deflate=True)`，再按 150 DPI 渲染 PNG。

## 5. 支付宝账单渲染

资产来自 `assets/bill/`：两张 1279 宽空值模板 PNG、`templates.json` 槽位坐标、DIN Next LT Pro Medium 子集（金额）与 PingFang SC Regular 子集（时间）。

`bill_gen.py`：
- 平台别名归一；金额正则 `^-?\d+(\.\d{1,2})?$`，未带负号自动补 `-`；
- 高德必须有乘车时间；滴滴禁止乘车时间字段；
- 输出命名 `<平台>_<支付日期>_账单详情.png`。

`bill_render.py`（纯 Pillow，不依赖 numpy，减小打包体积）：
- 金额：112px，tracking -4.8px，墨迹中心对齐槽位中心；
- 时间：43.8px，tracking +0.12px，ASCII `-`，左端/底端对齐槽位；
- 颜色 #333333；4× 超采样 LANCZOS 缩回；
- 擦除槽位时用槽位外圈 4px 像素中位数估背景（近白才采用，否则纯白）。

## 6. 前端设计（Vue 3）

- **状态**：`mode`（itinerary / bill）、共享 `platform`（gaode / didi）、`forms.{gaode,didi,bill}`；平台切换同时驱动高德蓝 / 滴滴橙 CSS 变量。
- **默认与虚拟数据**：默认输入为空，时间默认取当天 09:00–10:00；新增行 / 未改动的行上车时间跟随行程开始时间；示例数据使用虚拟手机号与地址。
- **校验**：`rangeError`、`tripErrors` 实时计算并显示行内红字，同时阻止生成；后端 `gen.py` 再兜底一次。
- **历史**：成功生成后保存 `{mode, platform, summary, data, ts}` 到 `localStorage`（最多 30 条、按内容去重）；支持带入、单条删除、清空。
- **预览画布**：`transform: translate(pan) scale(zoom)`；滚轮 0.5–4x、放大后可拖动、双击/百分比重置；图片 `pointer-events:none` 让容器统一接管事件。
- **分栏**：CSS Grid `270px minmax(0,1fr) previewWidth`；拖动改变 `previewWidth` 并持久化；分隔条绝对定位在预览左边界。
- **主题**：`theme` 写到 `html.light` 与 `.app.light`，通过 CSS 变量 + 覆盖样式实现完整浅色主题；`localStorage` 记忆。
- **弹窗**：`?` 使用说明读取 `使用说明.txt?raw`（与便携包同一文件，单一数据源）；GitHub 弹窗显示仓库地址与构建期注入的 `__APP_VERSION__`。
- **本地持久化键**：`expense-theme`、`expense-preview-width`、`expense-out-dir`、`expense-history-v1`。

## 7. Tauri 壳

- `include_bytes!("../../build/gen/itinerary_gen.exe")` 把生成器内嵌进主 exe；运行时比较版本号/大小，必要时原子替换释放到 `%LOCALAPPDATA%\ExpenseStudio\itinerary_gen.exe`。
- 每次生成写临时 JSON、传 `--result-file`，读取 UTF-8 结果 JSON；PNG 以 base64 data URL 返回前端预览（不依赖本地文件协议权限）。
- ZIP 模式下，Rust 读完预览字节后删除散落的 PDF/PNG/账单文件，只保留 ZIP。
- 命令：`generate`、`default_output_dir`、`open_path`、`open_folder`、`open_url`（只允许打开本仓库地址）。
- 插件：`tauri-plugin-dialog` 提供系统文件夹树选择；capabilities 中开启 `dialog:default` 与窗口最小化/最大化/关闭/拖拽权限。

## 8. 构建与打包链路

1. `scripts/build_gen.py`：PyInstaller `--onefile`，`--add-data assets;assets`，并排除本机无关的重型 ML 依赖（torch/transformers/pandas/scipy/numpy 等），产出约 48 MB 的 `itinerary_gen.exe`。
2. `npm run build`：Vite 打包前端到 `dist/`，构建期注入版本号 `__APP_VERSION__`。
3. `build-gnu.ps1`：使用 GNU 工具链 + MinGW 链接，生成 Tauri 可执行文件与 `WebView2Loader.dll`。
4. `scripts/package.py`：复制 exe、DLL 与根目录 `使用说明.txt`，打 zip 到 `release/`。

## 9. 测试策略

- `scripts/smoke_gen.py`：只依赖生成器 exe，验证账单/行程单/组合/ZIP/校验/精度共 23 项。
- `scripts/smoke_ui.py`：通过 WebView2 远程调试端口（CDP）驱动真实界面，覆盖弹窗、主题、分栏、精度单选、生成、校验、历史、缩放共 50 项。
- 开发期额外做过：真实鼠标事件回归、解压到全新目录启动、中文输出目录、8 行/10 行排版与极端文本检查等。
