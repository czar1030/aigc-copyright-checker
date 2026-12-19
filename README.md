# AIGC 作品标识版权自查工具

这是一个本地离线 Web 工具，面向 AIGC 图片发布前自查。项目围绕三个验收功能组织。

1. **检查显式 AI 标识**。上传 PNG、JPG 或 JPEG，OCR 识别“豆包生成”“即梦生成”“AI生成”“人工智能生成”“AIGC”“AI-generated”等常见可见标识词，并结合角落文字候选给出“已发现 / 疑似 / 未发现”。
2. **写入和读取隐式标识**。PNG 写入 `AIGC_Provenance` 文本块，JPEG 写入 EXIF `UserComment`。写入生成新副本，不覆盖原图，副本可再次读回。
3. **登记作品素材来源**。登记作品、创作者、素材来源、许可状态、自查结论和备注，数据保存在 `data/registry.json`，可导出 UTF-8 CSV。

## 项目形态

这是一个运行在本机的本地网站，不依赖外部云服务。

- **前端**：`templates/index.html`、`static/app.css`、`static/app.js`，负责页面布局、上传交互、结果展示和登记表操作。
- **后端**：`app.py` 提供 Flask 页面和接口，负责 OCR 显式标识检查、PNG/JPEG 元数据读写和 CSV 导出。
- **数据存储**：登记记录以本机 SQLite 数据库 `data/registry.sqlite3` 为主存储，应用启动时自动建表。另写入同内容的 `data/registry.json` 人类可读镜像，便于备份、查看和旧脚本兼容。两者都只在本机保存，不上传云端，也不需要单独安装数据库服务。
- **数据持久化**：保存登记后重启 Flask 服务，记录仍从 SQLite 读回。导出接口从数据库读取当前记录并生成 UTF-8 CSV。

## 模型、依赖与引用

- **显式标识识别**：使用 `rapidocr_onnxruntime` 的 RapidOCR 本地 OCR 推理，模型文件由该 Python 包首次安装时提供。图片不会发送到第三方 API。OCR 不可用时，工具仍可完成元数据读写和来源登记。
- **图像处理**：使用 Pillow 读取和写入 PNG 文本块、JPEG EXIF，使用 OpenCV / NumPy 做角落候选检测。
- **Web 框架**：使用 Flask 提供本机页面和接口，登记数据库使用 Python 标准库 `sqlite3`。
- **项目与规范链接**：RapidOCR 项目见 [RapidAI/RapidOCR](https://github.com/RapidAI/RapidOCR)，Pillow 文档见 [pillow.readthedocs.io](https://pillow.readthedocs.io/)，Flask 文档见 [flask.palletsprojects.com](https://flask.palletsprojects.com/)，SQLite 文档见 [sqlite.org/docs.html](https://sqlite.org/docs.html)。AIGC 标识背景以[国家网信办官网](https://www.cac.gov.cn/)发布的法规政策为准，项目只做技术自查，不替代法律意见。
- **测试素材来源**：`data/validation_web_30/` 和 `data/validation_web_60_new/` 中的网络底图由 [Picsum Photos](https://picsum.photos/) 测试接口生成，报告内保留来源地址；`素材/` 是本项目准备的本地演示副本。

## 启动

从 GitHub 获取项目：

```powershell
git clone https://github.com/czar1030/aigc-copyright-checker.git
cd aigc-copyright-checker
```

也可以在仓库页面选择“Code > Download ZIP”，解压后进入项目目录。

在 PowerShell 中运行：

```powershell
cd aigc-copyright-checker
python -m pip install -r requirements.txt
.\run_local.ps1
```

浏览器打开 `http://127.0.0.1:8766`。项目目录可以放在桌面、下载目录或任意本地路径。

页面已适配手机窄屏。导航、上传区、检查结果和登记表会自动转为单列，登记表在窄屏下保留横向滚动。顶部“深色 / 浅色”按钮支持手动切换，选择会保存在当前浏览器；首次打开时会跟随系统主题。

## 5 分钟演示

1. 点击“带显式标识”，开始检查，展示命中词和图片信息。
2. 点击“带隐式标识”，点击“读取当前元数据”，展示 `AIGC_Provenance`。
3. 在 JSON 框填写生成者、来源和时间，点击“写入并下载副本”，再选择副本读回。
4. 打开“作品登记”，填写来源和许可，保存后点击“导出 CSV”。
5. 打开“验收说明”，说明人工复核边界和禁止去标识红线。

## 自测

运行 20 张确定性样例测试：

```powershell
python .\scripts\self_test_20.py
```

报告写入 `data/validation_20/report.json`。样例由程序绘制，10 张含明显“AI生成内容 / 人工智能生成”文字，10 张不含 AI 标识。现场图片仍应按工具提示人工复核。

## 网络图片批量测试

如需复跑 30 张公开网络图片测试：

```powershell
python .\scripts\web_batch_test.py
```

脚本从 Picsum Photos 下载 30 张图片，生成 10 张带显式标识的测试图，为 10 张图片写入隐式元数据，并将 30 条来源登记写入独立测试目录。报告、登记 JSON 和 CSV 位于 `data/validation_web_30/`，不会覆盖生产登记表。

生成桌面人工测试素材：

```powershell
python .\scripts\prepare_desktop_materials.py
```

脚本会使用新的网络图片种子，先完成检测，再将三组各 10 张的文件复制到桌面 `素材` 文件夹。

第二轮 60 张网络图片测试：

```powershell
python .\scripts\web_batch_test_60.py
python .\scripts\revalidate_web_60.py
```

第二轮使用新的图片种子，每类 20 张，报告和 CSV 位于 `data/validation_web_60_new/`。

## 边界

本工具只做标识检查、元数据读写和来源登记，不提供移除、遮挡或改写他人标识的功能。未发现显式标识不等于作品一定不是 AI 生成，结果不替代发布平台或法律审核。
