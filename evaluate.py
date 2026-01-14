import json
import pandas as pd
import os
import re

# --- 配置项 ---
EXCEL_PATH = 'receipt_label.xlsx'  # Excel 标准答案路径
JSON_PATH = 'extraction_results.json'  # 大模型预测结果路径


def normalize_filename(name):
    """文件名标准化：去除空格，统一转小写"""
    return str(name).strip().lower()


def normalize_text(text):
    """
    文本归一化处理：
    1. 转字符串并去首尾空格
    2. 统一中英文括号
    3. 去除所有内部空格 (解决OCR常见的字间距问题)
    4. 去除货币符号
    5. 去除末尾的句号/逗号 (防止OCR多读标点)
    """
    if pd.isna(text) or text is None:
        return ""

    s = str(text).strip()

    # 1. 统一括号
    s = s.replace('（', '(').replace('）', ')')
    s = s.replace('【', '[').replace('】', ']')

    # 2. 去除货币符号
    s = s.replace('￥', '').replace('¥', '').replace('元', '')

    # 3. 去除所有空格 (比较激进，但对对比发票项目名称非常有效)
    s = s.replace(' ', '').replace('\t', '')

    # 4. 去除末尾可能存在的标点 (如 "12." -> "12")
    s = s.rstrip('.,;。，')

    return s


def smart_compare(gt_val, pred_val):
    """
    智能比对函数：
    返回 True 表示匹配成功，False 表示不匹配
    """
    s_gt = normalize_text(gt_val)
    s_pred = normalize_text(pred_val)

    # 1. 直接字符串比对
    if s_gt == s_pred:
        return True

    # 2. 尝试数值比对 (处理 12 vs 12.00)
    try:
        # 如果两边都能转成数字
        f_gt = float(s_gt)
        f_pred = float(s_pred)

        # 允许 0.01 的浮点误差
        if abs(f_gt - f_pred) < 0.01:
            return True

        # 特殊处理：如果一个是整数，另一个是带.0的小数
        # (例如 Excel 读出来是 50.7, JSON 是 50.70000)
        # 上面的 abs 判断已经覆盖了大部分情况
    except ValueError:
        pass

    return False


def calculate_accuracy(excel_file, json_file):
    if not os.path.exists(excel_file) or not os.path.exists(json_file):
        print("错误：找不到 Excel 或 JSON 文件。请检查路径。")
        return

    # 1. 读取 Excel 标准答案
    # dtype=str 防止 pandas 自动把 "001" 变成 1
    df = pd.read_excel(excel_file, dtype=str)

    # 构建 Ground Truth 字典
    ground_truth = {}
    for _, row in df.iterrows():
        fname = normalize_filename(row.get('文件名', ''))
        if not fname or fname == 'nan': continue

        ground_truth[fname] = {
            'item_name': row.get('货物或应税劳务、服务名称', ''),
            'quantity': row.get('数量', ''),
            'unit': row.get('单位', ''),
            'unit_price': row.get('单价', ''),
            'total_amount': row.get('价税合计', '')
        }

    # 2. 读取 JSON 预测结果
    try:
        with open(json_file, 'r', encoding='utf-8') as f:
            pred_list = json.load(f)
    except json.JSONDecodeError:
        print("错误：JSON 文件格式损坏，无法读取。")
        return

    # 构建 Prediction 字典
    predictions = {}
    for item in pred_list:
        fname = normalize_filename(item.get('filename', ''))
        if fname:
            predictions[fname] = item

    # 3. 开始评估
    total_files = len(ground_truth)
    total_fields = 0
    correct_fields = 0

    matched_files_count = 0
    missing_files = []

    # 定义字段映射
    fields = [
        ('item_name', '货物名称'),
        ('quantity', '数量'),
        ('unit', '单位'),
        ('unit_price', '单价'),
        ('total_amount', '价税合计')
    ]

    print(f"{'文件名':<20} | {'字段':<10} | {'标准答案':<25} | {'预测结果':<25} | 状态")
    print("-" * 95)

    for fname, gt_data in ground_truth.items():
        if fname not in predictions:
            missing_files.append(fname)
            continue

        matched_files_count += 1
        pred_data = predictions[fname]

        for field_key, field_name in fields:
            total_fields += 1

            val_gt = gt_data.get(field_key, "")
            val_pred = pred_data.get(field_key, "")

            # 处理 Excel 中的 NaN
            if pd.isna(val_gt) or str(val_gt).lower() == 'nan': val_gt = ""
            if pd.isna(val_pred) or str(val_pred).lower() == 'nan': val_pred = ""

            # 执行智能比对
            if smart_compare(val_gt, val_pred):
                correct_fields += 1
            else:
                # 只打印错误项，保持控制台清爽
                # 截断过长字符串防止刷屏
                v_gt_display = str(val_gt)[:25]
                v_pred_display = str(val_pred)[:25]
                print(f"{fname:<20} | {field_key:<10} | {v_gt_display:<25} | {v_pred_display:<25} | ❌")

    print("-" * 95)

    # 4. 输出统计结果
    accuracy = (correct_fields / total_fields * 100) if total_fields > 0 else 0

    print(f"\n【评估报告】")
    print(f"标准答案文件数: {total_files}")
    print(f"实际预测文件数: {len(predictions)}")
    print(f"成功比对文件数: {matched_files_count}")

    if missing_files:
        print(f"缺失文件 ({len(missing_files)}个): {missing_files}")

    print(f"\n字段总数: {total_fields}")
    print(f"正确字段: {correct_fields}")
    print(f"错误字段: {total_fields - correct_fields}")
    print(f"=== 最终准确率: {accuracy:.2f}% ===")


if __name__ == "__main__":
    calculate_accuracy(EXCEL_PATH, JSON_PATH)