#!/usr/bin/env python3
"""
佳明 Connect 数据导出工具
支持：活动列表、详细数据、FIT文件下载、健康数据趋势
"""

import csv
import io
import json
import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

# ============================================================
# 配置区
# ============================================================

# 中国用户使用 connect.garmin.cn，国际用户使用 connect.garmin.com
USE_CHINA_SERVER = True  # 中国版 connect.garmin.cn

# 输出目录（始终在桌面）
OUTPUT_DIR = Path.home() / "Desktop" / "garmin_data"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Token 持久化目录（免重复登录）
TOKEN_DIR = Path.home() / ".garminconnect"
TOKEN_DIR.mkdir(parents=True, exist_ok=True)

# 要下载的活动类型（空列表 = 全部）
ACTIVITY_TYPES = []  # 如: ["running", "cycling", "swimming", "walking", "hiking"]

# 下载最近多少天的活动
DAYS_BACK = 365  # 最近一年的数据

# 是否下载 FIT 原始文件（文件较大，约 100KB-1MB/个）
DOWNLOAD_FIT = True

# FIT 下载并发数
FIT_WORKERS = 4

# 健康数据回溯天数
HEALTH_DAYS_BACK = 7

# 是否下载每条活动的详细 JSON + 心率时间序列
DOWNLOAD_ACTIVITY_DETAILS = True

# 导出后自动生成可视化图表
AUTO_VISUALIZE = True

# ============================================================
# 登录
# ============================================================


def login():
    """登录佳明 Connect — token 有效则完全免输入，过期仅需密码"""

    token_path = str(TOKEN_DIR)
    email_file = TOKEN_DIR / "email.txt"

    # ---- 读取已保存的 email ----
    saved_email = os.environ.get("GARMIN_EMAIL")
    if not saved_email and email_file.exists():
        saved_email = email_file.read_text().strip()

    # ---- 尝试静默登录（token 有效 + 有 email） ----
    if saved_email:
        password = os.environ.get("GARMIN_PASSWORD")
        if not password:
            # 先尝试用 token 直接恢复，不需要密码
            try:
                api = Garmin(
                    saved_email,
                    "",  # 空密码，token 有效就不需要
                    is_cn=USE_CHINA_SERVER,
                )
                api.login(tokenstore=token_path)
                print("✅ 已从本地恢复登录态，无需重新输入")
                return api
            except Exception:
                # token 过期，需要密码
                pass

    # ---- token 无效，需要用户输入 ----
    email = saved_email or input("📧 佳明账号邮箱: ").strip()

    if email and email_file.exists():
        print(f"📧 账号: {email}")
    password = os.environ.get("GARMIN_PASSWORD") or input("🔑 密码: ").strip()

    if not email or not password:
        print("❌ 邮箱和密码不能为空")
        sys.exit(1)

    def prompt_mfa():
        return input("📲 需要两步验证，请输入验证码 (邮箱/验证器): ").strip()

    try:
        print("⏳ 正在登录佳明 Connect...")
        api = Garmin(
            email,
            password,
            is_cn=USE_CHINA_SERVER,
            prompt_mfa=prompt_mfa,
        )
        api.login(tokenstore=token_path)
        # 登录成功，保存 email 供下次使用
        email_file.write_text(email)
        print("✅ 登录成功！")
        return api

    except GarminConnectConnectionError as e:
        print(f"❌ 网络连接失败: {e}")
        print("💡 检查网络，或尝试设置 USE_CHINA_SERVER = True")
        sys.exit(1)

    except GarminConnectTooManyRequestsError:
        print("❌ 请求太频繁，请稍后再试")
        sys.exit(1)

    except GarminConnectAuthenticationError as e:
        print(f"❌ 登录验证失败: {e}")
        print("\n💡 提示:")
        print("   1. 检查邮箱和密码是否正确")
        print("   2. 确认佳明 Connect 网站能正常登录")
        print("   3. 验证码是否输入正确/已过期")
        sys.exit(1)

    except Exception as e:
        print(f"❌ 未知错误: {e}")
        sys.exit(1)


