import json
from pathlib import Path
from getpass import getpass

from sqlalchemy import create_engine, URL, text

# 1. 连接MySQL数据库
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

# 2. 查询数据库字段信息
column_sql = """
SELECT
    TABLE_NAME AS table_name,
    COLUMN_NAME AS column_name,
    COLUMN_TYPE AS data_type,
    IS_NULLABLE AS is_nullable,
    COLUMN_KEY AS column_key,
    COLUMN_COMMENT AS description
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = 'olist'
ORDER BY TABLE_NAME, ORDINAL_POSITION
"""

# 3. 查询主键与索引信息
index_sql = """
SELECT
    TABLE_NAME AS table_name,
    INDEX_NAME AS index_name,
    COLUMN_NAME AS column_name,
    NON_UNIQUE AS non_unique
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = 'olist'
ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
"""

# 4. 执行查询
with engine.connect() as conn:
    columns = conn.execute(
        text(column_sql)
    ).mappings().all()

    indexes = conn.execute(
        text(index_sql)
    ).mappings().all()

# 5. 构建元数据字典
schema = {
    "database": "olist",
    "tables": {}
}

for row in columns:
    table_name = row["table_name"]

    if table_name not in schema["tables"]:
        schema["tables"][table_name] = {
            "columns": [],
            "primary_key": [],
            "indexes": {}
        }

    schema["tables"][table_name]["columns"].append({
        "name": row["column_name"],
        "type": row["data_type"],
        "nullable": row["is_nullable"] == "YES",
        "description": row["description"]
    })

# 6. 整理主键与索引
for row in indexes:
    table = schema["tables"][row["table_name"]]

    if row["index_name"] == "PRIMARY":
        table["primary_key"].append(
            row["column_name"]
        )
    else:
        index_name = row["index_name"]

        if index_name not in table["indexes"]:
            table["indexes"][index_name] = {
                "unique": row["non_unique"] == 0,
                "columns": []
            }

        table["indexes"][index_name]["columns"].append(
            row["column_name"]
        )

# 7. 保存为JSON文件
output_dir = (
    Path(__file__).resolve().parents[1]
    / "knowledge"
)

output_dir.mkdir(parents=True, exist_ok=True)

output_file = output_dir / "schema.json"

with open(output_file, "w", encoding="utf-8") as f:
    json.dump(
        schema,
        f,
        ensure_ascii=False,
        indent=4
    )

engine.dispose()

print("元数据提取完成！")
print(f"数据表数量：{len(schema['tables'])}")
print(f"字段数量：{len(columns)}")
print(f"保存路径：{output_file}")
