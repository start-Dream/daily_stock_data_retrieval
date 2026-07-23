import pandas as pd
import akshare as ak
import json
from collections import Counter
import os
import requests
import random
import time

# --- 全局拦截并替换 requests 的 headers 与重试机制 (突破东财防爬封禁) ---
original_request = requests.Session.request

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
]

def patched_request(self, method, url, **kwargs):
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

class NewHighHybridAnalyzer:
    def __init__(self, cache_path="data/ths_stock_mapping.json"):
        # 兼容相对路径或从项目根目录执行
        if not os.path.isabs(cache_path):
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            self.cache_path = os.path.join(base_dir, cache_path)
        else:
            self.cache_path = cache_path
        self.mapping_cache = self._load_cache()

    def _load_cache(self):
        if not os.path.exists(self.cache_path):
            print(f"警告: 找不到缓存文件 {self.cache_path}，分析将缺少行业/概念信息。请先运行 build_ths_mapping_cache.py")
            return {}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"加载缓存文件失败: {e}")
            return {}

    def analyze(self):
        # 1. 获取百日新高基础数据
        print("拉取半年新高名单...")
        try:
            # 获取创半年新高的个股数据
            df_new_high = ak.stock_rank_cxg_ths(symbol="半年新高")
        except Exception as e:
            print(f"获取新高数据失败: {e}")
            return

        if df_new_high.empty:
            print("今日无新高股")
            return

        # 2. 组装数据框
        enriched_data = []
        for _, row in df_new_high.iterrows():
            code = str(row["股票代码"]).zfill(6)
            name = row.get("股票简称", "")
            
            # 读取缓存的行业和概念
            info = self.mapping_cache.get(code, {})
            industry = info.get("industry", "")
            if not industry:
                industry = "未知行业"
                
            concepts = info.get("concepts", [])
            
            enriched_data.append({
                "代码": code,
                "名称": name,
                "行业": industry,
                "概念列表": concepts
            })
            
        df_result = pd.DataFrame(enriched_data)

        # 3. 第1层统计：利用排他性【行业】定大向
        print("\n🔥 今日【百日新高】核心行业排行 (Top 10):")
        industry_stats = df_result.groupby("行业").size().sort_values(ascending=False)
        for ind, count in industry_stats.head(10).items():
            print(f" - {ind}: {count} 只")
            
            # 4. 第2层透视：在强势行业内部找【概念】催化剂
            stocks_in_ind = df_result[df_result["行业"] == ind]
            concept_counter = Counter()
            for concepts in stocks_in_ind["概念列表"]:
                # 过滤掉一些泛概念噪音
                valid_concepts = [c for c in concepts if c not in ["融资融券", "深股通", "沪股通", "国企改革", "标普概念", "富时罗素", "MSCI概念"]]
                concept_counter.update(valid_concepts)
                
            if concept_counter:
                top_concepts = [f"{c}({count})" for c, count in concept_counter.most_common(3)]
                print(f"   ↳ 核心驱动题材: {', '.join(top_concepts)}")

if __name__ == "__main__":
    analyzer = NewHighHybridAnalyzer()
    analyzer.analyze()
