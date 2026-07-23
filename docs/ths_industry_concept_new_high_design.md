# 百日新高个股：同花顺行业与概念结合分析设计方案

## 1. 需求背景与痛点
目标：每天盘后抓取A股创“百日新高”的个股，并统计其所属的板块，以洞察当前市场的主线热点。

**早期痛点**：
- 纯“概念板块”是**多对多**的关系，一只股票能同属十几个概念（如“国企改革”、“融资融券”等泛概念），会导致统计权重失真，频次总和远大于实际股票数。
- 因此，我们需要引入**具有排他性的“一级/二级行业分类”（一对一关系）**来锚定主线基调，然后再叠加“概念”进行题材溯源。

## 2. 优化后的分析逻辑：行业定大向，概念找催化
采用**“行业分组 + 概念透视”**的二段式聚合分析：

1. **第一步（行业定大向）**：利用同花顺或申万的**二级行业**进行精确的 `groupby` 分组。因为行业是 1对1 且具有排他性，统计出的数量真实反映了资金在购买哪些实体赛道（例如：发现新高股中“汽车整车”有 10 只，“消费电子”有 8 只）。
2. **第二步（概念找催化）**：在强势二级行业内部，提取这批强势股的“概念标签”进行词频聚合（`Counter`），从而发现真实炒作题材（例如发现这批汽车股的共性概念是“无人驾驶”或“萝卜快跑”）。

## 3. 架构设计与缓存策略

为了避免请求几百个板块接口导致的 WAF 封禁（IP 被封），依然采用**异步增量缓存**设计。

### 3.1 本地 JSON 数据结构设计
将全市场的个股缓存拍平，同时容纳排他性的“行业”与多对多的“概念”：
```json
{
  "002594": {
    "name": "比亚迪",
    "industry": "汽车整车",
    "concepts": ["新能源汽车", "锂电池", "无人驾驶", "出海逻辑"]
  }
}
```

### 3.2 模块划分
- **`scripts/build_ths_mapping_cache.py`**：周末离线跑，缓慢爬取同花顺的“行业板块”与“概念板块”，合并更新到 `data/ths_stock_mapping.json`。
- **`src/analyzer/new_high_analyzer.py`**：盘后实时跑，通过 `ak.stock_rank_cxg_ths("半年新高")` 拿到新高代码，从内存加载 JSON 进行“二级行业分组”与“概念透视”。

---

## 4. 核心代码实现

### 4.1 缓存构建脚本 (Cache Builder)

```python
import akshare as ak
import json
import time
import random
import os
from collections import defaultdict

CACHE_FILE = "data/ths_stock_mapping.json"

def build_mapping_cache():
    # 数据结构: { "002594": { "name": "", "industry": "", "concepts": [] } }
    stock_mapping = defaultdict(lambda: {"name": "", "industry": "", "concepts": []})
    
    # --- 1. 获取同花顺【行业板块】 (1对1 排他性) ---
    print("1. 开始拉取同花顺 [行业板块]...")
    try:
        df_industry = ak.stock_board_industry_name_ths()
        for idx, row in df_industry.iterrows():
            ind_name = row["板块"]
            print(f"拉取行业: {ind_name}")
            try:
                df_cons = ak.stock_board_industry_cons_ths(symbol=ind_name)
                for _, cons_row in df_cons.iterrows():
                    code = str(cons_row["代码"])
                    stock_mapping[code]["name"] = cons_row["名称"]
                    # 赋值二级行业
                    stock_mapping[code]["industry"] = ind_name
            except Exception as e:
                print(f" -> {ind_name} 失败: {e}")
            time.sleep(random.uniform(1.5, 3.5))
    except Exception as e:
        print(f"行业列表拉取中断: {e}")

    # --- 2. 获取同花顺【概念板块】 (多对多 题材属性) ---
    print("\n2. 开始拉取同花顺 [概念板块]...")
    try:
        df_concept = ak.stock_board_concept_name_ths()
        for idx, row in df_concept.iterrows():
            concept_name = row["概念名称"]
            print(f"拉取概念: {concept_name}")
            try:
                df_cons = ak.stock_board_concept_cons_ths(symbol=concept_name)
                for _, cons_row in df_cons.iterrows():
                    code = str(cons_row["代码"])
                    if not stock_mapping[code]["name"]:
                        stock_mapping[code]["name"] = cons_row["名称"]
                    stock_mapping[code]["concepts"].append(concept_name)
            except Exception as e:
                print(f" -> {concept_name} 失败: {e}")
            time.sleep(random.uniform(1.5, 3.5))
    except Exception as e:
        print(f"概念列表拉取中断: {e}")

    # 落盘保存
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(dict(stock_mapping), f, ensure_ascii=False, indent=2)
    print(f"\n✅ 构建完成！共收录 {len(stock_mapping)} 只股票。")

if __name__ == "__main__":
    build_mapping_cache()
```

### 4.2 分析与统计聚合逻辑 (Analyzer)

```python
import pandas as pd
import akshare as ak
import json
from collections import Counter
import os

class NewHighHybridAnalyzer:
    def __init__(self, cache_path="data/ths_stock_mapping.json"):
        self.cache_path = cache_path
        self.mapping_cache = self._load_cache()

    def _load_cache(self):
        if not os.path.exists(self.cache_path):
            return {}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def analyze(self):
        # 1. 获取百日新高基础数据
        print("拉取半年新高名单...")
        try:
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
            industry = info.get("industry", "未知行业")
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
            # 提取该行业下所有新高股的概念，找出共性
            stocks_in_ind = df_result[df_result["行业"] == ind]
            concept_counter = Counter()
            for concepts in stocks_in_ind["概念列表"]:
                # 过滤掉一些泛概念噪音
                valid_concepts = [c for c in concepts if c not in ["融资融券", "深股通", "沪股通", "国企改革"]]
                concept_counter.update(valid_concepts)
                
            if concept_counter:
                top_concepts = [f"{c}({cnt})" for c, count in concept_counter.most_common(3)]
                print(f"   ↳ 核心驱动题材: {', '.join(top_concepts)}")

if __name__ == "__main__":
    analyzer = NewHighHybridAnalyzer()
    analyzer.analyze()
```

## 5. 预期输出效果示例
```text
🔥 今日【百日新高】核心行业排行 (Top 10):
 - 汽车零部件: 12 只
   ↳ 核心驱动题材: 无人驾驶(8), 新能源汽车(6), 百度概念(5)
 - 半导体及元件: 8 只
   ↳ 核心驱动题材: 消费电子(6), 华为概念(5), 苹果概念(4)
 - 电力设备: 5 只
   ↳ 核心驱动题材: 智能电网(4), 充电桩(3), 特高压(2)
```

## 6. 集成价值 (与大模型联动)
这种“宏观定赛道，微观找题材”的数据结构，**信噪比极高**。直接将该字典序列化后交给 `daily_stock_analysis` 里的 LLM 分析引擎，可以极大提升大模型生成的复盘报告的精准度。
