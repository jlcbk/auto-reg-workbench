# std-pdf-to-markdown (WorkBuddy 独立技能包)

将技术标准、扫描版 PDF、断链 CMap 乱码 PDF 及复杂二维表格文档高质量转化为出版级 Markdown 的独立工具与 WorkBuddy Skill。

## 核心特性
- **动态分片 OXR-1.0 视觉解析**：严格按 `≤ 7.5 MB/片` 且 `≤ 10 页` 自动装箱；单页超大彩扫图自动 `200 DPI` JPEG 压缩；支持单片级断点续传与 `code 1133` 自动退避重试。
- **插图全量离线化**：自动下载所有 OXR 云端临时 PNG 至本地 `assets/`，并解包 HTML 表格内联 `base64` 图片，彻底杜绝链接过期与文件膨胀。
- **12 项实战精修规则（D01～D12）**：去水印与目次、修复块公式 `$$` 奇偶与嵌套、HTML 表格公式工程化、`<sub>`/`<sup>` 变量下标与 `a～z`/数字脚注还原、表底长注释外提整行展示与去重、国标 1～4 级标题层级规范化。
- **P2 自动质量探针**：一键扫描 A 类图文表漏图、B 类异常空表、C 类漏表、D 类公式残余。
- **可选 MinerU 离线工程图库**：配置 `MINERU_API_TOKEN` 后可附加 `--with-mineru` 提取高清曲线/标志牌离线图库。

## WorkBuddy 导入方式
1. 直接将同目录下的 `std-pdf-to-markdown-workbuddy.zip`（或本整个文件夹打包）导入 WorkBuddy 的技能管理面板；
2. 在运行环境中安装唯一 Python 依赖：
   ```bash
   pip install -r requirements.txt
   ```
3. 直接在 WorkBuddy 对话中发送 PDF 路径并说「用 std-pdf-to-markdown 把这份标准转成高质量 Markdown」即可。

## 命令行直接使用
```bash
# 单文件转化
python scripts/convert_pdf_to_md.py --input ./GB_1589-2016.pdf --output ./out

# 文件夹批量转化（自动断点续传）
python scripts/convert_pdf_to_md.py --input ./pdfs --output ./out

# 仅跑 P2 质量体检
python scripts/probe_quality.py --input ./out
```
