import pandas as pd
import json


def excel_to_json(excel_path, output_path):
    # 读取Excel
    df = pd.read_excel(excel_path)

    # 建立字段映射关系 (Excel列名 -> JSON字段名)
    column_mapping = {
        '文件名': 'filename',
        '货物或应税劳务、服务名称': 'item_name',
        '数量': 'quantity',
        '单位': 'unit',
        '单价': 'unit_price',
        '价税合计': 'total_amount'
    }

    # 重命名列
    df = df.rename(columns=column_mapping)

    # 只保留需要的列
    required_columns = list(column_mapping.values())
    df = df[required_columns]

    # 处理空值 (fillna)，将数字转换为字符串以保持一致性（可选，视具体需求而定）
    df = df.fillna('')

    # 转换为字典列表
    records = df.to_dict(orient='records')

    # 保存为JSON
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, indent=4)

    print(f"Excel已转换为JSON，保存至: {output_path}")


if __name__ == "__main__":
    # 修改为你的Excel实际路径
    excel_to_json('receipt_label.xlsx', 'ground_truth.json')