import os
import json
import base64
import requests
import re
import ast
import time
from tqdm import tqdm

# --- 1. 依赖库 ---
try:
    from json_repair import repair_json

    HAS_JSON_REPAIR = True
except ImportError:
    HAS_JSON_REPAIR = False
    print("【建议】运行 pip install json_repair 以提升稳定性")

# --- 2. 配置 ---
OCR_API_URL = "http://192.168.24.220:31998/v1/services/ocr"
LLM_API_URL = "http://192.168.24.222:31998/v1/chat/completions"
LLM_MODEL = "qwen3-14b-910b-bf16"
IMAGE_FOLDER = "./receipt"
OUTPUT_FILE = "extraction_results.json"
MAX_RETRIES = 3  # 最大重试次数

session = requests.Session()
session.headers.update({
    'User-Agent': 'PostmanRuntime-ApipostRuntime/1.1.0',
    'Connection': 'keep-alive',
    'Content-Type': 'application/json'
})


# --- 3. 排序辅助函数 (核心新增) ---
def natural_sort_key(s):
    """
    自然排序键生成器
    将 "receipt_10.png" 转换为 [..., 10, ...] 以便正确排序
    """
    import re
    # 将字符串中的数字部分转换为整数，非数字部分保持小写
    return [int(text) if text.isdigit() else text.lower()
            for text in re.split(r'(\d+)', s)]


# --- 4. 功能函数 ---

def encode_image_to_base64(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


def clean_ocr_text(ocr_json):
    """清洗OCR结果"""
    lines = []
    try:
        if isinstance(ocr_json, dict):
            if "rec_text" in ocr_json: return "\n".join(ocr_json["rec_text"])
            for val in ocr_json.values(): lines.append(clean_ocr_text(val))
        elif isinstance(ocr_json, list):
            for item in ocr_json:
                if isinstance(item, list) and len(item) >= 2:
                    val = item[1]
                    if isinstance(val, (list, tuple)):
                        lines.append(str(val[0]))
                    else:
                        lines.append(clean_ocr_text(item))
                elif isinstance(item, str):
                    lines.append(item)
                else:
                    lines.append(clean_ocr_text(item))
        elif isinstance(ocr_json, str):
            return ocr_json
        return "\n".join([line for line in lines if line.strip()])
    except:
        return str(ocr_json)[:3000]


def call_ocr_api(image_base64):
    for _ in range(3):  # OCR 自身重试
        try:
            resp = session.post(OCR_API_URL, json={"model_name": "pp-ocrv5", "image": image_base64}, timeout=30)
            if resp.status_code == 200:
                return clean_ocr_text(resp.json())
        except:
            time.sleep(1)
    return ""


def call_llm_api(ocr_text, filename):
    system_prompt = """你是一个发票数据提取专家。
    请提取: item_name, quantity, unit, unit_price, total_amount。

    【核心辨析规则】：
    1. 价税合计 (total_amount) vs 金额:
       - 必须提取“价税合计（小写）”或“Total Amount”。
       - 严禁提取“金额”或“不含税金额”。通常 [价税合计] > [金额]。

    2. 数量 (quantity) vs 税率/折扣:
       - 数量通常是正整数。
       - 严禁提取百分数（如 13%）。
       - 严禁提取负数（如 -10.00）。

    3. 货物名称 (item_name):
       - 提取完整名称，包含星号。

    【One-Shot 示例】：
    输入OCR: "*运输服务*客运费 数量:1 单价:200 金额:200 税率:3% 税额:6 价税合计:206"
    正确输出: {"item_name": "*运输服务*客运费", "quantity": "1", "unit": "", "unit_price": "200", "total_amount": "206"}

    直接输出 JSON，不要有 <think> 过程。
    """

    if len(ocr_text) > 5000: ocr_text = ocr_text[:5000] + "..."

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"文件名: {filename}\nOCR:\n{ocr_text}\n\nJSON:"}
        ],
        "temperature": 0.1,
        "max_tokens": 4096,
        "stream": False
    }

    try:
        resp = session.post(LLM_API_URL, json=payload, timeout=120)
        if resp.status_code != 200: return None

        res_json = resp.json()

        # 兼容两种格式：直接返回 或 包裹在 data 里
        if 'choices' in res_json:
            choices = res_json['choices']
        elif 'data' in res_json and 'choices' in res_json['data']:
            choices = res_json['data']['choices']
        else:
            return None  # 结构不对，视为失败

        content = choices[0]['message']['content']
        content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
        content = content.replace("```json", "").replace("```", "").strip()

        start = content.find('{')
        if start == -1: return None

        json_str = content[start:]

        try:
            if HAS_JSON_REPAIR: return repair_json(json_str, return_objects=True)
            return json.loads(json_str)
        except:
            end = json_str.rfind('}')
            if end != -1:
                try:
                    return json.loads(json_str[:end + 1])
                except:
                    pass
            return None
    except:
        return None


def clean_currency_field(value):
    if value is None: return ""
    s = str(value).strip()
    s = s.replace('￥', '').replace('¥', '').replace('元', '').replace(',', '')
    return s


def main():
    if not os.path.exists(IMAGE_FOLDER): return
    files = [f for f in os.listdir(IMAGE_FOLDER) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]

    # --- 1. 处理前排序：让进度条看起来是顺序的 (receipt_1, receipt_2...) ---
    files.sort(key=natural_sort_key)

    print(f"开始处理 {len(files)} 张图片 (已按自然顺序排序)...")

    results = []

    pbar = tqdm(files)
    for filename in pbar:
        img_path = os.path.join(IMAGE_FOLDER, filename)

        # OCR
        ocr_text = call_ocr_api(encode_image_to_base64(img_path))
        if not ocr_text: continue

        # LLM (Retry)
        data = None
        for attempt in range(MAX_RETRIES):
            data = call_llm_api(ocr_text, filename)
            if data and isinstance(data, (dict, list)): break
            pbar.set_description(f"Retrying {filename} ({attempt + 1}/{MAX_RETRIES})")
            time.sleep(2)

        if not data: continue

        # Wash
        if isinstance(data, list): data = data[0] if len(data) > 0 else {}
        if not isinstance(data, dict): continue

        item_name = str(data.get("item_name", "")).strip()
        quantity = clean_currency_field(data.get("quantity", ""))
        unit_price = clean_currency_field(data.get("unit_price", ""))
        total_amount = clean_currency_field(data.get("total_amount", ""))
        unit = str(data.get("unit", "")).strip()

        if '￥' in unit or '¥' in unit: unit = ""
        if '%' in quantity or '-' in quantity: quantity = ""
        if '-' in total_amount: total_amount = ""

        formatted_item = {
            "filename": filename,
            "item_name": item_name,
            "quantity": quantity,
            "unit": unit,
            "unit_price": unit_price,
            "total_amount": total_amount
        }
        results.append(formatted_item)
        pbar.set_description(f"Processing")

    # --- 2. 结果重排序：确保 JSON 输出是严格有序的 ---
    # 即使处理过程中有多线程或重试打乱了顺序，这一步也会强制纠正回来
    print("正在对结果进行最终排序...")
    results.sort(key=lambda x: natural_sort_key(x['filename']))

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=4)

    print(f"完成。结果已保存至 {OUTPUT_FILE} (顺序已校正)")
    print(f"成功提取: {len(results)}/{len(files)}")


if __name__ == "__main__":
    main()
