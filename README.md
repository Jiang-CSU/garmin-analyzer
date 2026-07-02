# 🏃 Garmin Connect Analyzer

一键导出佳明 Connect 数据并生成可视化图表。

## ✨ 功能

- **数据导出** — 活动列表、健康数据、FIT 原始文件一键下载
- **自动登录** — 首次输入密码后，token 持久化，后续完全免输入
- **数据可视化** — 7 张图表自动生成（月度运动量、配速趋势、心率分布、训练负荷、健康仪表盘…）
- **支持中国区** — 完美支持 connect.garmin.cn
- **多线程下载** — FIT 文件并行下载，数百条活动也很快

## 📦 安装

```bash
pip install -r requirements.txt
```

## 🚀 使用

```bash
# 导出数据 + 自动生成图表
python garmin_export.py

# 仅重新生成图表（不拉取数据）
python garmin_visualize.py
```

首次运行会提示输入佳明账号密码（中国区用户默认已配置），之后自动免登录。

## 📊 输出

```
garmin_data/
├── activities.csv          # 活动摘要（Excel 可直接打开）
├── activities_raw.json     # 活动列表原始数据
├── health_data.csv         # 每日健康趋势
├── fit_files/              # FIT 原始文件
├── activity_details/       # 每条活动详细数据
└── charts/                 # 可视化图表
    ├── 01_monthly_volume.png
    ├── 02_pace_trend.png
    ├── 03_activity_types.png
    ├── 04_weekly_load.png
    ├── 05_hr_distribution.png
    ├── 06_health_dashboard.png
    └── 07_calendar_heatmap.png
```

## ⚙️ 配置

编辑 `garmin_export.py` 顶部的配置区：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `USE_CHINA_SERVER` | `True` | 中国区账号 |
| `DAYS_BACK` | `365` | 下载最近多少天 |
| `ACTIVITY_TYPES` | `[]` | 过滤活动类型（空=全部） |
| `DOWNLOAD_FIT` | `True` | 是否下载 FIT 文件 |
| `FIT_WORKERS` | `4` | 下载并发数 |
| `HEALTH_DAYS_BACK` | `7` | 健康数据回溯天数 |
| `AUTO_VISUALIZE` | `True` | 导出后自动出图 |

## 📄 License

MIT
