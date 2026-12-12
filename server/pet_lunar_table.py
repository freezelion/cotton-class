# -*- coding: utf-8 -*-
"""农历关键日期**人工校正表**（117 v2 / S5）。

拍板（任务书 §2.1）：每年人工校正一次的**纯数据表**，不做运行时农历推算——
最稳，表缺失的年份由 `pet_lunar` 降级（该节日不显示、不崩）。

每条记录：{"year": 2027, "lunar": "1-1", "name": "春节", "gregorian": "2027-02-06"}
· `year` = 节日所在的**公历年份**（春节 2027 → 2027-02-06）。
· `lunar` = "农历月-日"，除夕的 "12-29"/"12-30" 仅备查：节日窗口一律按
  春节 ± 偏移推（见 pet_lunar.FESTIVALS），不依赖这个字段。
· 覆盖 2026–2030；来源为公开万年历人工核对（2025–2029 连续五年无年三十，
  故 2026–2029 的除夕是腊月廿九）。
"""

LUNAR_TABLE = (
    {"year": 2026, "lunar": "1-1",   "name": "春节", "gregorian": "2026-02-17"},
    {"year": 2026, "lunar": "1-15",  "name": "元宵", "gregorian": "2026-03-03"},
    {"year": 2026, "lunar": "5-5",   "name": "端午", "gregorian": "2026-06-19"},
    {"year": 2026, "lunar": "8-15",  "name": "中秋", "gregorian": "2026-09-25"},
    {"year": 2026, "lunar": "12-29", "name": "除夕", "gregorian": "2026-02-16"},

    {"year": 2027, "lunar": "1-1",   "name": "春节", "gregorian": "2027-02-06"},
    {"year": 2027, "lunar": "1-15",  "name": "元宵", "gregorian": "2027-02-20"},
    {"year": 2027, "lunar": "5-5",   "name": "端午", "gregorian": "2027-06-09"},
    {"year": 2027, "lunar": "8-15",  "name": "中秋", "gregorian": "2027-09-15"},
    {"year": 2027, "lunar": "12-29", "name": "除夕", "gregorian": "2027-02-05"},

    {"year": 2028, "lunar": "1-1",   "name": "春节", "gregorian": "2028-01-26"},
    {"year": 2028, "lunar": "1-15",  "name": "元宵", "gregorian": "2028-02-09"},
    {"year": 2028, "lunar": "5-5",   "name": "端午", "gregorian": "2028-05-28"},
    {"year": 2028, "lunar": "8-15",  "name": "中秋", "gregorian": "2028-10-03"},
    {"year": 2028, "lunar": "12-29", "name": "除夕", "gregorian": "2028-01-25"},

    {"year": 2029, "lunar": "1-1",   "name": "春节", "gregorian": "2029-02-13"},
    {"year": 2029, "lunar": "1-15",  "name": "元宵", "gregorian": "2029-02-27"},
    {"year": 2029, "lunar": "5-5",   "name": "端午", "gregorian": "2029-06-16"},
    {"year": 2029, "lunar": "8-15",  "name": "中秋", "gregorian": "2029-09-22"},
    {"year": 2029, "lunar": "12-29", "name": "除夕", "gregorian": "2029-02-12"},

    {"year": 2030, "lunar": "1-1",   "name": "春节", "gregorian": "2030-02-03"},
    {"year": 2030, "lunar": "1-15",  "name": "元宵", "gregorian": "2030-02-17"},
    {"year": 2030, "lunar": "5-5",   "name": "端午", "gregorian": "2030-06-05"},
    {"year": 2030, "lunar": "8-15",  "name": "中秋", "gregorian": "2030-09-12"},
    {"year": 2030, "lunar": "12-30", "name": "除夕", "gregorian": "2030-02-02"},
)
