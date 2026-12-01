
from pathlib import Path
from getpass import getpass

import pandas as pd
from sqlalchemy import create_engine, URL, text

# 1. 连接MySQL
password = getpass("请输入MySQL密码：")

engine = create_engine(
    URL.create(
        "mysql+pymysql",
        username="root",
        password=password,
        host="127.0.0.1",
        port=3306,
        database="olist",
        query={"charset": "utf8mb4"}
    )
)

# 2. 原始数据路径
data_dir = Path(__file__).resolve().parents[1] / "data" / "raw"

# 3. CSV文件与MySQL表名映射
tables = {
    "olist_customers_dataset.csv": "customers",
    "olist_orders_dataset.csv": "orders",
    "olist_order_items_dataset.csv": "order_items",
    "olist_order_payments_dataset.csv": "order_payments",
    "olist_order_reviews_dataset.csv": "order_reviews",
    "olist_products_dataset.csv": "products",
    "olist_sellers_dataset.csv": "sellers",
    "product_category_name_translation.csv": "category_translation",
    "olist_geolocation_dataset.csv": "geolocation"
}

# 4. 检查数据库连接
with engine.connect() as conn:
    conn.execute(text("SELECT 1"))
    print("MySQL连接成功！")

# 5. 批量导入数据
for filename, table_name in tables.items():
    print(f"正在导入：{table_name}")

    df = pd.read_csv(data_dir / filename)

    # 转换日期字段
    for col in df.columns:
        if any(x in col for x in [
            "timestamp", "_date", "_at"
        ]):
            df[col] = pd.to_datetime(df[col], errors="raise")

    df.to_sql(
        name=table_name,
        con=engine,
        if_exists="fail",
        index=False,
        chunksize=2000,
        method="multi"
    )

    print(f"导入成功：{table_name}，共 {len(df)} 行")

engine.dispose()
print("全部数据导入完成！")
