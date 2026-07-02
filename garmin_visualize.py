#!/usr/bin/env python3
"""
佳明数据可视化工具
读取 garmin_data 导出的 CSV，生成图表到 charts/ 目录
"""

import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import numpy as np

# ============================================================
# 配置
# ============================================================

DATA_DIR = Path.home() / "Desktop" / "garmin_data"
CHART_DIR = DATA_DIR / "charts"
CHART_DIR.mkdir(parents=True, exist_ok=True)

# ---- 中文字体设置 ----
def _setup_chinese_font():
    """为 matplotlib 设置中文字体"""
    # Windows 常见中文字体
    for font_name in ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei"]:
        try:
            matplotlib.font_manager.findfont(font_name, fallback_to_default=False)
            plt.rcParams["font.sans-serif"] = [font_name, "DejaVu Sans"]
            plt.rcParams["axes.unicode_minus"] = False
            return
        except Exception:
            continue
    # 回退：禁用中文，用英文标签
    print("⚠️  未找到中文字体，图表将使用英文标签")

_setup_chinese_font()

# 颜色主题
COLORS = {
    "running": "#FF6B6B",
    "cycling": "#4ECDC4",
    "swimming": "#45B7D1",
    "walking": "#96CEB4",
    "hiking": "#FFEAA7",
    "other": "#DDA0DD",
    "strength": "#A0A0A0",
}

# ============================================================
# 数据加载
# ============================================================


