# 报销零花钱 · Expense Studio

高德 / 滴滴行程单 + 支付宝「账单详情」截图的 Windows 桌面生成工具。
Tauri 2 + Vue 3 + Vite 前端，Python（PyMuPDF / Pillow / fontTools）生成核心，打包成单文件便携版 exe。

> 仓库地址：<https://github.com/upchr/expense-studio>  
> 当前版本：v1.6.0（Windows 10 / 11 64 位）

## 界面预览

**行程单（高德 · 深色）**

![行程单-高德-深色](docs/screenshots/app-itinerary-gaode.png)

**行程单（高德 · 浅色）**

![行程单-高德-浅色](docs/screenshots/app-itinerary-light.png)

**行程单（滴滴 · 橙色主题）**

![行程单-滴滴](docs/screenshots/app-itinerary-didi.png)

**支付账单（滴滴 · 浅色）**

![支付账单-滴滴](docs/screenshots/app-bill-light.png)

> 截图中的手机号 `13800138000`、地点「示例大厦 A 座 / 示例广场 B 座」及输出路径均为虚拟示例，仓库不含任何真实用户数据。

## 功能

- **行程单**：空白模板 + 表单数据 → 高德 / 滴滴行程单 PDF + 150 DPI PNG
  - 1–10 行行程动态增删、自动计算合计与笔数
  - 时间精度可选「到分 / 到秒」单选框（高德、滴滴都有）：高德起止默认到秒、行程明细默认到分；滴滴默认全部到分；切换时日期控件自动在「不显示秒 / 显示秒」间切换
  - 滴滴自动计算星期
  - 时间校验：结束不得早于开始；每行上车时间必须在起止范围内；新增行默认取行程开始时间
- **支付账单**：独立生成支付宝账单详情 PNG
  - 高德打车：金额 / 支付时间 / 乘车时间
  - 滴滴出行：金额 / 支付时间
  - 金额支持填 `23.45` 或 `-23.45`，自动按支出显示 `-23.45`
- **行程单 + 支付账单**：勾选后同时生成对应渠道账单截图
  - 金额取行程单合计，支付时间 = 行程截止 / 下车时间 + 随机 0–5 分钟
  - 滴滴行程单没有截止时间，需手动填写下车时间
  - 右侧「压缩 ZIP」可选：打包 PDF、PNG（及账单 PNG）为一个压缩包
- **桌面体验**
  - 左侧两个模块入口（行程单 / 支付账单），页内切换高德 / 滴滴，整套主题跟随（高德蓝 / 滴滴橙）
  - 深色 / 浅色主题切换，记住上次选择
  - 数据录入 / 输出预览之间可拖动分隔条，记住宽度
  - 预览画布支持滚轮缩放（50%–400%）、放大后拖动平移、双击重置
  - 历史填入：成功生成自动记录，支持一键带入、单条删除、清空（最多 30 条）
  - 输出目录支持手动输入、系统文件夹树选择、恢复默认，并记住上次目录
  - 右上角「?」使用说明、「GitHub」开源仓库与版本号弹窗

## 目录结构

```
itinerary-studio/
├── generator/                 # Python 生成核心（被 PyInstaller 打包进 exe）
│   ├── gen.py                 # 统一入口：gaode / didi / bill_gaode / bill_didi
│   ├── gaode_fill.py          # 高德行程单模板填充
│   ├── didi_fill.py           # 滴滴行程单模板填充
│   ├── pdf_retype.py          # PDF 文字替换引擎（子集字体复用 / 回退 / 重排）
│   ├── bill_gen.py            # 支付宝账单模板填充（PIL 渲染）
│   ├── bill_render.py         # 账单金额/时间绘制原语（DIN + PingFang 子集）
│   └── assets/                # 空白模板 PDF、账单模板 PNG、子集字体、Noto 兜底字体
├── src/                       # Vue 3 前端（单页应用）
│   ├── App.vue                # 主界面、表单、历史、缩放、弹窗
│   └── style.css              # 深/浅主题与全部样式
├── src-tauri/                 # Tauri 2 Rust 壳
│   ├── src/main.rs            # 内嵌生成器 exe、生成/打开文件/打开链接命令
│   ├── tauri.conf.json
│   └── capabilities/default.json
├── public/                    # 图标、入口插画、模板预览图
├── scripts/
│   ├── build_gen.py           # 用 PyInstaller 构建生成器 exe
│   ├── package.py             # 组装便携 zip（exe + WebView2Loader.dll + 使用说明）
│   ├── smoke_gen.py           # 生成核心冒烟测试（23 项断言）
│   ├── smoke_ui.py            # 桌面端 CDP 冒烟测试（50 项断言）
│   ├── capture_readme_shots.py# 用 CDP 截取 README 界面预览图（脱敏）
│   ├── make_assets.py         # 从系统可变字体生成 Noto Light 实例
│   └── make_icon.py           # 生成应用图标
├── docs/
│   ├── ARCHITECTURE.md        # 架构、数据流、实现思路
│   ├── PITFALLS.md            # 踩坑记录与修复方案
│   └── screenshots/           # README 界面预览图（脱敏后的真实截图）
├── 使用说明.txt               # 便携包说明（应用内「?」弹窗读取同一文件）
├── build-gnu.ps1              # Windows GNU 工具链 + MinGW 构建脚本
├── README.md
└── LICENSE
```