# ============================================================
# 数据获取
# ============================================================


def get_activities(api, limit=100):
    """获取活动列表"""
    print(f"\n📊 正在获取活动列表（最多 {limit} 条）...")
    try:
        activities = api.get_activities(0, limit)
        print(f"✅ 获取到 {len(activities)} 条活动记录")
        return activities
    except Exception as e:
        print(f"❌ 获取活动列表失败: {e}")
        return []


def filter_activities(activities):
    """按日期和类型过滤活动"""
    if not activities:
        return []

    cutoff_date = datetime.now() - timedelta(days=DAYS_BACK)

    filtered = []
    skipped_date = 0
    skipped_type = 0

    for a in activities:
        # 日期过滤
        start_time = a.get("startTimeLocal") or a.get("startTimeGMT") or ""
        try:
            # 尝试常见格式: "2026-07-01 10:30:00" 或 "2026-07-01T10:30:00"
            start_str = start_time.replace("T", " ")[:19]
            activity_date = datetime.strptime(start_str, "%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError):
            # 解析失败，保留（可能是格式不同）
            activity_date = None

        if activity_date and activity_date < cutoff_date:
            skipped_date += 1
            continue

        # 类型过滤
        activity_type = (a.get("activityType", {}) or {}).get("typeKey", "")
        if ACTIVITY_TYPES and activity_type not in ACTIVITY_TYPES:
            skipped_type += 1
            continue

        filtered.append(a)

    if skipped_date:
        print(f"  🔍 过滤掉 {skipped_date} 条超过 {DAYS_BACK} 天的记录")
    if skipped_type:
        print(f"  🔍 过滤掉 {skipped_type} 条不符合类型 {ACTIVITY_TYPES} 的记录")
    print(f"  ✅ 剩余 {len(filtered)} 条活动")

    return filtered


def download_single_fit(api, activity_id, filepath):
    """下载单个活动的 FIT 文件（供多线程调用）"""
    if filepath.exists():
        return f"(已存在，跳过)"

    try:
        zip_data = api.download_activity(
            str(activity_id),
            dl_fmt=Garmin.ActivityDownloadFormat.ORIGINAL,
        )
        if not zip_data:
            return "❌ 返回空数据"

        with zipfile.ZipFile(io.BytesIO(zip_data)) as zf:
            fit_files = [n for n in zf.namelist() if n.endswith(".fit")]
            if fit_files:
                with open(filepath, "wb") as f:
                    f.write(zf.read(fit_files[0]))
            else:
                with open(filepath, "wb") as f:
                    f.write(zip_data)
        return "✅"
    except Exception as e:
        return f"❌ {e}"


def download_activity_details(api, activity_id):
    """下载单条活动的详细数据和心率时间序列"""
    result = {}
    try:
        result["details"] = api.get_activity(activity_id)
    except Exception:
        result["details"] = None

    try:
        result["heart_rate"] = api.get_heart_rates(activity_id)
    except Exception:
        result["heart_rate"] = None

    return result


def get_health_data_range(api, days_back=7):
    """获取过去 N 天的日常健康数据"""
    print(f"\n🫀 正在获取过去 {days_back} 天健康数据...")
    rows = []

    for i in range(days_back):
        date_str = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        day_label = (datetime.now() - timedelta(days=i)).strftime("%m-%d")
        row = {"日期": date_str}
        status = []

        # --- 步数：get_steps_data 返回 list[dict] ---
        try:
            steps_list = api.get_steps_data(date_str)
            if steps_list and isinstance(steps_list, list) and len(steps_list) > 0:
                first = steps_list[0]
                row["步数"] = (
                    first.get("totalSteps")
                    or first.get("steps")
                    or sum(s.get("steps", 0) for s in steps_list)
                )
            else:
                row["步数"] = ""
            status.append("步数")
        except Exception as e:
            row["步数"] = ""
            status.append(f"步数❌({e})")

        # --- 心率：get_heart_rates 返回 dict，失败会抛异常 ---
        try:
            hr = api.get_heart_rates(date_str)
            if hr and isinstance(hr, dict):
                row["静息心率"] = hr.get("restingHeartRate", "")
                row["最高心率"] = hr.get("maxHeartRate", "")
            else:
                row["静息心率"] = ""
                row["最高心率"] = ""
            status.append("心率")
        except Exception as e:
            row["静息心率"] = ""
            row["最高心率"] = ""
            status.append(f"心率❌({e})")

        # --- 睡眠：get_sleep_data 返回 dict (可能嵌套 dailySleepDTO) ---
        try:
            sleep = api.get_sleep_data(date_str)
            if sleep and isinstance(sleep, dict):
                # 部分版本数据在 dailySleepDTO 下
                dto = sleep.get("dailySleepDTO") or sleep
                row["睡眠时长(秒)"] = dto.get("sleepTimeSeconds", "")
                row["深睡(秒)"] = dto.get("deepSleepSeconds", "")
                row["浅睡(秒)"] = dto.get("lightSleepSeconds", "")
                row["REM(秒)"] = dto.get("remSleepSeconds", "")
            else:
                row["睡眠时长(秒)"] = ""
                row["深睡(秒)"] = ""
                row["浅睡(秒)"] = ""
                row["REM(秒)"] = ""
            status.append("睡眠")
        except Exception as e:
            row["睡眠时长(秒)"] = ""
            row["深睡(秒)"] = ""
            row["浅睡(秒)"] = ""
            row["REM(秒)"] = ""
            status.append(f"睡眠❌({e})")

        # --- Body Battery：get_body_battery(start, end) 返回 list[dict] ---
        try:
            bb_list = api.get_body_battery(date_str, date_str)
            if bb_list and isinstance(bb_list, list) and len(bb_list) > 0:
                bb_day = bb_list[0]
                row["BodyBattery最高"] = bb_day.get("charged", "")
                row["BodyBattery最低"] = bb_day.get("drained", "")
            else:
                row["BodyBattery最高"] = ""
                row["BodyBattery最低"] = ""
            status.append("BB")
        except Exception as e:
            row["BodyBattery最高"] = ""
            row["BodyBattery最低"] = ""
            status.append(f"BB❌({e})")

        # --- 压力：get_stress_data 返回 dict ---
        try:
            stress = api.get_stress_data(date_str)
            if stress and isinstance(stress, dict):
                row["平均压力"] = stress.get("averageStressLevel", "")
                row["最大压力"] = stress.get("maxStressLevel", "")
            else:
                row["平均压力"] = ""
                row["最大压力"] = ""
            status.append("压力")
        except Exception as e:
            row["平均压力"] = ""
            row["最大压力"] = ""
            status.append(f"压力❌({e})")

        rows.append(row)
        print(f"  [{day_label}] {' | '.join(status)}")

    return rows


# ============================================================
# 数据导出
# ============================================================


def export_activities_csv(activities, filepath):
    """导出活动摘要为 CSV"""
    if not activities:
        print("⚠️  没有活动数据可导出")
        return

    rows = []
    for a in activities:
        rows.append(
            {
                "活动ID": a.get("activityId"),
                "名称": a.get("activityName", ""),
                "类型": (a.get("activityType", {}) or {}).get("typeKey", ""),
                "开始时间": a.get("startTimeLocal", ""),
                "距离(km)": round(a.get("distance", 0) / 1000, 2) if a.get("distance") else 0,
                "时长(分)": round(a.get("duration", 0) / 60, 1) if a.get("duration") else 0,
                "平均心率": a.get("averageHR", ""),
                "最高心率": a.get("maxHR", ""),
                "卡路里": a.get("calories", ""),
                "平均配速(min/km)": format_pace(a),
                "平均速度(km/h)": (
                    round(a.get("averageSpeed", 0) * 3.6, 2)
                    if a.get("averageSpeed")
                    else 0
                ),
                "海拔上升(m)": a.get("elevationGain", ""),
                "训练负荷": a.get("activityTrainingLoad", ""),
                "有氧训练效果": a.get("aerobicTrainingEffect", ""),
                "无氧训练效果": a.get("anaerobicTrainingEffect", ""),
                "描述": (a.get("description") or "").replace("\n", " ")[:200],
            }
        )

    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"✅ 活动摘要已导出: {filepath} ({len(rows)} 条)")


