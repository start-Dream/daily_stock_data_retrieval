# 百日新高与同花顺概念板块统计设计方案

## 1. 需求背景
目标：每天盘后抓取A股创“百日新高”（约等于半年新高）的个股，并结合**同花顺(THS)的概念板块**进行所属板块的频次统计，以洞察当前市场的主线热点和资金炒作方向。

## 2. 难点与挑战
1. **接口限流（Rate Limit）与防爬机制**：直接遍历全市场 5000 只个股的 K 线或逐个请求同花顺成分股，会立即触发同花顺的 WAF，导致 IP 被封禁（表现为 `NameResolutionError` 等异常）。
2. **多对多关系**：一只股票可能同时属于多个同花顺概念板块（如：低空经济、华为概念、机器人概念等），需要精确映射并拆解统计。

## 3. 架构设计：读写分离与增量缓存模式
为解决网络封禁并保障分析速度，系统采用**“后台定时拉取构建倒排索引” + “前台内存极速匹配”**的架构，参考了 `daily_stock_analysis` 的数据源分离设计。

### 3.1 核心数据流 (Data Flow)
1. **Cache Builder (板块缓存构建器)**：每周执行一次（周末），拉取同花顺所有概念板块名称，以及各自的成分股，生成 `StockCode -> [Concept1, Concept2, ...]` 的本地缓存文件（JSON）。
2. **Strategy Analyzer (策略分析器)**：每天收盘后执行。直接调用同花顺“创新高”现成接口获取“半年新高”股票列表。
3. **Aggregator (聚合器)**：在内存中将新高股票列表与缓存的 JSON 映射进行关联统计，找出命中次数最多的概念。

---

## 4. 详细模块实现

### 4.1 缓存构建层：同花顺概念拉取脚本
新建脚本：`scripts/build_ths_concept_cache.py`

由于概念成分股变动频率极低，此脚本只需配置为 **每周日凌晨执行** 即可。通过引入随机休眠（`time.sleep`），完美绕过防爬封禁。

```python
import akshare as ak
import json
import time
import random
import os
from collections import defaultdict

CACHE_FILE = "data/ths_concept_mapping.json"

def build_ths_concept_cache():
    # 数据结构: { "600519": { "name": "贵州茅台", "concepts": ["白酒概念", "标普道琼斯A股", ...] } }
    stock_mapping = defaultdict(lambda: {"name": "", "concepts": []})
    
    print("开始拉取同花顺 [概念板块] 映射...")
    try:
        # 获取同花顺所有概念板块
        df_concept = ak.stock_board_concept_name_ths()
        total_concepts = len(df_concept)
        
        for idx, row in df_concept.iterrows():
            concept_name = row["概念名称"]
            print(f"正在拉取概念 ({idx+1}/{total_concepts}): {concept_name} ...")
            
            try:
                # 获取概念成分股
                df_cons = ak.stock_board_concept_cons_ths(symbol=concept_name)
                for _, cons_row in df_cons.iterrows():
                    code = str(cons_row["代码"])
                    if not stock_mapping[code]["name"]:
                        stock_mapping[code]["name"] = cons_row["名称"]
                    stock_mapping[code]["concepts"].append(concept_name)
                    
            except Exception as e:
                print(f"  -> 获取 {concept_name} 失败: {e}")
            
            # 必须增加随机休眠，绕过同花顺反爬限制
            time.sleep(random.uniform(1.5, 3.5))
            
    except Exception as e:
        print(f"概念列表拉取中断: {e}")

    # 落盘保存为 JSON
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(dict(stock_mapping), f, ensure_ascii=False, indent=2)
        
    print(f"✅ THS 缓存构建完成！共收录 {len(stock_mapping)} 只股票的数据。已保存至 {CACHE_FILE}")

if __name__ == "__main__":
    build_ths_concept_cache()
```

### 4.2 分析层：百日新高提取与概念统计
新建分析模块 `src/analyzer/ths_new_high_analyzer.py`，加入如下执行逻辑：

```python
import pandas as pd
import akshare as ak
import json
from collections import Counter
import os

class THSNewHighAnalyzer:
    def __init__(self, cache_path="data/ths_concept_mapping.json"):
        self.cache_path = cache_path
        self.concept_cache = self._load_cache()

    def _load_cache(self):
        if not os.path.exists(self.cache_path):
            return {}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def get_new_high_stocks(self):
        """
        获取创半年新高(约100-120个交易日)个股
        避免遍历拉取K线，直接使用同花顺汇总接口。
        """
        try:
            print("正在获取同花顺半年新高股票列表...")
            # symbol 可选: "创月新高", "半年新高", "一年新高", "历史新高"
            df = ak.stock_rank_cxg_ths(symbol="半年新高")
            return df
        except Exception as e:
            print(f"获取创新高数据失败: {e}")
            return pd.DataFrame()

    def analyze(self):
        # 1. 拿数据
        df_new_high = self.get_new_high_stocks()
        if df_new_high.empty:
            print("今日无符合条件的新高股票数据。")
            return None, None
            
        # 2. 从本地同花顺概念缓存中关联数据
        concept_counter = Counter()
        enriched_results = []
        
        for _, row in df_new_high.iterrows():
            code = str(row["股票代码"]).zfill(6) # 补齐6位
            name = row.get("股票简称", "")
            
            # 读取同花顺概念列表
            stock_info = self.concept_cache.get(code, {})
            concepts = stock_info.get("concepts", [])
            
            enriched_results.append({
                "代码": code,
                "名称": name,
                "同花顺概念": "、".join(concepts)
            })
            
            # 统计概念出现频次
            for c in concepts:
                concept_counter[c] += 1

        # 3. 输出汇总榜单
        print("🔥 今日【百日新高】涉及的最热同花顺概念 Top 10:")
        for concept, count in concept_counter.most_common(10):
            print(f"  - {concept}: {count} 只")
            
        return pd.DataFrame(enriched_results), concept_counter

if __name__ == "__main__":
    analyzer = THSNewHighAnalyzer()
    analyzer.analyze()
```

## 5. 项目落地步骤
1. **基础环境**：在 `requirements.txt` 中添加 `akshare` 和 `pandas`。
2. **构建目录**：创建 `data/` 和 `scripts/`，将缓存爬取脚本放置入 `scripts/` 并试运行一次生成 `data/ths_concept_mapping.json`。
3. **加入流水线**：将分析类引入每日收盘后执行的主循环（可参考 `daily_stock_analysis` 的 `scheduler.py`）。
4. **扩展告警**：将 `concept_counter.most_common(10)` 的结果格式化为 Markdown 表格，推送到企业微信/飞书/Discord 机器人。
