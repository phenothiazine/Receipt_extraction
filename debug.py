import requests
import base64
import os
import json
import re

# --- 配置 ---
OCR_API_URL = "http://192.168.24.220:31998/v1/services/ocr"
LLM_API_URL = "http://192.168.24.222:31998/v1/chat/completions"
LLM_MODEL = "qwen3-14b-910b-bf16"
IMAGE_FOLDER = "./receipt"


def encode_image_to_base64(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')


def debug_run():
    # 1. 找一张存在的图片
    files = [f for f in os.listdir(IMAGE_FOLDER) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
    if not files:
        print("没有找到图片")
        return
    filename = files[0]  # 取第一张图片测试
    # filename = "receipt_37.png" # 指定测试某张图
    filepath = os.path.join(IMAGE_FOLDER, filename)

    if not os.path.exists(filepath):
        print(f"文件不存在: {filepath}")
        return

    print(f"正在测试图片: {filename}")
    print("-" * 50)

    # 2. 测试 OCR
    print("1. 正在调用 OCR...")
    ocr_text = ""
    try:
        img_b64 = encode_image_to_base64(filepath)
        ocr_resp = requests.post(OCR_API_URL, json={"model_name": "pp-ocrv5", "image": img_b64}, timeout=30)
        print(f"   OCR 状态码: {ocr_resp.status_code}")

        if ocr_resp.status_code == 200:
            # 简单清洗一下 OCR 结果，模拟 main.py 的行为
            raw_json = ocr_resp.json()

            def get_text_recursive(data):
                texts = []
                if isinstance(data, dict):
                    if "rec_text" in data: return "\n".join(data["rec_text"])
                    for v in data.values(): texts.append(get_text_recursive(v))
                elif isinstance(data, list):
                    for v in data: texts.append(get_text_recursive(v))
                elif isinstance(data, str):
                    return data
                return "\n".join([t for t in texts if t])

            ocr_text = get_text_recursive(raw_json)
            print(f"   OCR 成功，提取后文本长度: {len(ocr_text)}")

            # 截断模拟
            if len(ocr_text) > 5000:
                ocr_text = ocr_text[:5000] + "..."
                print("   (文本过长已截断)")
        else:
            print(f"   OCR 失败内容: {ocr_resp.text}")
            return
    except Exception as e:
        print(f"   OCR 连接异常: {e}")
        return

    # 3. 测试 LLM
    print("-" * 50)
    print("2. 正在调用 LLM...")

    # 模拟 v11.0 的 Prompt
    system_prompt = """你是一个发票明细提取专家。任务：提取发票中的【所有】有效商品明细行。
    输出格式: [{"item_name": "...", "quantity": "...", "unit": "...", "unit_price": "...", "total_amount": "..."}]
    直接输出 JSON。
    """

    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"File:{filename}\nOCR:\n{ocr_text}\n\nJSON Output:"}
        ],
        "temperature": 0.1,
        "max_tokens": 4096,
        "stream": False
    }

    try:
        llm_resp = requests.post(LLM_API_URL, json=payload, timeout=180)
        print(f"   LLM 状态码: {llm_resp.status_code}")

        if llm_resp.status_code != 200:
            print(f"❌ LLM 返回错误: {llm_resp.text}")
        else:
            res_json = llm_resp.json()

            # --- 关键修复：兼容 'data' 嵌套结构 ---
            if 'choices' in res_json:
                choices = res_json['choices']
            elif 'data' in res_json and 'choices' in res_json['data']:
                choices = res_json['data']['choices']
            else:
                print(f"❌ LLM 返回结构异常 (找不到 choices): {res_json}")
                return

            content = choices[0]['message']['content']
            print("✅ LLM 返回成功!")

            # 清洗 <think>
            clean_content = re.sub(r'<think>.*?(?:</think>|$)', '', content, flags=re.DOTALL).strip()
            print("\n--- 模型最终回复 (前300字符) ---")
            print(clean_content[:300])
            print("------------------------------")

    except Exception as e:
        print(f"❌ LLM 连接异常: {e}")


if __name__ == "__main__":
    debug_run()