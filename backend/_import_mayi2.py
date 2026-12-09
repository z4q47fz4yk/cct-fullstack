# -*- coding: utf-8 -*-
"""蚂蚁二期 Excel 数据一次性导入脚本（通过 TestClient 走真实 API 写入开发库）。

数据来源（仓库根目录）：
- 碳排放计算汇总表1128.xlsx  [说明]/[区块划分]/[附录A 材料]
- 蚂蚁二期进度分析.xlsx      [不含楼层]（工序 + 紧前工序）
- 施工日报.xlsx              [总包]（2025-12-14 实际用量）

导入内容：项目 → 区块（A/B/C 施工分区）→ 楼栋（10 栋）→ 工序（76 条 + 依赖）
→ 资源（附录A 材料 + 日报工种人工）→ 2025-12-14 实际用量。

已确认的取舍：
- 区块按 A/B/C 三个施工分区；资源只导附录A材料（tCO2e→kg ×1000）；
- 只录 2025-12-14 日报；项目地点 浙江省/杭州市；
- 依赖滞后量（SS+15 / FS+7 等）系统不支持，仅保留依赖类型；
- 9#办公楼第二条“装饰装修工程”按上下文更正为“幕墙工程”。
"""

import re
import sys
from datetime import date

import pandas as pd
from fastapi.testclient import TestClient

sys.stdout.reconfigure(encoding="utf-8")

from src.app import app  # noqa: E402

ROOT = ".."
F_SUM = f"{ROOT}/碳排放计算汇总表1128.xlsx"
F_SCHED = f"{ROOT}/蚂蚁二期进度分析.xlsx"
F_DAILY = f"{ROOT}/施工日报.xlsx"

USAGE_DATE = "2025-12-14"

# 楼栋 → 施工分区
BLOCK_OF_BUILDING = {
    "1#访客中心": "A",
    "2#办公楼": "A",
    "3#办公楼": "A",
    "4#办公楼": "B",
    "5#办公楼": "B",
    "6#办公楼": "B",
    "7#办公楼": "B",
    "8#办公楼": "C",
    "9#办公楼": "C",
    "10#活动中心": "C",
}
BLOCK_DESC = {
    "A": "1#访客中心、2#办公楼、3#办公楼",
    "B": "4#~7#办公楼",
    "C": "8#、9#办公楼、10#活动中心",
}


def parse_buildings() -> list[dict]:
    df = pd.ExcelFile(F_SUM).parse("区块划分", header=None)
    rows = []
    for _, r in df.iloc[2:12].iterrows():
        rows.append(
            {
                "name": str(r[1]).strip(),
                "aboveground_floors": int(r[2]),
                "underground_floors": int(r[3]),
                "land_area": float(r[4]),
                "aboveground_building_area": float(r[5]),
                "underground_building_area": float(r[6]),
            }
        )
    return rows


def parse_tasks() -> list[dict]:
    df = pd.ExcelFile(F_SCHED).parse("不含楼层", header=None).iloc[5:, :12]
    df.columns = [
        "seq",
        "code",
        "building",
        "stage",
        "floor",
        "quantity",
        "unit",
        "duration",
        "start",
        "end",
        "pred",
        "rel",
    ]
    tasks = []
    seen_deco: set[str] = set()
    for _, r in df.iterrows():
        if pd.isna(r["seq"]):
            continue
        stage = str(r["stage"]).strip()
        building = None if pd.isna(r["building"]) else str(r["building"]).strip()
        # 更正：9#办公楼第二条“装饰装修工程”按上下文（200d、与其他楼幕墙一致）为幕墙工程
        if building == "9#办公楼" and stage == "装饰装修工程":
            if building in seen_deco:
                stage = "幕墙工程"
            else:
                seen_deco.add(building)
        def d(v):
            if pd.isna(v):
                return None
            s = str(v)
            return s[:10]

        tasks.append(
            {
                "seq": int(r["seq"]),
                "building": building,
                "stage": stage,
                "floor": None if pd.isna(r["floor"]) else str(r["floor"]).strip(),
                "quantity": None if pd.isna(r["quantity"]) else float(r["quantity"]),
                "unit": None if pd.isna(r["unit"]) else str(r["unit"]).strip(),
                "duration": float(r["duration"]),
                "start": d(r["start"]),
                "end": d(r["end"]),
                "pred": None if pd.isna(r["pred"]) else str(r["pred"]).strip(),
                "rel": None if pd.isna(r["rel"]) else str(r["rel"]).strip(),
            }
        )
    return tasks


