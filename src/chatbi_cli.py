"""ChatBI P0: single-turn natural-language to read-only MySQL query.
Install: python -m pip install openai pymysql cryptography sqlglot
Run: python src/chatbi_cli.py
Offline checks: python src/chatbi_cli.py --self-test
"""
import argparse
import json
import os
import re
from getpass import getpass
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
FILES = ('schema.json','tables.json','fields.json','relationships.json',
         'data_quality.json','metrics.json','sql_examples.json')
MAX_ROWS = 100

SYSTEM = '''你是 Olist 历史电商数据的只读问数助手，使用 MySQL 8.0。
根据业务知识生成一条 SELECT（允许 WITH、聚合、窗口函数）。不要运行任何操作或调用外部工具。
必须输出一个 JSON 对象，格式为：
{"status":"query","sql":"SELECT ...","interpretation":"指标口径及时间范围"}
若问题含义不明确且知识库无默认口径，输出 {"status":"clarify","sql":"","interpretation":"需要确认的问题"}。
若超出数据能力（例如利润、实时经营数据、缺少曝光数据的转化率），输出 {"status":"unsupported","sql":"","interpretation":"无法回答的原因"}。
规则：
1. 仅使用 schema 中的真实表和字段；不得访问其他库，不得使用注释、变量、存储过程或文件函数。
2. 优先遵循 metrics 的口径，历史全量为默认；时间筛选默认按订单下单时间，金额单位BRL。用户明确要求其他口径时说明差异。
3. 用户数按 customer_unique_id 去重；订单数按 order_id 去重（订单主表可 COUNT(*)）。
4. 商品、支付、评价明细不能直接多对多拼接后求和；先汇总到共同粒度。地理邮编不能直接作为唯一维度。
5. 日期和异常处理遵循 data_quality；边界月份可能不完整，不把历史数据冒充实时数据；相对日期不明确则澄清。
6. 禁止编造字段、数据或执行结果。优先返回聚合指标而非个人标识或评论原文。不要直接查询评论正文。
7. 排名应按目标指标排序，必要时增加稳定的次级排序。明确 Top N 时使用 LIMIT N。
8. interpretation 只说明口径，不提前声称查询结果；SQL不加 Markdown 围栏。'''


def load_knowledge():
    result = {}
    for filename in FILES:
        p = ROOT / 'knowledge' / filename
        if not p.is_file():
            raise FileNotFoundError(f'缺少知识库文件：{p}')
        result[p.stem] = json.loads(p.read_text(encoding='utf-8'))
    if result['schema'].get('database') != 'olist':
        raise ValueError('schema.json 的数据库名称不是 olist')
    return result


def validate_sql(sql, tables):
    # Parser checks are defense-in-depth, not an authorization boundary.
    import sqlglot
    from sqlglot import exp
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 20000:
        raise ValueError('SQL为空或过长')
    # Conservative v0 policy: no comments, variables or backslash escapes.
    if any(s in sql for s in ('/*', '--', '#', '@', '\\', '\x00')):
        raise ValueError('禁止注释、变量、反斜线或控制字符')
    if re.search(r'\b(?:INTO|FOR\s+UPDATE|LOCK\s+IN\s+SHARE\s+MODE|PROCEDURE|OUTFILE|DUMPFILE)\b',sql,re.I):
        raise ValueError('禁止写入文件、锁定读或其他非只读操作')
    if re.search(r'\b(?:SLEEP|BENCHMARK|GET_LOCK|RELEASE_LOCK|RELEASE_ALL_LOCKS|LOAD_FILE|MASTER_POS_WAIT|SOURCE_POS_WAIT|WAIT_FOR_EXECUTED_GTID_SET|IS_FREE_LOCK|IS_USED_LOCK)\s*\(',sql,re.I):
        raise ValueError('禁止高风险函数')
    statements = sqlglot.parse(sql, read='mysql')
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise ValueError('仅允许单条 SELECT 或 WITH SELECT')
    tree = statements[0]
    banned = {'Insert','Update','Delete','Create','Drop','Alter','Command','Merge','Into','Lock','Transaction','Set','Use','Grant','Revoke','Execute','LoadData','Copy','TruncateTable','PropertyEQ','Parameter','SessionParameter'}
    for node in tree.walk():
        if type(node).__name__ in banned:
            raise ValueError('禁止的SQL结构：'+type(node).__name__)
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    allowed = {str(t).lower() for t in tables}
    for t in tree.find_all(exp.Table):
        if t.catalog or (t.db and t.db.lower() != 'olist'):
            raise ValueError('禁止跨库查询')
        if t.name.lower() not in allowed and (t.db or t.name.lower() not in ctes):
            raise ValueError('未授权数据表：'+t.name)
    # Restrict display and server result size. Preserve smaller literal LIMITs.
    limit = tree.args.get('limit')
    if limit is None:
        tree = tree.limit(MAX_ROWS + 1)
    else:
        n = limit.expression
        if not isinstance(n, exp.Literal) or not n.is_int:
            raise ValueError('仅支持整数 LIMIT')
        if int(n.this) > MAX_ROWS + 1:
            tree = tree.limit(MAX_ROWS + 1)
    return tree.sql(dialect='mysql')


