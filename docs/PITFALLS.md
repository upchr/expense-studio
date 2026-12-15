# 踩坑记录（Pitfalls）

按模块整理开发过程中踩过的坑、原因与最终修复。

## 1. PDF 子集字体与文字替换

### 1.1 子集字体没有 cmap，直接按 unicode 取字形会乱码
- **现象**：内嵌字体如 `EAAAAA+PingFangSCRegular` 只有一百多个字形，FreeType/MuPDF 无法按 unicode 寻址。
- **修复**：从 PDF `ToUnicode` CMap 反查 unicode→code，重建字体 cmap；在 Identity-H 下 code 即 GID。

### 1.2 滴滴的 code 是 CID，不是 GID
- **现象**：插入后出现拉丁乱码（如 `RLR] DP PDR]`）；ToUnicode 的 code 可达 3066，而字体只有 127 个字形。
- **修复**：读取 `DescendantFonts → CIDToGIDMap` 流（2 字节一项），把 unicode→CID 转为 unicode→GID；没有该流且 code 溢出时拒绝主字体，整段走 fallback。

### 1.3 替换后字体“变黑/变粗”其实是颜色写死
- **现象**：滴滴替换值比周围深，被误判为字体不对。
- **修复**：回填颜色取自原 span 的 `color`：信息行 `#333333`、表格行 `#666666`、表头白色；高德为黑色。

### 1.4 数字间距过大 / 字宽不匹配
- **现象**：默认字宽表用了 PingFang（0.6em）套到雅黑（0.586em）上，混排时跳字。
- **修复**：从文档 span 中位数学习每个字符的实测 advance，优先于默认表；fallback 字符按学习表推进。

### 1.5 二次编辑自家产出的 PDF 乱码/挤在一起
- **原因**：① 页面已有同名资源 `PRIM/FALL`，再次插入被覆盖；② `subset_fonts()` 会损坏首个字体的 hmtx/名称，导致选错主字体。
- **修复**：资源名自动去重（`fresh()`）；枚举全部内嵌字体，重建 cmap 后按所需字符字宽有效性打分选最优候选。

### 1.6 redaction 会把表格边框一起擦掉
- **现象**：大矩形擦文字导致单元格白块或线断。
- **修复**：文字按字符/span 的 bbox 略微内缩后擦除，`graphics=0`；仅整行删除时按“上一行下边框之下”的矩形 `graphics=1` 清理。

### 1.7 二次生成的模板字体已损坏
- **原因**：用输出 PDF 反推空白模板，会把被 `subset_fonts()` 破坏的字体带进模板。
- **修复**：模板必须从干净的原始 PDF 制作，保存时不做 `subset_fonts()`。

### 1.8 高德多行页脚 / 滴滴多行边框
- 高德：行距 30.8pt，页脚三条说明整体下移 `(N-1)*30.8pt`；
- 滴滴：行距 35.775pt，行边框是浅灰填充条（横条 0.75pt + 竖条 0.75pt），新行需克隆相同几何；删除行时矩形 y0 放在上一行下边框下方 0.3–0.5pt，否则表格底部开口。

## 2. 支付宝账单位图渲染

### 2.1 金额与时间不是同一字体
- 金额用 DIN Next LT Pro Medium（112px，tracking -4.8px），时间用 PingFang SC Regular（43.8px，tracking +0.12px）。用等宽字体渲染 `1` 会一眼看出不对。

### 2.2 时间分隔符是 ASCII `-`
- PingFang 的 `-` 墨宽约 23px，与参考图一致；换成 en dash 会变宽。

### 2.3 模板填充必须超采样
- 4× 超采样渲染后再 LANCZOS 缩回，字形边缘与笔画宽度才能贴合原图。

### 2.4 擦除槽位时的背景估计
- 取槽位外圈 4px 像素中位数；若偏灰则回落纯白，避免把卡片阴影涂进白底。

### 2.5 不依赖 numpy
- 原技能用 numpy 做中位数；为减小 PyInstaller 体积，模板渲染路径改用纯 Pillow 实现（`bill_render.py`）。

## 3. PyInstaller 打包

### 3.1 过时的 `pathlib` 后向包导致 PyInstaller 直接报错
- **现象**：`The 'pathlib' package is an obsolete backport ...`。
- **修复**：卸载 site-packages 中的 `pathlib` 后向包。

### 3.2 2.5 GB 的 exe：PyMuPDF.table 间接拖入 torch
- **原因**：`pymupdf` 1.28 静态引用 `pymupdf.table` → `pandas` → `scipy` → `torch`，PyInstaller 顺着依赖把本机 ML 生态全打进去。
- **修复**：`scripts/build_gen.py` 显式 `--exclude-module` 排除 torch/transformers/pandas/scipy/numpy/onnxruntime 等，exe 降到约 48 MB。

