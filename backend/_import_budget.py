# -*- coding: utf-8 -*-
"""预算（钢筋、混凝土乙供报价表）→ 计划数据录入（PLANNED 用量）。

口径（已确认）：
- 塔楼列（访客中心 / 2#~9#办公楼及绿廊 / 运动中心=10#活动中心）：
  挂该楼「主体结构工程」，日期 = 该工序计划开始日期（进度分析表）；
- 地下室列（非人防/人防/地铁通道/一二期通道/各基础/红线外通道）：
  按各楼地下建筑面积比例分摊，挂各楼「地下室工程」，日期 = 该工序计划开始日期；
- 数量采用原合同工程量列（重计量未按楼栋细分）；
- 资源：按主材+规格新建（带预算单价），碳排放因子按名称从已导入附录A材料匹配。
"""

import re
import sys
from collections import defaultdict

import pandas as pd
from fastapi.testclient import TestClient

sys.stdout.reconfigure(encoding="utf-8")

from src.app import app  # noqa: E402
from _import_mayi2 import parse_tasks  # noqa: E402

PID = 18
F_BUDGET = "../附件2：蚂蚁全球总部二期总承包工程预算洁净版20251118.xlsm"

# 预算列 → 项目楼栋名
TOWER_COLS = {
    "访客中心": "1#访客中心",
    "2号楼办公楼及绿廊": "2#办公楼",
    "3号楼办公楼及绿廊": "3#办公楼",
    "4号楼办公楼及绿廊": "4#办公楼",
    "5号楼办公楼及绿廊": "5#办公楼",
    "6号楼办公楼及绿廊": "6#办公楼",
    "7号楼办公楼及绿廊": "7#办公楼",
    "8号楼办公楼及绿廊": "8#办公楼",
    "9号楼办公楼及绿廊": "9#办公楼",
    "运动中心": "10#活动中心",
}
BASEMENT_COLS = [
    "非人防",
    "人防",
    "地铁连接通道",
    "一二期连接通道",
    "非人防基础",
    "人防基础",
    "地铁连接通道基础",
    "一二期连接通道基础",
    "红线外一二期连接通道",
]

# 各楼地下建筑面积（区块划分表，用于地下室分摊）
UG_AREA = {
    "1#访客中心": 7850,
    "2#办公楼": 3855.6,
    "3#办公楼": 8910.72,
    "4#办公楼": 8568,
    "5#办公楼": 14137.2,
    "6#办公楼": 10452.96,
    "7#办公楼": 9424.8,
    "8#办公楼": 10255.896,
    "9#办公楼": 6426,
    "10#活动中心": 3169.56,
}


def parse_budget():
    df = pd.ExcelFile(F_BUDGET).parse("钢筋、混凝土乙供报价表", header=None)
    header = [str(v) for v in df.iloc[1].tolist()]
    # 表头存在重名列（如“红线外一二期连接通道”同时出现在工程量列与合价列）：
    # 保留第一次出现（工程量列），防止金额被当数量
    col: dict[str, int] = {}
    for i, h in enumerate(header):
        col.setdefault(h.split("\n")[0], i)
    unit_col = next(i for i, h in enumerate(header) if h.strip() == "单位")
    price_col = next(i for i, h in enumerate(header) if h.startswith("单价"))

    materials = []  # {name, unit, price, tower: {楼: qty}, basement_qty}
    # 材料行：2-4 钢筋，7-12 商品混凝土，13-17 外加剂
    for i in list(range(2, 5)) + list(range(7, 18)):
        r = df.iloc[i]
        main, mat, spec = r[0], r[1], r[2]
        parts = [str(x).strip() for x in (main, mat, spec) if pd.notna(x)]
        # 钢筋行主材名只在第一行出现（热轧钢筋），后续行为 NaN
        if i in (3, 4):
            parts = ["热轧钢筋"] + parts
        name = " ".join(parts)
        if not name or name == "nan":
            continue
        unit = str(r[unit_col]).strip() if pd.notna(r[unit_col]) else ""
        price = float(r[price_col]) if pd.notna(r[price_col]) else 0.0
        tower, basement = {}, 0.0
        for h, bname in TOWER_COLS.items():
            v = r[col[h]]
            if pd.notna(v) and float(v) > 0:
                tower[bname] = float(v)
        for h in BASEMENT_COLS:
            v = r[col[h]]
            if pd.notna(v) and float(v) > 0:
                basement += float(v)
        if tower or basement > 0:
            materials.append(
                {
                    "name": name[:90],
                    "unit": unit,
                    "price": price,
                    "tower": tower,
                    "basement_qty": basement,
                }
            )
    return materials


def planned_start_dates():
    """楼栋 → {主体结构工程: 日期, 地下室工程: 日期}（进度分析表）"""
    out = defaultdict(dict)
    for t in parse_tasks():
        if t["building"] and t["stage"] in ("主体结构工程", "地下室工程") and t["start"]:
            out[t["building"]][t["stage"]] = t["start"]
    return out


