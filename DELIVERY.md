# 交付清单

## 已交付

- 可启动本地工具：`run_local.ps1`
- 显式标识检测：OCR + 常见标识词规则 + 角落候选提示
- 隐式标识写入与读取：PNG 文本块、JPEG EXIF UserComment
- 作品素材来源登记：本地 JSON 保存、UTF-8 CSV 导出
- 页面内使用说明：`验收说明` tab
- 5 张关键截图：`screenshots/01-home.png` 至 `screenshots/05-guide.png`

## 验收证据

- 20 张图片自测脚本：`scripts/self_test_20.py`
- 自测报告：运行脚本后生成 `data/validation_20/report.json`
- 30 张公开网络图片批量测试：`scripts/web_batch_test.py`
- 网络批量测试报告：`data/validation_web_30/report.json`，本次显式标识判断 30/30，隐式元数据判断 30/30
- 网络图片来源登记和导出证据：`data/validation_web_30/registry.json`、`data/validation_web_30/AIGC作品素材登记-web30.csv`
- 元数据读回：页面“写入并下载副本”后用“读取当前元数据”核验 `AIGC_Provenance`
- 登记表导出：作品登记页“导出 CSV”，文件名为 `AIGC作品素材登记.csv`

## 设计约束

页面采用 12px 栅格间距、低饱和青绿色和灰白底色、无 Emoji、线性 CSS 图标、等宽数字字体。顶部吸附，结果页保留工具上下文。页面文案只保留业务动作、状态和验收数据。