def parse_materials() -> list[dict]:
    df = pd.ExcelFile(F_SUM).parse("附录A 材料", header=None).iloc[1:]
    items, seen = [], set()
    for _, r in df.iterrows():
        name = r[5] if not pd.isna(r[5]) else r[3]
        if pd.isna(name) or pd.isna(r[7]):
            continue
        name = str(name).strip()[:90]
        base, i = name, 2
        while name in seen:  # 项目内名称唯一：重名加序号
            name = f"{base}（{i}）"
            i += 1
        seen.add(name)
        items.append(
            {
                "name": name,
                "unit": str(r[6]).strip(),
                "carbon_factor": round(float(r[7]) * 1000, 4),  # tCO2e → kg
            }
        )
    return items


def parse_daily_report() -> list[dict]:
    """施工日报[总包]：作业面行 + 人员行 → [{desc, workers: {工种: 人数}}]"""
    df = pd.ExcelFile(F_DAILY).parse("总包", header=None)
    entries = []
    for i in range(len(df) - 1):
        row = df.iloc[i]
        nxt = df.iloc[i + 1]
        if str(nxt[0]).strip() != "人员":
            continue
        for col in range(1, df.shape[1]):
            v = nxt[col]
            if pd.isna(v) or str(v).strip() in ("/", ""):
                continue
            desc = row[col] if not pd.isna(row[col]) else row[col - 1]
            if pd.isna(desc):
                continue
            workers = {}
            for m in re.finditer(r"([A-Za-z一-鿿]+?)\s*(\d+(?:\.\d+)?)\s*人", str(v)):
                workers[m.group(1)] = workers.get(m.group(1), 0) + float(m.group(2))
            if workers:
                entries.append({"desc": str(desc).strip(), "workers": workers})
    return entries


# 作业面描述 → 工序阶段关键词（按优先级匹配）
STAGE_RULES = [
    ("幕墙", "幕墙工程"),
    ("屋面", "屋面工程"),
    ("防水", "屋面工程"),
    ("地下室", "地下室工程"),
    ("负一", "地下室工程"),
    ("负二", "地下室工程"),
    ("砌", "二次结构工程"),
    ("二次结构", "二次结构工程"),
    ("ALC", "二次结构工程"),
    ("抹灰", "二次结构工程"),
    ("构造柱", "二次结构工程"),
    ("装修", "装饰装修工程"),
    ("装饰", "装饰装修工程"),
    ("基础", "基础工程"),
]


def map_entry_to_stage(desc: str) -> str:
    for kw, stage in STAGE_RULES:
        if kw in desc:
            return stage
    # 楼层作业（一层/二层/三层柱、顶板、钢筋、模板等）默认主体结构
    return "主体结构工程"