## 快速使用

1. 从 [Releases](https://github.com/upchr/expense-studio/releases) 下载 `expense-studio-v1.6.0-portable.zip`（或自行构建）。
2. 完整解压，确保 `报销零花钱.exe` 与 `WebView2Loader.dll` 在同一目录。
3. 双击 `报销零花钱.exe`，在应用内点右上角「?」查看完整图文步骤（与 `使用说明.txt` 内容一致）。
4. 系统要求：Windows 10/11 64 位；需要系统 WebView2 Runtime（Win11 自带，Win10 多数随 Edge 已有）。

## 从源码构建

### 依赖

- Windows 10/11 x64
- Node.js 20+ / npm
- Python 3.10+ 与依赖：`pymupdf fonttools pillow pyinstaller`
- Rust（`stable-x86_64-pc-windows-gnu` 工具链）+ MinGW-w64（WinLibs，`x86_64-w64-mingw32-gcc`）
- Tauri CLI 随 `npm install` 安装

### 命令

```powershell
# 1. 安装前端依赖
npm install

# 2. 构建 Python 生成核心（输出 build/gen/itinerary_gen.exe）
python -I scripts\build_gen.py

# 3. 构建前端
npm run build

# 4. 构建 Tauri 壳（GNU 工具链 + MinGW）
powershell -ExecutionPolicy Bypass -File build-gnu.ps1

# 5. 复制产物并打便携 zip
copy src-tauri\target\x86_64-pc-windows-gnu\release\itinerary-studio.exe release\报销零花钱.exe
copy src-tauri\target\x86_64-pc-windows-gnu\release\WebView2Loader.dll release\
python -I scripts\package.py
```

> `build-gnu.ps1` 会自动寻找 winget 安装的 WinLibs MinGW，也可通过环境变量 `MINGW_BIN` 指定 `mingw64\bin`。

## 冒烟测试

### 生成核心

```powershell
python -I scripts\smoke_gen.py
```

覆盖：独立账单（自动负号）、高德/滴滴行程单、`--with-bill`、`--zip`、账单随机时间（0–300 秒）、缺少下车时间拦截、起止/明细时间校验、到分/到秒精度输出。共 23 项断言。

### 桌面端 UI（CDP）

```powershell
pip install websocket-client

$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=9225"
Start-Process .\release\报销零花钱.exe
python -I scripts\smoke_ui.py
```

覆盖：标题/入口图、使用说明弹窗、开源仓库弹窗、明暗主题、分栏拖拽、时间精度单选框与日期控件切换、高德+账单+ZIP、时间校验、滴滴下车时间提示、独立账单、历史带入/删除/清空、画布缩放等。共 50 项断言。

## 发版（Git tag → GitHub Actions）

资产由 CI 构建并上传，不需要手动上传 Release 附件：

1. 同步版本号：`package.json`、`src-tauri/Cargo.toml`、`src-tauri/tauri.conf.json`、`使用说明.txt`。
2. 提交并推送 `main`。
3. 打 tag 并推送：`git tag v1.6.0 && git push origin v1.6.0`。
4. `.github/workflows/release.yml` 在 `windows-latest` 上自动：
   - 安装 Python / Node / Rust GNU / MinGW
   - 构建 `itinerary_gen.exe`、前端、Tauri 壳
   - 运行 `scripts/smoke_gen.py`
   - 打便携 zip，复制为 ASCII 资产名 `expense-studio-v<version>-portable.zip`，生成 `SHA256SUMS.txt`
   - 创建 **draft Release** 并上传资产（可在 Actions 页面查看构建日志）
5. 检查资产无误后在 GitHub Release 页面点击 **Publish release** 发布。

> 也支持在 Actions 页面手动 `Run workflow`（只构建并上传 artifact，不建 Release）。
> 标签版本必须与 `package.json` 的 `version` 一致，否则构建会直接失败。

## 实现思路与踩坑

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：整体架构、生成器 IPC 协议、PDF 字体复用与模板几何、账单渲染、打包链路。
- [docs/PITFALLS.md](docs/PITFALLS.md)：开发中踩过的坑（PDF 子集字体、CIDToGIDMap、资源名冲突、PyInstaller 重依赖、中文管道编码、WebView2Loader.dll、隐藏 checkbox 聚焦滚动、ZIP 清理等）与对应修复。

## 数据与隐私

- 仓库内**不包含任何真实用户数据**：默认输入框为空，示例数据全部为虚拟数据（手机号 `13800138000`、示例大厦 A 座 / 示例广场 B 座等）。
- 软件离线运行，不上传任何数据；主题、历史、分栏宽度、输出目录只保存在本机应用数据中。
- 空白模板与品牌标识（高德 / 滴滴 / 支付宝）归各自权利人所有，仅用于本地模板排版；第三方依赖与字体许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## License

[MIT](LICENSE)
