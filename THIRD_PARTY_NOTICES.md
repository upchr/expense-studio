# 第三方组件与素材说明

本项目自身代码与原创素材采用 MIT 许可（见 `LICENSE`）。以下第三方组件/素材受各自许可约束：

## 运行依赖（打包进生成器）

| 组件 | 用途 | 许可 |
|---|---|---|
| PyMuPDF / MuPDF | PDF 解析、redaction、字体嵌入、PNG 渲染 | AGPL-3.0（或商业许可） |
| FontTools | 字体 cmap 重建、可变字体实例化 | MIT |
| Pillow | 账单位图渲染 | MIT-CMU |
| Python | 生成器运行时 | PSF License |

> 说明：PyMuPDF 采用 AGPL-3.0；如将本软件二进制用于分发，请遵守 AGPL-3.0 或向 Artifex 获取商业许可。

## 桌面端与构建依赖

| 组件 | 许可 |
|---|---|
| Tauri 2 / tauri-plugin-dialog | MIT 或 Apache-2.0 |
| Vue 3 / Vite | MIT |
| PyInstaller | GPL-2.0（带 bootloader 例外） |
| websocket-client（仅冒烟脚本） | Apache-2.0 |

## 字体与模板素材

- **Noto Sans SC Light**（`generator/assets/NotoSansSC-Light.ttf`）：由系统可变字体实例化，SIL Open Font License 1.1。
- **空白模板**（`generator/assets/gaode_template.pdf`、`didi_template.pdf` 及 `assets/bill/templates/*.png`）：基于对应平台公开客户端界面的空白版式整理，仅用于本地模板排版；高德、滴滴、支付宝等品牌与标识归各自权利人所有。
- **内嵌字体子集**（PingFang SC / Microsoft YaHei / DIN Next LT Pro 的子集）：来自上述模板或账单参考截图，用于保持与原版一致的排版效果，字体权利归各自权利人所有。
- **入口插画**（`public/templates/entry-*.png`）：为本项目使用本地图像模型生成，随项目以 MIT 许可提供。

如果权利人认为某些模板/品牌素材不适合公开分发，请提交 issue 或联系仓库维护者处理。