def load_activities():
    """加载活动 CSV"""
    filepath = DATA_DIR / "activities.csv"
    if not filepath.exists():
        print(f"❌ 未找到 {filepath}，请先运行 garmin_export.py")
        return []

    rows = []
    with open(filepath, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    print(f"📊 加载 {len(rows)} 条活动")
    return rows


def load_health():
    """加载健康数据 CSV"""
    filepath = DATA_DIR / "health_data.csv"
    if not filepath.exists():
        print(f"⚠️  未找到 {filepath}，跳过健康图表")
        return []

    rows = []
    with open(filepath, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    print(f"🫀 加载 {len(rows)} 天健康数据")
    return rows


# ============================================================
# 工具函数
# ============================================================


def safe_float(val, default=0.0):
    try:
        return float(val) if val else default
    except (ValueError, TypeError):
        return default


def parse_time(val):
    """解析 '2026-07-01 10:30:00' 或 '2026-07-01' """
    try:
        val = (val or "").replace("T", " ")[:19]
        return datetime.strptime(val, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            return datetime.strptime(val[:10], "%Y-%m-%d")
        except (ValueError, IndexError):
            return None


def get_color(activity_type):
    return COLORS.get(activity_type.lower(), COLORS["other"])


# ============================================================
# 图表 1：月度运动量
# ============================================================


def chart_monthly_volume(activities):
    """按类型分组的月度距离柱状图"""
    if not activities:
        return

    # 按 (月份, 类型) 聚合距离
    monthly = {}
    all_types = set()
    for a in activities:
        dt = parse_time(a.get("开始时间", ""))
        if not dt:
            continue
        month_key = dt.strftime("%Y-%m")
        atype = (a.get("类型", "") or "other").lower()
        dist = safe_float(a.get("距离(km)", 0))
        all_types.add(atype)
        monthly.setdefault(month_key, {}).setdefault(atype, 0)
        monthly[month_key][atype] += dist

    if not monthly:
        return

    months = sorted(monthly.keys())[-12:]  # 最多 12 个月
    types_sorted = sorted(all_types)

    fig, ax = plt.subplots(figsize=(14, 6))
    bottom = np.zeros(len(months))

    for atype in types_sorted:
        values = [monthly[m].get(atype, 0) for m in months]
        ax.bar(months, values, bottom=bottom, label=atype,
               color=get_color(atype), edgecolor="white", linewidth=0.5)
        bottom += values

    ax.set_title("月度运动距离", fontsize=16, fontweight="bold")
    ax.set_ylabel("距离 (km)")
    ax.legend(loc="upper right")
    ax.set_axisbelow(True)
    ax.grid(axis="y", alpha=0.3)
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()

    filepath = CHART_DIR / "01_monthly_volume.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 图表 2：配速趋势
# ============================================================


def chart_pace_trend(activities):
    """跑步配速随时间趋势（散点 + 趋势线）"""
    runs = []
    for a in activities:
        atype = (a.get("类型", "") or "").lower()
        if atype not in ("running", "trail_running", "road_running", "track_running"):
            continue
        dt = parse_time(a.get("开始时间", ""))
        pace_str = a.get("平均配速(min/km)", "")
        if not dt or not pace_str:
            continue
        # "5:30" -> 5.5 分钟/公里
        try:
            parts = pace_str.split(":")
            pace_min = int(parts[0]) + int(parts[1]) / 60
        except (ValueError, IndexError):
            continue
        runs.append((dt, pace_min, safe_float(a.get("平均心率", 0)),
                     safe_float(a.get("距离(km)", 0))))

    if len(runs) < 3:
        print("  ⚠️  跑步数据不足，跳过配速趋势")
        return

    runs.sort(key=lambda x: x[0])
    dates = [r[0] for r in runs]
    pace = [r[1] for r in runs]
    hr = [r[2] for r in runs]
    dist = [r[3] for r in runs]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), sharex=True,
                                    gridspec_kw={"height_ratios": [3, 1]})

    # 配速散点 + 趋势线
    ax1.scatter(dates, pace, c="#FF6B6B", s=dist, alpha=0.6, edgecolors="white",
                linewidth=0.5, label="配速 (点大小=距离)")
    # 趋势线（7 点移动平均）
    if len(pace) >= 7:
        ma = np.convolve(pace, np.ones(7)/7, mode="valid")
        ma_dates = dates[3:-3]
        ax1.plot(ma_dates, ma, color="#2C3E50", linewidth=2, label="7点移动平均")
    ax1.set_ylabel("配速 (min/km)", color="#FF6B6B")
    ax1.invert_yaxis()  # 配速越快越靠上
    ax1.legend(loc="upper left")
    ax1.grid(alpha=0.3)
    ax1.set_title("跑步配速趋势", fontsize=16, fontweight="bold")

    # 心率 vs 配速对比
    ax2.fill_between(dates, hr, alpha=0.4, color="#E74C3C", label="平均心率")
    ax2.set_ylabel("心率 (bpm)", color="#E74C3C")
    ax2.set_xlabel("日期")
    ax2.legend(loc="upper left")
    ax2.grid(alpha=0.3)

    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()

    filepath = CHART_DIR / "02_pace_trend.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 图表 3：活动类型分布
# ============================================================


def chart_activity_types(activities):
    """活动类型饼图"""
    if not activities:
        return

    type_counts = {}
    type_dist = {}
    for a in activities:
        atype = (a.get("类型", "") or "other").lower()
        type_counts[atype] = type_counts.get(atype, 0) + 1
        type_dist[atype] = type_dist.get(atype, 0) + safe_float(a.get("距离(km)", 0))

    if not type_counts:
        return

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    # 按次数
    labels1 = list(type_counts.keys())
    sizes1 = list(type_counts.values())
    colors1 = [get_color(t) for t in labels1]
    wedges1, texts1, autotexts1 = ax1.pie(
        sizes1, labels=labels1, autopct="%1.1f%%",
        colors=colors1, startangle=90, pctdistance=0.75)
    ax1.set_title("活动次数分布", fontsize=14, fontweight="bold")

    # 按距离
    labels2 = list(type_dist.keys())
    sizes2 = list(type_dist.values())
    colors2 = [get_color(t) for t in labels2]
    wedges2, texts2, autotexts2 = ax2.pie(
        sizes2, labels=labels2, autopct="%1.1f%%",
        colors=colors2, startangle=90, pctdistance=0.75)
    ax2.set_title("活动距离分布", fontsize=14, fontweight="bold")

    plt.tight_layout()

    filepath = CHART_DIR / "03_activity_types.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 图表 4：周训练负荷
# ============================================================


def chart_weekly_load(activities):
    """周训练负荷柱状图"""
    if not activities:
        return

    weekly = {}
    for a in activities:
        dt = parse_time(a.get("开始时间", ""))
        if not dt:
            continue
        week_key = dt.strftime("%Y-W%U")
        weekly.setdefault(week_key, {"load": 0, "duration": 0, "distance": 0, "count": 0})
        weekly[week_key]["load"] += safe_float(a.get("训练负荷", 0))
        weekly[week_key]["duration"] += safe_float(a.get("时长(分)", 0))
        weekly[week_key]["distance"] += safe_float(a.get("距离(km)", 0))
        weekly[week_key]["count"] += 1

    if not weekly:
        return

    weeks = sorted(weekly.keys())[-26:]  # 最近 26 周

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8),
                                    gridspec_kw={"height_ratios": [2, 1]})

    # 训练负荷
    loads = [weekly[w]["load"] for w in weeks]
    colors = ["#E74C3C" if l > 200 else "#3498DB" for l in loads]
    bars = ax1.bar(weeks, loads, color=colors, edgecolor="white", linewidth=0.5)
    ax1.axhline(y=200, color="#E74C3C", linestyle="--", alpha=0.5, label="高负荷线")
    ax1.set_ylabel("训练负荷")
    ax1.set_title("周训练负荷", fontsize=16, fontweight="bold")
    ax1.legend()
    ax1.grid(axis="y", alpha=0.3)

    # 周时长
    durations = [weekly[w]["duration"] / 60 for w in weeks]  # 转小时
    ax2.bar(weeks, durations, color="#2ECC71", edgecolor="white", linewidth=0.5)
    ax2.set_ylabel("运动时长 (小时)")
    ax2.set_xlabel("周")
    ax2.grid(axis="y", alpha=0.3)

    for label in ax1.get_xticklabels() + ax2.get_xticklabels():
        label.set_rotation(45)
        label.set_ha("right")

    plt.tight_layout()

    filepath = CHART_DIR / "04_weekly_load.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 图表 5：心率分布
