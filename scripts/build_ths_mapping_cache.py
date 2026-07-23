import akshare as ak
import json
import time
import random
import os
import argparse
import requests
from collections import defaultdict

# --- 全局拦截并替换 requests 的 headers 与重试机制 (突破东财防爬封禁) ---
original_request = requests.Session.request

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36"
]

def patched_request(self, method, url, **kwargs):
    # 替换 push2 为 push2delay，突破东财防爬封禁对境外 IP 的拦截
    if "push2.eastmoney.com" in url:
        url = url.replace("push2.eastmoney.com", "push2delay.eastmoney.com")
        
    headers = kwargs.get('headers', {})
    if 'User-Agent' not in headers:
        headers['User-Agent'] = random.choice(USER_AGENTS)
    headers['Accept'] = '*/*'
    headers['Connection'] = 'keep-alive'
    kwargs['headers'] = headers
    kwargs['timeout'] = 15  
    
    max_retries = 3
    for attempt in range(max_retries):
        try:
            return original_request(self, method, url, **kwargs)
        except Exception as e:
            if attempt == max_retries - 1:
                raise e
            time.sleep(random.uniform(2.0, 5.0))

requests.Session.request = patched_request
# -------------------------------------------------------------------

CACHE_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "ths_stock_mapping.json")

def build_mapping_cache(test_mode=False):
    # 数据结构: { "002594": { "name": "", "industry": "", "concepts": [] } }
    stock_mapping = defaultdict(lambda: {"name": "", "industry": "", "concepts": []})
    
    print("1. 开始拉取 [行业板块]...")
    try:
        # 备注：由于akshare中ths板块成分股接口不存在，我们使用em接口替代，逻辑一致。
        df_industry = ak.stock_board_industry_name_em()
        if test_mode:
            df_industry = df_industry.head(2)
            
        total_ind = len(df_industry)
        for idx, row in df_industry.iterrows():
            ind_name = row["板块名称"]
            print(f"[{idx+1}/{total_ind}] 拉取行业: {ind_name}")
            try:
                df_cons = ak.stock_board_industry_cons_em(symbol=ind_name)
                for _, cons_row in df_cons.iterrows():
                    code = str(cons_row["代码"]).zfill(6)
                    stock_mapping[code]["name"] = cons_row["名称"]
                    # 行业具有排他性，直接赋值（如果有重叠则会被最后一次拉取的行业覆盖，通常行业分类是1对1的）
                    stock_mapping[code]["industry"] = ind_name
            except Exception as e:
                print(f" -> {ind_name} 失败: {e}")
            time.sleep(random.uniform(1.5, 3.5))
    except Exception as e:
        print(f"行业列表拉取中断: {e}")

    print("\n2. 开始拉取 [概念板块]...")
    try:
        df_concept = ak.stock_board_concept_name_em()
        if test_mode:
            df_concept = df_concept.head(3)
            
        total_con = len(df_concept)
        for idx, row in df_concept.iterrows():
            concept_name = row["板块名称"]
            print(f"[{idx+1}/{total_con}] 拉取概念: {concept_name}")
            try:
                df_cons = ak.stock_board_concept_cons_em(symbol=concept_name)
                for _, cons_row in df_cons.iterrows():
                    code = str(cons_row["代码"]).zfill(6)
                    if not stock_mapping[code]["name"]:
                        stock_mapping[code]["name"] = cons_row["名称"]
                    # 概念具有多对多属性，使用 append
                    stock_mapping[code]["concepts"].append(concept_name)
            except Exception as e:
                print(f" -> {concept_name} 失败: {e}")
            time.sleep(random.uniform(1.5, 3.5))
    except Exception as e:
        print(f"概念列表拉取中断: {e}")

    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(dict(stock_mapping), f, ensure_ascii=False, indent=2)
    print(f"\n✅ 构建完成！共收录 {len(stock_mapping)} 只股票。已保存至 {CACHE_FILE}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="测试模式")
    args = parser.parse_args()
    build_mapping_cache(test_mode=args.test)