def export_health_csv(health_rows, filepath):
    """导出健康数据为 CSV"""
    if not health_rows:
        print("⚠️  没有健康数据可导出")
        return

    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=health_rows[0].keys())
        writer.writeheader()
        writer.writerows(health_rows)

    print(f"✅ 健康数据已导出: {filepath} ({len(health_rows)} 天)")


def export_activities_json(data, filepath):
    """导出活动数据为 JSON"""
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    print(f"✅ 已导出: {filepath}")


def format_pace(activity):
    """将速度转换为配速 (min/km)"""
    speed = activity.get("averageSpeed")
    if not speed or speed == 0:
        return ""
    pace_min_per_km = 16.6667 / speed
    minutes = int(pace_min_per_km)
    seconds = int((pace_min_per_km - minutes) * 60)
    return f"{minutes}:{seconds:02d}"


# ============================================================
# 分析摘要
# ============================================================


def print_summary(activities):
    """打印数据概览"""
    if not activities:
        return

    print("\n" + "=" * 60)
    print("📈 数据概览")
    print("=" * 60)

    type_counts = {}
    total_distance = 0
    total_duration = 0
    total_calories = 0

    for a in activities:
        t = (a.get("activityType", {}) or {}).get("typeKey", "未知")
        type_counts[t] = type_counts.get(t, 0) + 1
        total_distance += a.get("distance", 0) or 0
        total_duration += a.get("duration", 0) or 0
        total_calories += a.get("calories", 0) or 0

    print(f"总活动数: {len(activities)}")
    print(f"总距离: {total_distance / 1000:.1f} km")
    print(f"总时长: {total_duration / 3600:.1f} 小时")
    print(f"总卡路里: {total_calories:,} kcal")

    print("\n活动类型分布:")
    for t, c in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"  {t}: {c} 次")