def match_carbon_factor(name: str, resources: list[dict]) -> float:
    """从已导入附录A材料中按名称匹配碳因子（kg/单位）"""
    if "混凝土" in name:
        m = re.search(r"C\d+", name)
        key = m.group(0) if m else None
        cands = [
            r for r in resources
            if r["category"] == "material" and "混凝土" in r["name"]
            and (key is None or key in r["name"])
        ]
    elif "钢筋" in name:
        # 附录A 无 HRB/HPB 牌号命名，用热轧钢筋（带肋、光圆）因子
        cands = [r for r in resources if r["name"].startswith("热轧钢筋")]
        if not cands:
            cands = [r for r in resources if "钢筋" in r["name"]]
    else:
        cands = []
    if cands:
        return cands[0]["carbonFactor"]
    return 0.0


def main() -> None:
    materials = parse_budget()
    dates = planned_start_dates()
    print(f"预算材料 {len(materials)} 项")
    for m in materials:
        print(
            f"  {m['name']} | {m['unit']} | 单价 {m['price']} | "
            f"塔楼 {len(m['tower'])} 栋 | 地下室合计 {round(m['basement_qty'], 2)}"
        )

    with TestClient(app) as c:
        tasks = c.get(f"/projects/{PID}/task", params={"per_page": 1000}).json()["items"]
        resources = c.get(f"/projects/{PID}/resource", params={"per_page": 1000}).json()["items"]
        tid = {t["name"]: t["id"] for t in tasks}
        rid = {r["name"]: r["id"] for r in resources}

        # ── 资源：不存在则新建（带预算单价 + 匹配碳因子）；已存在但因子为 0 的回填 ──
        res_by_name = {r["name"]: r for r in resources}
        for m in materials:
            if m["name"] in rid:
                existing = res_by_name[m["name"]]
                if not existing["carbonFactor"]:
                    factor = match_carbon_factor(m["name"], resources)
                    if factor:
                        r = c.put(
                            f"/projects/{PID}/resource/{existing['id']}",
                            json={"carbon_factor": factor},
                        )
                        if r.status_code == 200:
                            print(f"  ~ 回填因子 {m['name']} → {factor}")
                continue
            factor = match_carbon_factor(m["name"], resources)
            r = c.post(
                f"/projects/{PID}/resource",
                json={
                    "name": m["name"],
                    "description": "预算主材（钢筋、混凝土乙供报价表）",
                    "category": "material",
                    "unit": m["unit"] or "1",
                    "unit_price": m["price"],
                    "carbon_factor": factor,
                },
            )
            if r.status_code >= 400:
                print(f"  ! 资源创建失败 {m['name']}: {r.text[:150]}")
                continue
            rid[m["name"]] = r.json()["id"]
            print(f"  + 资源 {m['name']} 单价{m['price']} 因子{factor}")

        # ── 组装计划用量 ─────────────────────────────────
        total_ug = sum(UG_AREA.values())
        items, missing = [], []
        for m in materials:
            res_id = rid.get(m["name"])
            if res_id is None:
                continue
            # 塔楼 → 主体结构工程
            for bname, qty in m["tower"].items():
                t_id = tid.get(f"{bname} 主体结构工程")
                d = dates.get(bname, {}).get("主体结构工程")
                if t_id and d:
                    items.append(
                        {
                            "task_id": t_id,
                            "resource_id": res_id,
                            "usage_date": d,
                            "quantity": round(qty, 3),
                            "usage_type": "PLANNED",
                        }
                    )
                else:
                    missing.append(f"{m['name']}→{bname}主体")
            # 地下室 → 按地下建面分摊到各楼地下室工程
            if m["basement_qty"] > 0:
                for bname, area in UG_AREA.items():
                    share = round(m["basement_qty"] * area / total_ug, 3)
                    if share <= 0:
                        continue
                    t_id = tid.get(f"{bname} 地下室工程")
                    d = dates.get(bname, {}).get("地下室工程")
                    if t_id and d:
                        items.append(
                            {
                                "task_id": t_id,
                                "resource_id": res_id,
                                "usage_date": d,
                                "quantity": share,
                                "usage_type": "PLANNED",
                            }
                        )
                    else:
                        missing.append(f"{m['name']}→{bname}地下室")

        # 同 task+resource+date 合并（理论上不会重复，防御性合并）
        merged = defaultdict(float)
        for it in items:
            merged[(it["task_id"], it["resource_id"], it["usage_date"])] += it["quantity"]
        payload = [
            {
                "task_id": k[0],
                "resource_id": k[1],
                "usage_date": k[2],
                "quantity": round(q, 3),
                "usage_type": "PLANNED",
            }
            for k, q in merged.items()
        ]
        if missing:
            print("  ! 未挂接：", missing[:10])
        r = c.post(
            f"/projects/{PID}/resource-usage/batch",
            json={"name": "预算导入 - 钢筋混凝土乙供报价表", "items": payload},
        )
        if r.status_code >= 400:
            print("batch 失败:", r.status_code, r.text[:300])
        else:
            print(f"\n计划用量已录入 {len(payload)} 条（PLANNED）")


if __name__ == "__main__":
    main()