def generate(client, model, knowledge, question):
    # Raw rows and credentials are not sent to the API.
    payload = json.dumps(knowledge, ensure_ascii=False, separators=(',', ':'))
    response = client.chat.completions.create(
        model=model,
        messages=[{'role':'system','content':SYSTEM+'\n业务知识（JSON）：\n'+payload},
                  {'role':'user','content':question}],
        response_format={'type':'json_object'}, max_tokens=4096)
    choice = response.choices[0]
    if choice.finish_reason != 'stop' or not choice.message.content or not choice.message.content.strip():
        raise ValueError('模型输出为空或未完整结束，请重新提问')
    data = json.loads(choice.message.content)
    if not isinstance(data, dict) or data.get('status') not in ('query','clarify','unsupported'):
        raise ValueError('模型返回格式不正确')
    if not isinstance(data.get('interpretation'), str):
        raise ValueError('缺少指标口径说明')
    return data


def execute_query(password, sql):
    import pymysql
    conn = pymysql.connect(host='127.0.0.1',port=3306,user='chatbi_reader',
                           password=password,database='olist',charset='utf8mb4',
                           connect_timeout=10,read_timeout=25,write_timeout=10,
                           autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute('SET SESSION MAX_EXECUTION_TIME = 15000')
            cur.execute('START TRANSACTION READ ONLY')
            cur.execute(sql)
            names = [c[0] for c in cur.description]
            rows = cur.fetchmany(MAX_ROWS+1)
        return names, rows[:MAX_ROWS], len(rows)>MAX_ROWS
    finally:
        try:
            conn.rollback()
        finally:
            conn.close()


def self_test():
    tables = {'orders','customers','order_items'}
    good = ['SELECT COUNT(*) FROM orders',
            'WITH t AS (SELECT order_id FROM orders) SELECT COUNT(*) FROM t',
            "SELECT DATE_FORMAT(order_purchase_timestamp,'%Y-%m') AS m FROM orders LIMIT 5"]
    bad = ['DROP TABLE orders','SELECT * FROM mysql.user','SELECT 1; SELECT 2',
           "SELECT * FROM orders INTO OUTFILE 'x'",'SELECT SLEEP(10)',
           'SELECT * FROM orders FOR UPDATE','SELECT @x:=1','SELECT * FROM orders /* x */']
    for q in good:
        validate_sql(q,tables)
    for q in bad:
        try:
            validate_sql(q,tables)
        except Exception:
            continue
        raise AssertionError('未拦截：'+q)
    print('离线检查通过：3条允许查询，8条禁止查询。')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--self-test',action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    from openai import OpenAI
    knowledge = load_knowledge()
    api_key = os.environ.get('DEEPSEEK_API_KEY') or getpass('DeepSeek API Key（不显示）：')
    password = getpass('chatbi_reader 数据库密码（不显示）：')
    model = os.environ.get('DEEPSEEK_MODEL','deepseek-flash')
    client = OpenAI(api_key=api_key,base_url='https://api.deepseek.com',timeout=60,max_retries=1)
    # Test local access before spending API credits.
    execute_query(password,'SELECT 1 AS connection_ok')
    print(f'知识库已加载，数据库连接成功。模型：{model}。输入 exit 退出。')
    print('每个问题独立处理；数据为2016—2018年历史快照。')
    while True:
        try:
            question = input('\n请输入业务问题：').strip()
        except (EOFError,KeyboardInterrupt):
            break
        if question.lower() in ('exit','quit','退出'):
            break
        if not question:
            continue
        start = perf_counter()
        try:
            data = generate(client,model,knowledge,question)
            print('口径/说明：',data['interpretation'])
            if data['status'] != 'query':
                continue
            sql = validate_sql(data.get('sql'),knowledge['schema']['tables'])
            print('实际执行 SQL：\n'+sql)
            names,rows,truncated = execute_query(password,sql)
            print('\t'.join(names))
            for row in rows:
                print('\t'.join('NULL' if x is None else str(x) for x in row))
            print(f'返回展示 {len(rows)} 行；耗时 {perf_counter()-start:.2f} 秒')
            if truncated:
                print('结果超过100行，仅显示前100行。可明确排名或缩小查询范围。')
        except Exception as err:
            # Avoid printing request headers, API keys or connection details.
            print('本次问数失败：',type(err).__name__,str(err)[:400] if isinstance(err,ValueError) else '请检查 API、网络、数据库连接或生成的 SQL。')
    print('已退出。')

if __name__ == '__main__':
    main()