# ============================================================


def chart_hr_distribution(activities):
    """心率分布直方图"""
    hr_values = []
    for a in activities:
        hr = safe_float(a.get("平均心率", 0))
        if hr > 30:  # 过滤无效值
            hr_values.append(hr)

    if len(hr_values) < 5:
        print("  ⚠️  心率数据不足，跳过心率分布")
        return

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.hist(hr_values, bins=25, color="#E74C3C", alpha=0.7, edgecolor="white",
            linewidth=0.8)
    ax.axvline(x=np.mean(hr_values), color="#2C3E50", linestyle="--", linewidth=2,
               label=f'平均: {np.mean(hr_values):.0f} bpm')
    ax.axvline(x=np.median(hr_values), color="#3498DB", linestyle=":", linewidth=2,
               label=f'中位: {np.median(hr_values):.0f} bpm')

    ax.set_xlabel("平均心率 (bpm)")
    ax.set_ylabel("活动次数")
    ax.set_title("活动心率分布", fontsize=16, fontweight="bold")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)

    plt.tight_layout()

    filepath = CHART_DIR / "05_hr_distribution.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 图表 6：健康仪表盘
# ============================================================


def chart_health_dashboard(health_rows):
    """健康数据趋势面板（睡眠/心率/BB/压力）"""
    if len(health_rows) < 2:
        print("  ⚠️  健康数据不足，跳过健康仪表盘")
        return

    # 解析数据（日期倒序转为正序）
    dates = []
    sleep_hours = []
    deep_hours = []
    light_hours = []
    rem_hours = []
    resting_hr = []
    bb_high = []
    bb_low = []
    stress_avg = []
    steps = []

    for r in reversed(health_rows):
        dates.append((r.get("日期", "") or "")[-5:])  # MM-DD
        sleep_hours.append(safe_float(r.get("睡眠时长(秒)", 0)) / 3600)
        deep_hours.append(safe_float(r.get("深睡(秒)", 0)) / 3600)
        light_hours.append(safe_float(r.get("浅睡(秒)", 0)) / 3600)
        rem_hours.append(safe_float(r.get("REM(秒)", 0)) / 3600)
        resting_hr.append(safe_float(r.get("静息心率", 0)))
        bb_high.append(safe_float(r.get("BodyBattery最高", 0)))
        bb_low.append(safe_float(r.get("BodyBattery最低", 0)))
        stress_avg.append(safe_float(r.get("平均压力", 0)))
        steps.append(safe_float(r.get("步数", 0)))

    fig, axes = plt.subplots(2, 3, figsize=(18, 10))
    fig.suptitle("健康数据仪表盘", fontsize=18, fontweight="bold", y=0.98)

    # 1. 睡眠结构（堆叠面积）
    ax = axes[0, 0]
    ax.stackplot(range(len(dates)),
                 deep_hours, light_hours, rem_hours,
                 labels=["深睡", "浅睡", "REM"],
                 colors=["#2C3E50", "#95A5A6", "#3498DB"], alpha=0.8)
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels(dates, rotation=45, ha="right")
    ax.set_ylabel("小时")
    ax.set_title("睡眠结构")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.2)

    # 2. 静息心率
    ax = axes[0, 1]
    hr_valid = [h if h > 0 else np.nan for h in resting_hr]
    ax.plot(range(len(dates)), hr_valid, "o-", color="#E74C3C", linewidth=2,
            markersize=8, markerfacecolor="white", markeredgewidth=2)
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels(dates, rotation=45, ha="right")
    ax.set_ylabel("bpm")
    ax.set_title("静息心率")
    ax.grid(alpha=0.3)

    # 3. Body Battery
    ax = axes[0, 2]
    bb_high_valid = [h if h > 0 else np.nan for h in bb_high]
    bb_low_valid = [l if l > 0 else np.nan for l in bb_low]
    ax.fill_between(range(len(dates)), bb_low_valid, bb_high_valid,
                    color="#2ECC71", alpha=0.3)
    ax.plot(range(len(dates)), bb_high_valid, "o-", color="#27AE60",
            linewidth=2, markersize=6, label="最高")
    ax.plot(range(len(dates)), bb_low_valid, "s--", color="#E74C3C",
            linewidth=2, markersize=6, label="最低")
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels(dates, rotation=45, ha="right")
    ax.set_ylabel("分数")
    ax.set_title("Body Battery")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)

    # 4. 步数
    ax = axes[1, 0]
    steps_valid = [s if s > 0 else 0 for s in steps]
    bars = ax.bar(range(len(dates)), steps_valid, color="#3498DB",
                  edgecolor="white", linewidth=0.5)
    ax.axhline(y=np.mean([s for s in steps if s > 0]) if any(s > 0 for s in steps) else 0,
               color="#E74C3C", linestyle="--", alpha=0.7, label="日均")
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels(dates, rotation=45, ha="right")
    ax.set_ylabel("步数")
    ax.set_title("每日步数")
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)

    # 5. 压力
    ax = axes[1, 1]
    stress_valid = [s if s > 0 else np.nan for s in stress_avg]
    ax.fill_between(range(len(dates)), stress_valid, alpha=0.4, color="#9B59B6")
    ax.plot(range(len(dates)), stress_valid, "o-", color="#8E44AD",
            linewidth=2, markersize=8, markerfacecolor="white")
    ax.set_xticks(range(len(dates)))
    ax.set_xticklabels(dates, rotation=45, ha="right")
    ax.set_ylabel("压力等级")
    ax.set_title("平均压力")
    ax.grid(alpha=0.3)

    # 6. 汇总卡片
    ax = axes[1, 2]
    ax.axis("off")
    summary_lines = [
        f"数据天数: {len(dates)} 天",
        "",
        f"平均睡眠: {np.mean([s for s in sleep_hours if s > 0]) or 0:.1f} 小时",
        f"深睡占比: {np.mean([d/(s*3600)*3600 if s > 0 else 0 for d, s in zip(deep_hours, [x*3600 for x in sleep_hours])]):.0%}",
        "",
        f"平均静息HR: {np.mean([h for h in resting_hr if h > 0]) or 0:.0f} bpm",
        f"平均步数: {np.mean([s for s in steps if s > 0]) or 0:.0f}",
        f"平均压力: {np.mean([s for s in stress_avg if s > 0]) or 0:.1f}",
    ]
    for i, line in enumerate(summary_lines):
        ax.text(0.1, 0.9 - i * 0.08, line, transform=ax.transAxes,
                fontsize=12, verticalalignment="top",
                fontweight="bold" if i in (0,) else "normal")

    plt.tight_layout()
    filepath = CHART_DIR / "06_health_dashboard.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 图表 7：综合月历热力图