# ============================================================
# 主流程
# ============================================================


def main():
    print("=" * 60)
    print("🏃 佳明 Connect 数据导出工具")
    print(f"   服务器: {'中国版 (connect.garmin.cn)' if USE_CHINA_SERVER else '国际版 (connect.garmin.com)'}")
    print(f"   日期范围: 最近 {DAYS_BACK} 天")
    if ACTIVITY_TYPES:
        print(f"   活动类型: {', '.join(ACTIVITY_TYPES)}")
    print(f"   输出目录: {OUTPUT_DIR.resolve()}")
    print("=" * 60)

    # 1. 登录
    api = login()

    # 2. 获取活动列表
    all_activities = get_activities(api, limit=500)

    # 3. 按日期和类型过滤
    activities = filter_activities(all_activities)

    if activities:
        # 4. 导出活动摘要 CSV
        export_activities_csv(activities, OUTPUT_DIR / "activities.csv")

        # 5. 导出原始 JSON
        export_activities_json(activities, OUTPUT_DIR / "activities_raw.json")

        # 6. 下载 FIT 文件 + 活动详情（并行）
        if DOWNLOAD_FIT or DOWNLOAD_ACTIVITY_DETAILS:
            fit_dir = OUTPUT_DIR / "fit_files"
            fit_dir.mkdir(exist_ok=True)

            details_dir = OUTPUT_DIR / "activity_details"
            if DOWNLOAD_ACTIVITY_DETAILS:
                details_dir.mkdir(exist_ok=True)

            # 准备任务列表
            fit_tasks = []
            for a in activities:
                aid = a.get("activityId")
                name = a.get("activityName", f"activity_{aid}")
                date = (a.get("startTimeLocal", "") or "")[:10]
                safe_name = "".join(c for c in name if c.isalnum() or c in " _-")[:50]
                fit_filename = f"{date}_{safe_name}_{aid}.fit"
                fit_tasks.append((aid, fit_filename, fit_dir))

            # 并行下载 FIT 文件
            if DOWNLOAD_FIT:
                print(f"\n📥 正在下载 {len(fit_tasks)} 个 FIT 文件（{FIT_WORKERS} 线程并行）...")
                success = 0

                with ThreadPoolExecutor(max_workers=FIT_WORKERS) as executor:
                    futures = {
                        executor.submit(
                            download_single_fit,
                            api,
                            aid,
                            fit_dir / filename,
                        ): (i, filename)
                        for i, (aid, filename, fit_dir) in enumerate(fit_tasks)
                    }

                    for future in as_completed(futures):
                        i, filename = futures[future]
                        result = future.result()
                        if result == "✅":
                            success += 1
                            print(f"  [{i+1}/{len(fit_tasks)}] ✅ {filename}")
                        elif "(已存在，跳过)" in result:
                            success += 1
                            print(f"  [{i+1}/{len(fit_tasks)}] ⏭️  {filename} (已存在，跳过)")
                        else:
                            print(f"  [{i+1}/{len(fit_tasks)}] ⚠️  {filename} {result}")

                print(f"\n✅ FIT 文件: {success}/{len(fit_tasks)} 下载成功")

            # 下载活动详情（串行，避免触发限流）
            if DOWNLOAD_ACTIVITY_DETAILS:
                print(f"\n📋 正在下载 {len(fit_tasks)} 条活动详情...")
                detail_count = 0
                for i, (aid, fit_filename, _) in enumerate(fit_tasks):
                    detail_file = details_dir / f"{Path(fit_filename).stem}.json"
                    if detail_file.exists():
                        detail_count += 1
                        continue
                    result = download_activity_details(api, aid)
                    if result["details"]:
                        with open(detail_file, "w", encoding="utf-8") as f:
                            json.dump(result, f, ensure_ascii=False, indent=2, default=str)
                        detail_count += 1
                        print(f"  [{i+1}/{len(fit_tasks)}] ✅ {detail_file.name}")
                    else:
                        print(f"  [{i+1}/{len(fit_tasks)}] ⚠️  {detail_file.name} 获取失败")

                print(f"✅ 活动详情: {detail_count}/{len(fit_tasks)}")

        # 7. 打印概览
        print_summary(activities)

    # 8. 健康数据
    print("\n" + "-" * 40)
    try:
        health_rows = get_health_data_range(api, days_back=HEALTH_DAYS_BACK)
        if health_rows:
            export_health_csv(health_rows, OUTPUT_DIR / "health_data.csv")
            export_activities_json(health_rows, OUTPUT_DIR / "health_data.json")
    except Exception as e:
        print(f"⚠️  健康数据获取失败: {e}")

    print("\n" + "=" * 60)
    print("🎉 数据导出完成！")
    print(f"   所有文件保存在: {OUTPUT_DIR.resolve()}")
    print("=" * 60)

    # 自动生成可视化图表
    if AUTO_VISUALIZE:
        print()
        try:
            from garmin_visualize import main as visualize
            visualize()
        except ImportError:
            print("⚠️  未找到 garmin_visualize.py，跳过图表生成")
        except Exception as e:
            print(f"⚠️  图表生成失败: {e}")


if __name__ == "__main__":
    main()