def main() -> None:
    buildings = parse_buildings()
    tasks = parse_tasks()
    materials = parse_materials()
    daily = parse_daily_report()
    print(
        f"解析：楼栋 {len(buildings)}，工序 {len(tasks)}，材料 {len(materials)}，日报作业面 {len(daily)}"
    )

    with TestClient(app) as c:

        def ok(r, what):
            if r.status_code >= 400:
                raise RuntimeError(f"{what} 失败 {r.status_code}: {r.text[:300]}")
            return r.json() if r.content else None

        # ── 1. 项目 ─────────────────────────────────────────
        proj = ok(
            c.post(
                "/project",
                json={
                    "name": "蚂蚁二期",
                    "description": "办公及其配套项目：1#-10# 共十个结构单体，钢筋混凝土框架结构（数据自碳排放计算汇总表1128 / 进度分析导入）",
                    "status": "CONSTRUCTION",
                    "land_area": 104203,
                    "building_area": 265001.24,
                    "underground_building_area": 129537.34,
                    "aboveground_building_area": 135463.9,
                    "province": "浙江省",
                    "city": "杭州市",
                    "structure_types": ["混凝土结构"],
                    "structural_safety_level": "二级",
                    "fire_resistance_level": "一级",
                    "planned_start_date": "2024-09-12",
                    "planned_completion_date": "2027-08-28",
                    "actual_start_date": "2024-09-12",
                },
            ),
            "创建项目",
        )
        pid = proj["id"]
        print(f"项目已创建 id={pid}")

        # ── 2. 区块（A/B/C 施工分区） ────────────────────────
        block_ids: dict[str, int] = {}
        for code in ("A", "B", "C"):
            members = [b for b in buildings if BLOCK_OF_BUILDING[b["name"]] == code]
            blk = ok(
                c.post(
                    f"/projects/{pid}/block",
                    json={
                        "name": f"{code}区",
                        "code": f"{code}区",
                        "description": f"施工分区 {code}：{BLOCK_DESC[code]}",
                        "land_area": round(sum(m["land_area"] for m in members), 2),
                        "aboveground_building_area": round(
                            sum(m["aboveground_building_area"] for m in members), 2
                        ),
                        "underground_building_area": round(
                            sum(m["underground_building_area"] for m in members), 2
                        ),
                    },
                ),
                f"创建区块{code}",
            )
            block_ids[code] = blk["id"]
        print(f"区块已创建: {block_ids}")

        # ── 3. 楼栋 ─────────────────────────────────────────
        building_ids: dict[str, int] = {}
        for b in buildings:
            row = ok(
                c.post(
                    f"/projects/{pid}/building",
                    json={
                        **b,
                        "blockId": block_ids[BLOCK_OF_BUILDING[b["name"]]],
                        "structureType": "混凝土结构",
                        "buildingCategory": "多层",
                        "buildingType": "办公建筑",
                    },
                ),
                f"创建楼栋{b['name']}",
            )
            building_ids[b["name"]] = row["id"]
        print(f"楼栋已创建 {len(building_ids)} 栋")

        # ── 4. 工序 ─────────────────────────────────────────
        task_ids: dict[int, int] = {}  # seq → task_id
        by_building_stage: dict[tuple[str, str], int] = {}
        site_ids: dict[str, int] = {}  # S1..S4 → task_id
        batch_check_ids: dict[int, int] = {}  # 验收批次 1/2 → task_id
        for t in tasks:
            name = (
                f"{t['building']} {t['stage']}" if t["building"] else t["stage"]
            )
            desc_parts = []
            if t["floor"]:
                desc_parts.append(f"楼层 {t['floor']}")
            if t["quantity"] is not None:
                desc_parts.append(f"工程量 {t['quantity']}{t['unit'] or ''}")
            if t["start"]:
                desc_parts.append(f"计划 {t['start']} ~ {t['end']}")
            body = {
                "code": f"T{t['seq']:02d}",
                "name": name[:100],
                "description": "，".join(desc_parts),
                "duration": t["duration"],
            }
            if t["building"] and t["building"] in building_ids:
                body["building_id"] = building_ids[t["building"]]
            row = ok(c.post(f"/projects/{pid}/task", json=body), f"创建工序{name}")
            task_ids[t["seq"]] = row["id"]
            if t["building"]:
                by_building_stage[(t["building"], t["stage"])] = row["id"]
            if t["seq"] <= 4:
                site_ids[f"S{t['seq']}"] = row["id"]
            if t["stage"] == "中间结构验收":
                batch_check_ids[1 if t["floor"] == "第一批" else 2] = row["id"]
        print(f"工序已创建 {len(task_ids)} 条")

        # ── 5. 依赖 ─────────────────────────────────────────
        BATCH1 = {"2#办公楼", "5#办公楼", "8#办公楼", "9#办公楼", "10#活动中心"}

        def resolve_preds(t: dict) -> list[tuple[int, str]]:
            """→ [(predecessor_task_id, type)]"""
            pred, rel = t["pred"], (t["rel"] or "FS")
            dep_type = "SS" if rel.startswith("SS") else "FS"  # 滞后量不支持，丢弃
            if not pred or pred == "开工令":
                return []
            out: list[tuple[int, str]] = []
            if pred in ("S1", "S2", "S3", "S4"):
                out.append((site_ids[pred], dep_type))
            elif pred.startswith("S2"):  # “S2 该分区土方/底板交验”
                out.append((site_ids["S2"], dep_type))
            elif pred == "中间结构验收":
                batch = 1 if t["building"] in BATCH1 else 2
                out.append((batch_check_ids[batch], dep_type))
            elif pred == "二次结构完成":
                members = BATCH1 if t["floor"] == "第一批" else (
                    set(building_ids) - BATCH1
                )
                for b in members:
                    tid = by_building_stage.get((b, "二次结构工程"))
                    if tid:
                        out.append((tid, "FS"))
            elif pred == "顶板防水":
                pass  # 无对应工序（地下室顶板防水未单列），跳过
            else:
                # 同楼栋工序：去掉 “ B1”/“ F3” 等楼层后缀
                stage = re.sub(r"\s+[BF]\d+$", "", pred)
                tid = by_building_stage.get((t["building"], stage))
                if tid:
                    out.append((tid, dep_type))
                else:
                    print(f"  ! 未解析紧前工序: seq={t['seq']} pred={pred}")
            return out

        dep_count = 0
        for t in tasks:
            for pred_id, dep_type in resolve_preds(t):
                r = c.post(
                    f"/projects/{pid}/task/{task_ids[t['seq']]}/predecessors",
                    json={"predecessor_id": pred_id, "type": dep_type},
                )
                if r.status_code >= 400:
                    print(f"  ! 依赖失败 seq={t['seq']} ← {pred_id}: {r.text[:120]}")
                else:
                    dep_count += 1
        print(f"依赖已创建 {dep_count} 条")

        # ── 6. 资源（附录A 材料） ────────────────────────────
        mat_ok = 0
        for m in materials:
            r = c.post(
                f"/projects/{pid}/resource",
                json={
                    "name": m["name"],
                    "description": "",
                    "category": "material",
                    "unit": m["unit"],
                    "unit_price": 0,
                    "carbon_factor": m["carbon_factor"],
                },
            )
            if r.status_code >= 400:
                print(f"  ! 材料导入失败 {m['name']}: {r.text[:120]}")
            else:
                mat_ok += 1
        print(f"材料资源已导入 {mat_ok}/{len(materials)}")

        # ── 7. 日报工种资源 + 2025-12-14 实际用量 ────────────
        all_trades = sorted({w for e in daily for w in e["workers"]})
        trade_ids: dict[str, int] = {}
        for w in all_trades:
            r = c.post(
                f"/projects/{pid}/resource",
                json={
                    "name": w,
                    "description": "施工日报工种（人工）",
                    "category": "labor",
                    "unit": "工日",
                    "unit_price": 0,
                    "carbon_factor": 1.603,  # 人员碳排放因子 kg CO2/人日（汇总表[人员]）
                },
            )
            if r.status_code >= 400:
                print(f"  ! 工种创建失败 {w}: {r.text[:120]}")
            else:
                trade_ids[w] = r.json()["id"]
        print(f"工种资源已创建 {len(trade_ids)}: {all_trades}")

        usage_items = []
        unmapped = []
        for e in daily:
            desc = e["desc"]
            bmatch = re.search(r"(\d+)#", desc)
            building = None
            if bmatch:
                cand = f"{bmatch.group(1)}#"
                building = next(
                    (b for b in building_ids if b.startswith(cand)), None
                )
            if building is None:
                unmapped.append(desc)
                continue
            stage = map_entry_to_stage(desc)
            tid = by_building_stage.get((building, stage))
            if tid is None:
                unmapped.append(f"{desc} → {building}/{stage}（无此工序）")
                continue
            for w, qty in e["workers"].items():
                if w in trade_ids:
                    usage_items.append(
                        {
                            "task_id": tid,
                            "resource_id": trade_ids[w],
                            "usage_date": USAGE_DATE,
                            "quantity": qty,
                            "usage_type": "ACTUAL",
                        }
                    )
        if unmapped:
            print("  ! 未映射作业面：", unmapped)
        if usage_items:
            r = c.post(
                f"/projects/{pid}/resource-usage/batch",
                json={"name": f"施工日报导入 - {USAGE_DATE}", "items": usage_items},
            )
            ok(r, "日报用量批量创建")
            print(f"日报实际用量已录入 {len(usage_items)} 条（{USAGE_DATE}）")

        print("\n=== 导入完成 ===")
        print(f"项目 id={pid}；区块 3；楼栋 {len(building_ids)}；工序 {len(task_ids)}；"
              f"依赖 {dep_count}；材料 {mat_ok}；工种 {len(trade_ids)}；用量 {len(usage_items)}")


if __name__ == "__main__":
    main()
