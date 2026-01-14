# 🧾 Receipt Extraction System (智能发票结构化提取系统)

> 基于 **PaddleOCR** 与 **Qwen-14B 大模型** 的高并发、高精度票据结构化提取解决方案。

本项目旨在解决非结构化发票图像到标准化结构数据的转换难题。通过“OCR + LLM”的流水线设计，配合多线程并发与强逻辑后处理，实现了对复杂发票（多商品明细、折扣行、加油票据等）的精准提取。

---

## 🚀 项目亮点

*   **⚡ 高并发吞吐**：利用 `ThreadPoolExecutor` 实现多线程并发提取，相比单线程速度提升 4-5 倍。
*   **🧠 混合纠错机制**：
    *   **Expert Prompt**：包含 One-Shot 示例的专家级提示词，精准区分税率、数量与金额。
    *   **逻辑自洽性校验**：通过 Python 后处理自动修正“数量/单价颠倒”、“单位误填”等常见 LLM 幻觉。
    *   **鲁棒性清洗**：自动过滤折扣负数行、去重重复抓取的商品明细。
*   **🛡️ 容错与兜底**：
    *   集成 `json_repair` 自动修复大模型截断或格式错误的 JSON。
    *   智能重试机制（Max Retries），确保网络波动不丢单。
    *   兼容多层级 API 响应结构（直接返回或嵌套 data 字段）。
*   **📊 闭环评估**：提供智能评估脚本，支持数值模糊比对（如 `12.0` == `12`），自动计算准确率。

## 🛠️ 技术栈

*   **核心语言**: Python 3.9+
*   **OCR 引擎**: PaddleOCR (v5) - 通过 HTTP API 调用
*   **LLM 模型**: Qwen3-14B-910B-bf16 (华为昇腾优化版) - 通过 HTTP API 调用
*   **关键库**: `requests`, `pandas`, `json_repair`, `concurrent.futures`

---

## 📂 项目结构

```text
Receipt_extraction/
├── images/                 # 存放待处理的发票图片 (.png, .jpg)
├── main.py                 # 核心主程序：执行并发提取、清洗、保存
├── evaluate.py             # 评估脚本：比对提取结果与 Excel 标准答案
├── debug.py                # 调试脚本：单张图片测试 OCR 和 LLM 连接
├── convert_excel.py        # 工具脚本：将 Excel 答案转换为 JSON
├── requirements.txt        # 依赖库列表
└── README.md               # 项目说明文档
```

## ⚙️ 快速开始

### 1. 环境准备

安装所需的 Python 依赖库：

```bash
pip install requests pandas openpyxl tqdm json_repair
```

### 2. 配置接口地址

打开 `main.py`，根据你的实际服务地址修改配置项：

```python
# main.py
OCR_API_URL = "http://192.168.xx.xx:xxxx/v1/services/ocr"
LLM_API_URL = "http://192.168.xx.xx:xxxx/v1/chat/completions"
LLM_MODEL = "qwen3-14b-910b-bf16"
MAX_WORKERS = 4  # 根据显存大小调整并发数 (建议 2-5)
```

### 3. 运行提取

将发票图片放入 `images/` 文件夹，然后运行：

```bash
python main.py
```

程序将显示进度条，完成后生成 `extraction_results.json`，其中包含提取的结构化数据及处理耗时。

### 4. 评估准确率

准备好标准答案 Excel 文件（如 `receipts_data.xlsx`），运行：

```bash
python evaluate.py
```

该脚本会输出详细的字段级比对报告及最终准确率。

---

## 🔍 核心逻辑说明

### 1. 字段定义
| 字段名 | 说明 | 提取规则 |
| :--- | :--- | :--- |
| **item_name** | 货物名称 | 保留星号，去除乱码。 |
| **quantity** | 数量 | 默认为 "1"。针对加油发票允许小数；严禁百分数。 |
| **unit** | 单位 | **严禁脑补**。图上没写则留空。 |
| **unit_price** | 单价 | 保留原有精度。 |
| **total_amount** | 价税合计 | 提取整张发票的**总合计**金额（即使是多行明细）。 |

### 2. 特殊场景处理
*   **多商品发票**：支持输出 JSON List，将一张图片拆分为多条明细记录。
*   **折扣行处理**：自动识别并忽略金额为负数的折扣行，或在后处理中过滤。
*   **加油站发票**：检测到“升”或“汽油”时，放宽对小数数量的限制，并根据数值大小自动纠正数量与单价填反的问题。

---

## ❓ 常见问题 (Troubleshooting)

**Q1: 运行 `main.py` 报错 "LLM 返回结构异常"？**
*   这通常是因为 API 返回格式不同（如嵌套了 `data` 字段）。本项目代码已做兼容处理，请确保使用最新版 `main.py`。
*   也可以运行 `python debug.py` 对单张图片进行接口连通性测试。

**Q2: 出现 "EXTRACTION_FAILED"？**
*   检查 OCR 服务是否识别出了文字。
*   检查 LLM 服务是否因并发过高导致显存溢出（OOM）。尝试降低 `MAX_WORKERS`。

**Q3: 准确率偏低？**
*   检查 `evaluate.py` 中的 Excel 列名映射是否与你的 Excel 文件一致。
*   某些手写体或模糊图片 OCR 失败属于正常现象。

---

## 📝 输出示例

```json
[
    {
        "filename": "receipt_16.png",
        "item_name": "*家用清洁电器具*米家除螨仪",
        "quantity": "1",
        "unit": "台",
        "unit_price": "166.42",
        "total_amount": "545.75",
        "processing_time": "35.2s"
    },
    {
        "filename": "receipt_16.png",
        "item_name": "*衡器*小米体脂秤2",
        "quantity": "1",
        "unit": "台",
        "unit_price": "87.61",
        "total_amount": "545.75",
        "processing_time": "35.2s"
    }
]
```
```