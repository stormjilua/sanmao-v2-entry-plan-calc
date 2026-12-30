#!/usr/bin/env python3
"""三毛机场 2.0 入门档位年度成本模拟 CLI。

从 data/sanmao_plans.csv 读取全部 7 档公开参数，根据给定的月度流量需求与
年度预算上限，计算各档位在指定月份周期内的真实花费、剩余流量冗余及单 GB 成本。
纯 Python 3 标准库实现，无外部依赖。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

DEFAULT_CSV = Path(__file__).resolve().parent.parent / "data" / "sanmao_plans.csv"


@dataclass
class PlanRow:
    plan_id: str
    plan_name: str
    billing_cycle: str
    price_cny: float
    monthly_quota_gb: int
    annual_total_gb: int
    device_limit: str
    notes: str


@dataclass
class SimOutcome:
    plan_id: str
    plan_name: str
    billing_cycle: str
    horizon_months: int
    total_need_gb: float
    total_cost_cny: float
    avg_monthly_cost_cny: float
    effective_gb_available: int
    cny_per_used_gb: float
    fits_quota: bool
    fits_budget: bool
    remark: str


def load_plans(csv_path: Path) -> List[PlanRow]:
    rows: List[PlanRow] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for item in csv.DictReader(fh):
            rows.append(
                PlanRow(
                    plan_id=item["plan_id"],
                    plan_name=item["plan_name"],
                    billing_cycle=item["billing_cycle"],
                    price_cny=float(item["price_cny"]),
                    monthly_quota_gb=int(item["monthly_quota_gb"]),
                    annual_total_gb=int(item["annual_total_gb"]),
                    device_limit=item["device_limit"],
                    notes=item["notes"],
                )
            )
    return rows


def simulate(plans: List[PlanRow], monthly_gb: float, months: int, annual_budget: Optional[float]) -> List[SimOutcome]:
    total_need = round(monthly_gb * months, 2)
    budget_for_horizon = None if annual_budget is None else round(annual_budget * (months / 12.0), 2)
    results: List[SimOutcome] = []

    for p in plans:
        if p.billing_cycle == "annual":
            years = math.ceil(months / 12)
            cost = round(p.price_cny * years, 2)
            avail = p.monthly_quota_gb * months
            fits_q = p.monthly_quota_gb >= monthly_gb
            remark = f"需购 {years} 年（每月 {p.monthly_quota_gb}G，不限设备）"
        elif p.billing_cycle == "monthly":
            cost = round(p.price_cny * months, 2)
            avail = p.monthly_quota_gb * months
            fits_q = p.monthly_quota_gb >= monthly_gb
            remark = f"连付 {months} 个月（每月 {p.monthly_quota_gb}G，不限设备）"
        else:
            packs = max(1, math.ceil(total_need / p.annual_total_gb))
            cost = round(p.price_cny * packs, 2)
            avail = p.annual_total_gb * packs
            fits_q = True
            remark = f"一次性流量包需 {packs} 份（合计 {avail}G，不限时）"

        avg_m = round(cost / months, 2)
        cny_per_gb = round(cost / total_need, 4) if total_need > 0 else 0.0
        fits_b = True if budget_for_horizon is None else (cost <= budget_for_horizon)
        results.append(
            SimOutcome(
                plan_id=p.plan_id,
                plan_name=p.plan_name,
                billing_cycle=p.billing_cycle,
                horizon_months=months,
                total_need_gb=total_need,
                total_cost_cny=cost,
                avg_monthly_cost_cny=avg_m,
                effective_gb_available=avail,
                cny_per_used_gb=cny_per_gb,
                fits_quota=fits_q,
                fits_budget=fits_b,
                remark=remark,
            )
        )
    return results


def format_text(outcomes: List[SimOutcome], monthly_gb: float, months: int, annual_budget: Optional[float]) -> str:
    budget_str = "不限" if annual_budget is None else f"¥{annual_budget:.2f}/年"
    lines = [
        f"三毛机场 2.0 预算模拟｜月耗 {monthly_gb:.1f}GB × {months} 个月（总计 {monthly_gb * months:.1f}GB）｜年度预算上限：{budget_str}",
        "-" * 96,
    ]
    for o in outcomes:
        q_tag = "够用" if o.fits_quota else "不足"
        b_tag = "预算内" if o.fits_budget else "超预算"
        lines.append(
            f"[{q_tag}/{b_tag}] {o.plan_name:<8} ({o.billing_cycle:<7}) | "
            f"周期总花 ¥{o.total_cost_cny:>6.2f} | 折合 ¥{o.avg_monthly_cost_cny:>5.2f}/月 | "
            f"实耗单价 ¥{o.cny_per_used_gb:.4f}/GB | {o.remark}"
        )
    eligible = [o for o in outcomes if o.fits_quota and o.fits_budget]
    lines.append("-" * 96)
    if eligible:
        cheapest = min(eligible, key=lambda x: x.total_cost_cny)
        lines.append(
            f"最低总支出匹配：{cheapest.plan_name}（{months} 个月总计 ¥{cheapest.total_cost_cny:.2f}，月均 ¥{cheapest.avg_monthly_cost_cny:.2f}）。"
        )
    else:
        lines.append("当前预算上限下暂无同时满足流量需求的档位，建议适当调高 --annual-budget。")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="读取 data/sanmao_plans.csv，模拟三毛机场 2.0 各入门档位在指定周期内的真实成本。"
    )
    parser.add_argument("--monthly-gb", type=float, default=80.0, help="预估每月流量消耗 GB（默认 80）")
    parser.add_argument("--months", type=int, default=12, help="核算周期月数（默认 12）")
    parser.add_argument("--annual-budget", type=float, default=None, help="可选：年度预算上限（元/年）")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="自定义套餐 CSV 路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出模拟结果")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.monthly_gb <= 0 or args.months <= 0:
        print("--monthly-gb 与 --months 必须大于 0。", file=sys.stderr)
        return 2
    plans = load_plans(args.csv)
    outcomes = simulate(plans, args.monthly_gb, args.months, args.annual_budget)
    if args.json:
        print(json.dumps([asdict(o) for o in outcomes], ensure_ascii=False, indent=2))
    else:
        print(format_text(outcomes, args.monthly_gb, args.months, args.annual_budget))
    return 0


if __name__ == "__main__":
    sys.exit(main())