### 3.3 `--add-data` 相对路径解析基准
- 使用 `--specpath build` 时，相对 `--add-data` 会按 spec 目录解析；改为传绝对路径（脚本里用 `os.path.join(ROOT, ...)`）。

### 3.4 资源路径与 `sys._MEIPASS`
- onefile 模式下 `__file__` 不在真实磁盘目录；所有资产路径统一用 `getattr(sys, "_MEIPASS", <源码目录>)` 拼 `assets/...`。

## 4. Windows 编码与 IPC

### 4.1 管道输出是 cp936，中文路径被破坏
- **现象**：Rust 以 UTF-8 解码 stdout 得到乱码，读取预览图报“系统找不到指定的路径”。
- **修复**：`gen.py` 启动时 `sys.stdout.reconfigure(encoding="utf-8")`；同时新增 `--result-file` 写 UTF-8 JSON 交接路径，宿主优先读文件。

### 4.2 启动生成器时隐藏控制台
- Windows 下用 `CommandExt::creation_flags(0x0800_0000)`（CREATE_NO_WINDOW），避免每次生成闪黑框。

## 5. Tauri / GNU 工具链

### 5.1 Git Bash 的 `link.exe` 抢占 MSVC 链接器
- **现象**：`link: extra operand '...rcgu.o'`。
- **修复**：固定 `x86_64-pc-windows-gnu` 目标 + MinGW gcc 链接，构建脚本把 `*Git\usr\bin*` 从 PATH 移除并设置 `RUSTUP_TOOLCHAIN=stable-x86_64-pc-windows-gnu`。

### 5.2 `WebView2Loader.dll` 必须随 exe 分发
- **现象**：用户双击报“找不到 WebView2Loader.dll”。
- **修复**：便携包同时包含 exe 与 `WebView2Loader.dll`；`package.py` 打 zip 时一并打入；使用说明明确要求同目录。

### 5.3 `cargo build` 直接构建会连 devUrl
- **修复**：`Cargo.toml` 的 `default = ["custom-protocol"]`，确保直接 cargo build 也内嵌前端资源。

### 5.4 自定义无边框窗口权限
- Tauri 2 需要在 capabilities 显式允许 `core:window:allow-minimize/toggle-maximize/close/start-dragging`，否则窗口按钮无效；文件夹选择需 `dialog:default`。

## 6. 前端与交互

### 6.1 隐藏 checkbox 聚焦导致整页“卡死”
- **现象**：真实鼠标点击「同时生成支付宝账单」开关后，标题栏被推出视口、页面下方大面积空白、无法滚动和关闭（CDP 的 JS `.click()` 不复现）。
- **原因**：checkbox 使用 `position:absolute; opacity:0`，点击 label 后浏览器聚焦该输入框并自动滚动最近的 `overflow:hidden` 祖先 `.app`，把整个布局向上滚走。
- **修复**：checkbox 改为 `appearance:none` 直接绘制成可见开关（不再隐藏/绝对定位）；`.app`、`html/body` 使用 `overflow: clip` 禁止容器被滚动。真实鼠标事件回归通过。

### 6.2 画布滚轮缩放不生效
- 图片设 `pointer-events: none`，由容器统一处理 wheel / mousedown；Vue 用 `@wheel.prevent` 阻止页面滚动。拖动平移在 window 上监听 mousemove/mouseup，卸载时移除。

### 6.3 ZIP 模式预览与文件清理顺序
- 生成器先把文件写入输出目录并打 ZIP（结果含 zip 路径）；Rust 读取 PNG 字节转 base64 后，再删除散落的 PDF/PNG/账单文件，避免“预览还没读文件就没了”。CLI 直接运行时保留散落文件（Rust 才负责清理）。

### 6.4 独立账单金额自动负号
- 后端在正则校验后若金额不以 `-` 开头则补 `-`；历史摘要也做同样展示处理。

### 6.5 历史与表单联动
- 历史记录成功生成时的 `mode/platform/form` 快照；带入时先恢复 `forms[platform]`，再切 `mode/platform`，并重置预览缩放与结果。开始时间 watcher 只更新“空值或仍等于旧自动值”的行，不覆盖用户手动改过的时间。

### 6.6 构建期版本号注入
- Vite `define` 读取 `package.json` 注入 `__APP_VERSION__`，弹窗显示无需额外 IPC；Rust 侧 `GEN_VERSION` 用 `CARGO_PKG_VERSION`，版本变化会触发重新释放内嵌生成器 exe。

## 7. 数据脱敏

- 开源前扫描并替换了文档/注释中的真实手机号与地址示例，统一改为虚拟数据（`13800138000`、示例大厦 A 座 / 示例广场 B 座）。
- 本地路径、构建产物、测试输出、node_modules、target 全部通过 `.gitignore` 排除；冒烟脚本使用 `tempfile` 临时目录，不依赖任何本机绝对路径。