# ============================================================


def chart_calendar_heatmap(activities):
    """活动日历热力图（类似 GitHub 贡献图）"""
    if not activities:
        return

    # 统计每天的活动时长
    daily = {}
    for a in activities:
        dt = parse_time(a.get("开始时间", ""))
        if not dt:
            continue
        date_key = dt.strftime("%Y-%m-%d")
        daily.setdefault(date_key, 0)
        daily[date_key] += safe_float(a.get("时长(分)", 0))

    if not daily:
        return

    # 取最近 20 周
    today = datetime.now()
    weeks_back = 20
    start_date = today - timedelta(weeks=weeks_back * 7)

    # 构建周×天的矩阵
    week_labels = []
    data_matrix = np.zeros((7, weeks_back))
    data_matrix[:] = np.nan

    for i in range(weeks_back):
        week_start = start_date + timedelta(weeks=i)
        week_end = week_start + timedelta(days=6)
        week_labels.append(week_start.strftime("%m/%d"))
        for j in range(7):
            d = week_start + timedelta(days=j)
            date_key = d.strftime("%Y-%m-%d")
            if date_key in daily:
                data_matrix[j, i] = daily[date_key]

    fig, ax = plt.subplots(figsize=(16, 4))

    # 用 imshow 画热力图
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list(
        "activity", ["#F4F4F4", "#C6E48B", "#7BC96F", "#239A3B", "#196127"])

    im = ax.imshow(data_matrix, cmap=cmap, aspect="equal", vmin=0,
                   vmax=max(np.nanmax(data_matrix), 60))

    ax.set_xticks(range(weeks_back))
    ax.set_xticklabels(week_labels, rotation=45, ha="right", fontsize=7)
    ax.set_yticks(range(7))
    ax.set_yticklabels(["一", "二", "三", "四", "五", "六", "日"], fontsize=9)
    ax.set_title("活动热力图（颜色深浅 = 运动时长）", fontsize=14, fontweight="bold")

    # 颜色条
    cbar = plt.colorbar(im, ax=ax, orientation="horizontal", pad=0.15, shrink=0.8)
    cbar.set_label("运动时长 (分钟)")

    plt.tight_layout()

    filepath = CHART_DIR / "07_calendar_heatmap.png"
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
    print(f"  ✅ {filepath.name}")


# ============================================================
# 主流程
# ============================================================


def main():
    print("=" * 60)
    print("📈 佳明数据可视化")
    print("=" * 60)

    # 检查数据目录
    if not DATA_DIR.exists():
        print(f"❌ 数据目录不存在: {DATA_DIR}")
        print("   请先运行 garmin_export.py")
        sys.exit(1)

    # 加载数据
    activities = load_activities()
    health_rows = load_health()

    if not activities:
        print("❌ 没有活动数据，无法生成图表")
        sys.exit(1)

    # 生成图表
    print(f"\n🎨 正在生成图表 -> {CHART_DIR}/")
    print("-" * 40)

    chart_monthly_volume(activities)
    chart_pace_trend(activities)
    chart_activity_types(activities)
    chart_weekly_load(activities)
    chart_hr_distribution(activities)

    if health_rows:
        chart_health_dashboard(health_rows)

    chart_calendar_heatmap(activities)

    print("-" * 40)
    print(f"\n🎉 完成！共 7 张图表，保存在: {CHART_DIR.resolve()}")
    print("   可直接在文件管理器打开查看，或在 VSCode 中点击图片预览")


if __name__ == "__main__":
    main()
