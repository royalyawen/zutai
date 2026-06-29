#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build a multi-period historical replay and soft-measurement workbench.

- Base PDF history folder: /Users/royal/Desktop/data report/202634_2026326
- Supplemental March temperature PDF folder: /Users/royal/Downloads/LISHISHUJV/202634-2026326
- Existing derived history: outputs/formula_derivation_demo/proxy_timeseries.csv

Outputs under outputs/history_soft_measurement_replay:
- merged_timeseries_202634_2026326.csv
- proxy_timeseries_202634_2026326.csv
- stage_segments_202634_2026326.csv
- campaigns_202634_2026326.csv
- process_replay_multiperiod.html
"""

from __future__ import annotations

import csv
import os
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader


ROOT = Path("/Users/royal/Documents/锂辉石焙烧智能化控制系统")
OLD_OUT = ROOT / "outputs" / "formula_derivation_demo"
OUT = ROOT / "outputs" / "history_soft_measurement_replay"
DATA_NEW = Path("/Users/royal/Desktop/data report/202634_2026326")
MARCH_TEMP_DIR = Path("/Users/royal/Downloads/LISHISHUJV/202634-2026326")
JUNE_TEMP_PDF = Path("/Users/royal/Downloads/LISHISHUJV/202666-202668/20266600-2026682359中试线报表.pdf")
CACHE_VERSION = 7
TEXT_CATEGORIES = {"温度", "燃烧器", "皮带秤", "气体分析", "压差", "电机", "篦冷机"}
DATA_LINE_RE = re.compile(r"^(20\d{2}/\d{1,2}/\d{1,2}\s+\d{2}:\d{2})\s+(.+)$")
NUM_RE = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
JUNE_TEMP_HEADERS = [
    "TT-111501", "TT-111502", "TT-120201", "TT-120404", "TT-120405",
    "TT-121101", "TT-131601", "TT-410101", "TT-410102",
    "TT-CH1", "TT-CH2", "TT-CH3", "TT-CH4", "TT-CH5",
]
SUPPLEMENTAL_TEMP_HEADERS = set(JUNE_TEMP_HEADERS)
TEMP_FIELD_LABELS = {
    "TT-111501": "高温袋收尘器进口温度",
    "TT-111502": "高温袋收尘器出口温度",
    "TT-120201": "窑头罩温度监测",
    "TT-120404": "篦冷机出风口温度监测",
    "TT-120405": "篦冷机下料温度监测",
    "TT-121101": "收尘器进口温度监测",
    "TT-131601": "收尘器入口温度监测",
    "TT-410101": "循环水进口温度",
    "TT-410102": "循环水出口温度",
    "TT-CH1": "窑筒体无线测温1",
    "TT-CH2": "窑筒体无线测温2",
    "TT-CH3": "窑筒体无线测温3",
    "TT-CH4": "窑筒体无线测温4",
    "TT-CH5": "窑筒体无线测温5",
}
APPLICATION_TAGS = [
    {"tag": "PV.1103.FeedFlow", "name": "PV_1103_FeedFlow", "comment": "1103给料瞬时流量", "unit": "raw", "role": "process", "aliases": ["皮带秤/1103流量反馈"]},
    {"tag": "PV.1103.FeedTotal", "name": "PV_1103_FeedTotal", "comment": "1103累计给料量", "unit": "raw", "role": "process", "aliases": ["皮带秤/1103累计流量"]},
    {"tag": "PV.1305.FeedFlow.Ref", "name": "PV_1305_FeedFlow_Ref", "comment": "1305后段参考流量，不参与进料衡算", "unit": "raw", "role": "reference", "aliases": ["皮带秤/1305流量反馈"]},
    {"tag": "PV.1201.KilnSpeed", "name": "PV_1201_KilnSpeed", "comment": "回转窑转速，优先使用UX-1201_FA", "unit": "r/min", "role": "process", "aliases": ["电机/UX-1201_FA"]},
    {"tag": "PV.1201.VSD", "name": "PV_1201_VSD", "comment": "回转窑变频参考", "unit": "Hz", "role": "reference", "aliases": ["电机/UX-1201-VSD"]},
    {"tag": "PV.1203.FuelFlow", "name": "PV_1203_FuelFlow", "comment": "1203燃气流量反馈", "unit": "Nm3/h", "role": "process", "aliases": ["燃烧器/1203燃气流量反馈"]},
    {"tag": "PV.1203.FuelPressure", "name": "PV_1203_FuelPressure", "comment": "1203燃气压力反馈", "unit": "raw", "role": "process", "aliases": ["燃烧器/1203燃气压力反馈"]},
    {"tag": "PV.1203.AirFlow", "name": "PV_1203_AirFlow", "comment": "1203一次风机流量", "unit": "raw", "role": "process", "aliases": ["燃烧器/1203一次风机流量"]},
    {"tag": "PV.1203.AirPressure", "name": "PV_1203_AirPressure", "comment": "1203一次风机压力", "unit": "raw", "role": "process", "aliases": ["燃烧器/1203一次风机压力"]},
    {"tag": "PV.1203.AirFreq", "name": "PV_1203_AirFreq", "comment": "1203风机频率反馈", "unit": "Hz", "role": "process", "aliases": ["燃烧器/1203风机频率反馈"]},
    {"tag": "PV.Gas.O2", "name": "PV_Gas_O2", "comment": "气体分析O2", "unit": "%", "role": "process", "aliases": ["气体分析/O2", "O2"]},
    {"tag": "PV.Gas.CO", "name": "PV_Gas_CO", "comment": "气体分析CO", "unit": "ppm", "role": "process", "aliases": ["气体分析/CO", "CO"]},
    {"tag": "PV.Gas.NO", "name": "PV_Gas_NO", "comment": "气体分析NO", "unit": "ppm", "role": "process", "aliases": ["气体分析/NO", "NO"]},
    {"tag": "PV.Gas.SO2", "name": "PV_Gas_SO2", "comment": "气体分析SO2", "unit": "ppm", "role": "process", "aliases": ["气体分析/SO2", "SO2"]},
    {"tag": "PV.Pressure.Head", "name": "PV_Pressure_Head", "comment": "窑头压力", "unit": "Pa", "role": "process", "aliases": ["压差/PT-120201", "PT-120201"]},
    {"tag": "PV.Pressure.Tail", "name": "PV_Pressure_Tail", "comment": "窑尾压力", "unit": "Pa", "role": "process", "aliases": ["压差/PT-111308", "PT-111308"]},
    {"tag": "PV.Preheat.Level", "name": "PV_Preheat_Level", "comment": "按C1/C2/C3有效温度识别的预热级数", "unit": "level", "role": "derived", "aliases": ["TT-C1", "TT-C2", "TT-C3"]},
    {"tag": "PV.Stage.Code", "name": "PV_Stage_Code", "comment": "历史回放阶段编码", "unit": "", "role": "derived", "aliases": ["stage"]},
    {"tag": "PV.Temp.CoreProxy", "name": "PV_Temp_CoreProxy", "comment": "温度代理，用于趋势和热平衡观测", "unit": "C", "role": "derived", "aliases": ["temp_core_C"]},
    {"tag": "PV.Temp.KilnHead", "name": "PV_Temp_KilnHead", "comment": "窑头罩温度监测", "unit": "C", "role": "process", "aliases": ["TT-120201"]},
    {"tag": "PV.Temp.Shell.Robust", "name": "PV_Temp_Shell_Robust", "comment": "CH1-CH5壳温鲁棒聚合", "unit": "C", "role": "derived", "aliases": ["TT-CH1", "TT-CH2", "TT-CH3", "TT-CH4", "TT-CH5"]},
    {"tag": "PV.Temp.Shell.Avg", "name": "PV_Temp_Shell_Avg", "comment": "CH1-CH5壳温普通均值", "unit": "C", "role": "derived", "aliases": ["TT-CH1", "TT-CH2", "TT-CH3", "TT-CH4", "TT-CH5"]},
    {"tag": "PV.Temp.Shell.Spread", "name": "PV_Temp_Shell_Spread", "comment": "CH1-CH5壳温极差", "unit": "C", "role": "derived", "aliases": ["TT-CH1", "TT-CH2", "TT-CH3", "TT-CH4", "TT-CH5"]},
    {"tag": "PV.Temp.Shell.Count", "name": "PV_Temp_Shell_Count", "comment": "CH1-CH5有效测点数", "unit": "count", "role": "derived", "aliases": ["TT-CH1", "TT-CH2", "TT-CH3", "TT-CH4", "TT-CH5"]},
    {"tag": "PV.Temp.BagIn", "name": "PV_Temp_BagIn", "comment": "高温袋收尘器进口温度", "unit": "C", "role": "process", "aliases": ["TT-111501"]},
    {"tag": "PV.Temp.BagOut", "name": "PV_Temp_BagOut", "comment": "高温袋收尘器出口温度", "unit": "C", "role": "process", "aliases": ["TT-111502"]},
    {"tag": "PV.Temp.CoolerAirOut", "name": "PV_Temp_CoolerAirOut", "comment": "篦冷机出风口温度", "unit": "C", "role": "process", "aliases": ["TT-120404"]},
    {"tag": "PV.Temp.CoolerDischarge", "name": "PV_Temp_CoolerDischarge", "comment": "篦冷机下料温度", "unit": "C", "role": "process", "aliases": ["TT-120405"]},
    {"tag": "SM.TSoft", "name": "SM_TSoft", "comment": "软测量物料温度", "unit": "C", "role": "soft_measurement", "aliases": ["T_soft"]},
    {"tag": "SM.TRxn", "name": "SM_TRxn", "comment": "映射后的料芯反应温度", "unit": "C", "role": "soft_measurement", "aliases": ["T_rxn"]},
    {"tag": "SM.XPhys", "name": "SM_XPhys", "comment": "机理积分转化率", "unit": "fraction", "role": "soft_measurement", "aliases": ["X_phys"]},
    {"tag": "SM.XHat", "name": "SM_XHat", "comment": "灰箱软测量转化率", "unit": "fraction", "role": "soft_measurement", "aliases": ["Xhat"]},
    {"tag": "SM.Confidence", "name": "SM_Confidence", "comment": "软测量置信度", "unit": "fraction", "role": "soft_measurement", "aliases": ["confidence"]},
    {"tag": "SM.Keff", "name": "SM_Keff", "comment": "有效动力学速率常数", "unit": "1/min", "role": "soft_measurement", "aliases": ["k_eff"]},
    {"tag": "SM.Residual.Temp", "name": "SM_Residual_Temp", "comment": "观测温度与软测温度残差", "unit": "C", "role": "soft_measurement", "aliases": ["T_meas-T_soft"]},
    {"tag": "SM.Tau", "name": "SM_Tau", "comment": "估计停留时间", "unit": "min", "role": "soft_measurement", "aliases": ["tau"]},
    {"tag": "SM.ThetaDead", "name": "SM_ThetaDead", "comment": "估计总迟滞时间", "unit": "min", "role": "soft_measurement", "aliases": ["theta_dead"]},
    {"tag": "SM.ShellPenalty", "name": "SM_ShellPenalty", "comment": "壳温极差置信惩罚", "unit": "fraction", "role": "soft_measurement", "aliases": ["C_shell"]},
]
for i in range(1, 6):
    APPLICATION_TAGS.append({
        "tag": f"PV.Temp.Shell.CH{i}",
        "name": f"PV_Temp_Shell_CH{i}",
        "comment": f"窑筒体无线测温{i}",
        "unit": "C",
        "role": "process",
        "aliases": [f"TT-CH{i}"],
    })


HEADER_TEMPLATES = {
    ("燃烧器", ""): [
        "1113天然气调节阀1反馈", "1113天然气调节阀2反馈", "1113燃气压力反馈", "1113燃气流量反馈",
        "1113风机电流反馈", "1113风机频率反馈", "1203一次风机压力", "1203一次风机流量",
        "1203天然气调节阀反馈", "1203燃气压力反馈", "1203燃气流量反馈", "1203风机电流反馈", "1203风机频率反馈",
    ],
    ("皮带秤", ""): [
        "1103何重", "1103流量反馈", "1103流量给定", "1103累计流量", "1103速度",
        "1305何重", "1305流量反馈", "1305流量给定", "1305累计流量", "1305速度",
    ],
    ("气体分析", ""): ["CO", "NO", "O2", "SO2"],
    ("篦冷机", ""): ["1204油箱油温", "1204泵出口压力", "1204篦床频率反馈", "1204篦床频率给定"],
    ("电机", ""): [
        "LCP-120801", "UX-1101b_FA", "UX-1101c_FA", "UX-1104_FA", "UX-1105_FA", "UX-1106_FA",
        "UX-1108_FA", "UX-1109_FA", "UX-1111_FA", "UX-1116a_FA", "UX-1116-VSD", "UX-1201_FA",
    ],
    ("电机", "_1"): [
        "UX-1201-VSD", "UX-1204a1_FA", "UX-1204a2_FA", "UX-120501_FA", "UX-1207-VSD",
        "UX-1207a_FA", "UX-1308-VSD", "UX-1308_FA", "UX-1310_FA", "UX-1310a_FA",
    ],
}


def clean_text(value) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("\n", "")).strip()


def clean_header(value) -> str:
    return clean_text(value).replace(" ", "")


def parse_time(value: str):
    value = clean_text(value)
    for fmt in ("%Y/%m/%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    return None


def parse_float(value):
    text = clean_text(value)
    if text in ("", "-", "--", "nan", "None"):
        return None
    text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def stem_suffix(pdf_path: Path) -> str:
    m = re.search(r"(_\d+)$", pdf_path.stem)
    return m.group(1) if m else ""


def split_numeric_tail(text: str):
    return [parse_float(x.group(0)) for x in NUM_RE.finditer(text)]


def infer_text_header(category: str, pdf_path: Path, page_text: str):
    fixed = HEADER_TEMPLATES.get((category, stem_suffix(pdf_path))) or HEADER_TEMPLATES.get((category, ""))
    if fixed:
        return fixed
    for line in page_text.splitlines()[:12]:
        line = clean_text(line)
        if line.startswith("记录时间 "):
            return [clean_header(x) for x in line.split()[1:] if clean_header(x)]
    return []


def extract_pdf_text_records(pdf_path_str: str):
    pdf_path = Path(pdf_path_str)
    category = pdf_path.parent.name
    result = {
        "category": category,
        "file": pdf_path.name,
        "path": str(pdf_path),
        "pages": 0,
        "rows": 0,
        "headers": [],
        "records": [],
        "source_sample": [],
        "errors": [],
    }
    try:
        reader = PdfReader(str(pdf_path))
        result["pages"] = len(reader.pages)
        for page_index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            header = infer_text_header(category, pdf_path, text)
            if not header:
                continue
            if header not in result["headers"]:
                result["headers"].append(header)
            for line in text.splitlines():
                match = DATA_LINE_RE.match(clean_text(line))
                if not match:
                    continue
                ts = parse_time(match.group(1))
                if ts is None:
                    continue
                vals = split_numeric_tail(match.group(2))
                if not vals:
                    continue
                iso = ts.strftime("%Y-%m-%d %H:%M")
                result["rows"] += 1
                for raw, value in zip(header, vals):
                    if value is None:
                        continue
                    if category == "温度" and (value < -100 or value > 1500):
                        continue
                    col = f"{category}/{raw}"
                    result["records"].append((iso, col, value))
                    if len(result["source_sample"]) < 300:
                        result["source_sample"].append({
                            "timestamp": iso,
                            "column": col,
                            "value": value,
                            "pdf": str(pdf_path),
                            "page": page_index,
                            "table": "text",
                        })
    except Exception as exc:
        result["errors"].append(repr(exc))
    return result


def extract_june_temperature_records():
    """Extract the June 6-8 supplemental temperature page that carries CH1-CH5."""
    if not JUNE_TEMP_PDF.exists():
        return {}, [], {"path": str(JUNE_TEMP_PDF), "rows": 0, "errors": ["missing June temperature PDF"]}
    result = defaultdict(dict)
    sample = []
    audit = {"path": str(JUNE_TEMP_PDF), "rows": 0, "errors": []}
    try:
        reader = PdfReader(str(JUNE_TEMP_PDF))
        for page_index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            headers = None
            for line in text.splitlines()[:20]:
                line = clean_text(line)
                if line.startswith("记录时间 "):
                    headers = [clean_header(x) for x in line.split()[1:]]
                    break
            if not headers:
                continue
            for line in text.splitlines():
                match = DATA_LINE_RE.match(clean_text(line))
                if not match:
                    continue
                ts = parse_time(match.group(1))
                if ts is None:
                    continue
                vals = split_numeric_tail(match.group(2))
                if not vals:
                    continue
                iso = ts.strftime("%Y-%m-%d %H:%M")
                audit["rows"] += 1
                for raw, value in zip(headers, vals):
                    if raw not in JUNE_TEMP_HEADERS:
                        continue
                    value = valid_value(value, "temp")
                    if value is None:
                        continue
                    col = f"温度/{JUNE_TEMP_PDF.stem}/{raw}"
                    result[iso][col] = value
                    if len(sample) < 5000:
                        sample.append({
                            "timestamp": iso,
                            "column": col,
                            "value": value,
                            "pdf": str(JUNE_TEMP_PDF),
                            "page": page_index,
                            "table": "supplemental_temperature",
                        })
    except Exception as exc:
            audit["errors"].append(repr(exc))
    return dict(result), sample, audit


def extract_supplemental_temperature_pdf(pdf_path: Path):
    result = defaultdict(dict)
    sample = []
    audit = {
        "file": pdf_path.name,
        "path": str(pdf_path),
        "pages": 0,
        "rows": 0,
        "matched_rows": 0,
        "headers": [],
        "errors": [],
    }
    try:
        reader = PdfReader(str(pdf_path))
        audit["pages"] = len(reader.pages)
        for page_index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            headers = None
            for line in text.splitlines()[:20]:
                line = clean_text(line)
                if line.startswith("记录时间 "):
                    headers = [clean_header(x) for x in line.split()[1:]]
                    break
            if not headers:
                continue
            if headers not in audit["headers"]:
                audit["headers"].append(headers)
            matched_cols = [h for h in headers if h in SUPPLEMENTAL_TEMP_HEADERS]
            if not matched_cols:
                continue
            for line in text.splitlines():
                match = DATA_LINE_RE.match(clean_text(line))
                if not match:
                    continue
                ts = parse_time(match.group(1))
                if ts is None:
                    continue
                vals = split_numeric_tail(match.group(2))
                if not vals:
                    continue
                iso = ts.strftime("%Y-%m-%d %H:%M")
                audit["rows"] += 1
                row_matched = False
                for raw, value in zip(headers, vals):
                    if raw not in SUPPLEMENTAL_TEMP_HEADERS:
                        continue
                    value = valid_value(value, "temp")
                    if value is None:
                        continue
                    col = f"温度/{pdf_path.stem}/{raw}"
                    result[iso][col] = value
                    row_matched = True
                    if len(sample) < 2500:
                        sample.append({
                            "timestamp": iso,
                            "column": col,
                            "value": value,
                            "pdf": str(pdf_path),
                            "page": page_index,
                            "table": "supplemental_temperature",
                        })
                if row_matched:
                    audit["matched_rows"] += 1
    except Exception as exc:
        audit["errors"].append(repr(exc))
    return dict(result), sample, audit


def merge_supplemental_temperature_dir(rows, source_sample=None):
    audit = {
        "path": str(MARCH_TEMP_DIR),
        "files": [],
        "rows": 0,
        "matched_rows": 0,
        "columns": [],
        "errors": [],
    }
    if not MARCH_TEMP_DIR.exists():
        audit["errors"].append("missing supplemental March temperature PDF folder")
        return audit
    by_ts = {r.get("timestamp"): r for r in rows}
    columns = set()
    for pdf_path in sorted(MARCH_TEMP_DIR.glob("*.pdf")):
        supplemental, sample, file_audit = extract_supplemental_temperature_pdf(pdf_path)
        audit["files"].append(file_audit)
        audit["rows"] += file_audit.get("rows", 0)
        audit["matched_rows"] += file_audit.get("matched_rows", 0)
        audit["errors"].extend(file_audit.get("errors", []))
        for ts, values in supplemental.items():
            target = by_ts.get(ts)
            if target is None:
                target = {"timestamp": ts}
                rows.append(target)
                by_ts[ts] = target
            target.update(values)
            columns.update(values)
        if source_sample is not None:
            source_sample.extend(sample[: max(0, 10000 - len(source_sample))])
    rows.sort(key=lambda r: r.get("timestamp") or "")
    audit["columns"] = sorted(columns)
    return audit


def merge_june_temperature_records(rows, source_sample=None):
    """Overlay supplemental June temperature columns on top of the older merged CSV."""
    supplemental, sample, audit = extract_june_temperature_records()
    by_ts = {r.get("timestamp"): r for r in rows}
    for ts, values in supplemental.items():
        target = by_ts.get(ts)
        if target is None:
            target = {"timestamp": ts}
            rows.append(target)
            by_ts[ts] = target
        target.update(values)
    rows.sort(key=lambda r: r.get("timestamp") or "")
    if source_sample is not None:
        source_sample.extend(sample)
    return audit


def num(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except Exception:
        return None


def valid_value(v, kind="generic"):
    v = num(v)
    if v is None:
        return None
    if kind == "temp" and (v < -100 or v > 1500):
        return None
    if kind in ("flow", "pressure", "freq") and abs(v) > 1_000_000:
        return None
    return v


def write_csv(path: Path, rows, fields, round_numeric=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: csv_value(row.get(k, ""), round_numeric) for k in fields})


def csv_value(value, round_numeric=False):
    if value is None:
        return ""
    if not round_numeric:
        return value
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return ""
        return round(value, 2)
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text):
            try:
                return round(float(text), 2)
            except ValueError:
                return value
    return value


def read_csv(path: Path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def extract_new_pdf_tables():
    cache_path = OUT / "extract_cache_202634_2026326.json"
    if cache_path.exists():
        with open(cache_path, "r", encoding="utf-8") as f:
            cache = json.load(f)
        if cache.get("version") == CACHE_VERSION:
            return cache["series"], cache["columns"], cache["audit"], cache["source_sample"]

    series = defaultdict(dict)
    columns = {}
    audit = []
    source_sample = []

    pdf_paths = sorted(p for p in DATA_NEW.glob("**/*.pdf") if p.parent.name in TEXT_CATEGORIES)
    workers = min(max((os.cpu_count() or 2) - 1, 1), 6)
    print(f"extracting {len(pdf_paths)} PDFs with {workers} workers", flush=True)
    completed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(extract_pdf_text_records, str(p)): p for p in pdf_paths}
        for fut in as_completed(futures):
            pdf_path = futures[fut]
            completed += 1
            pdf_info = fut.result()
            pdf_info["tables"] = "text"
            audit.append({k: pdf_info[k] for k in ("category", "file", "path", "pages", "tables", "rows", "headers", "errors")})
            for iso, col, value in pdf_info["records"]:
                raw = col.split("/", 1)[1] if "/" in col else col
                category = col.split("/", 1)[0] if "/" in col else ""
                columns.setdefault(col, {"column": col, "category": category, "raw_header": raw})
                current = series[iso].get(col)
                # Prefer real values over placeholders and avoid replacing good values with bad sentinels.
                if current is None or current == "":
                    series[iso][col] = value
                else:
                    series[iso][col] = value
            if len(source_sample) < 10000:
                source_sample.extend(pdf_info["source_sample"][: max(0, 10000 - len(source_sample))])
            print(f"[{completed:02d}/{len(pdf_paths)}] {pdf_path.parent.name}/{pdf_path.name}: {pdf_info['rows']} rows", flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    cache = {
        "version": CACHE_VERSION,
        "series": dict(series),
        "columns": columns,
        "audit": audit,
        "source_sample": source_sample,
    }
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    return cache["series"], cache["columns"], cache["audit"], cache["source_sample"]


def write_merged(series, columns):
    timestamps = sorted(series)
    cols = sorted(columns)
    rows = []
    for ts in timestamps:
        rec = {"timestamp": ts}
        for col in cols:
            rec[col] = series[ts].get(col, "")
        rows.append(rec)
    write_csv(OUT / "merged_timeseries_202634_2026326.csv", rows, ["timestamp"] + cols, round_numeric=True)
    return rows, cols


def ordered_headers_from_rows(rows):
    seen = []
    has = set()
    for row in rows:
        for key in row.keys():
            if key == "timestamp" or key in has:
                continue
            has.add(key)
            seen.append(key)
    return seen


def find_cols(headers, tokens, category=None):
    out = []
    for h in headers:
        if category and not h.startswith(category + "/"):
            continue
        raw = h.split("/", 1)[1] if "/" in h else h
        if any(token == raw or token in raw for token in tokens):
            out.append(h)
    return out


def find_cols_exact(headers, names, category=None):
    out = []
    for h in headers:
        if category and not h.startswith(category + "/"):
            continue
        raw = h.split("/", 1)[1] if "/" in h else h
        tail = raw.split("/")[-1]
        if raw in names or tail in names:
            out.append(h)
    return out


def first_val(row, cols, kind="generic"):
    for col in cols:
        v = valid_value(row.get(col), kind)
        if v is not None:
            return v
    return None


def max_val(row, cols, kind="generic"):
    vals = [valid_value(row.get(col), kind) for col in cols]
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def max_present(*vals):
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def stat_values(row, cols, kind="generic"):
    vals = [valid_value(row.get(col), kind) for col in cols]
    return [v for v in vals if v is not None]


def avg_val(row, cols, kind="generic"):
    vals = stat_values(row, cols, kind)
    return sum(vals) / len(vals) if vals else None


def median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    mid = len(vals) // 2
    if len(vals) % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / 2


def robust_shell_value(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) >= 5:
        core = vals[1:-1]
        return sum(core) / len(core)
    if len(vals) >= 3:
        return median(vals)
    return sum(vals) / len(vals)


def detect_preheat_level(row, threshold=80):
    level = 0
    for col in ("temp_c1_C", "temp_c2_C", "temp_c3_C"):
        v = row.get(col)
        if v is not None and v >= threshold:
            level += 1
    return level


def preheat_summary(rows):
    if not rows:
        return {"preheat_level": 0, "preheat_label": "无有效预热级", "preheat_coverage": 0}
    levels = [detect_preheat_level(r) for r in rows]
    avg_level = avg(levels) or 0
    max_level = max(levels) if levels else 0
    active = len([v for v in levels if v > 0]) / len(levels)
    level = int(round(avg_level))
    if max_level >= 3 and active >= 0.5:
        level = 3
    elif max_level >= 2 and active >= 0.5:
        level = 2
    elif max_level >= 1 and active >= 0.5:
        level = 1
    else:
        level = 0
    return {
        "preheat_level": level,
        "preheat_label": f"{level}级预热" if level else "无有效预热级",
        "preheat_coverage": active,
    }


def proxy_from_merged(rows, headers):
    cols = {
        "temp_shell": find_cols_exact(headers, ["TT-CH1", "TT-CH2", "TT-CH3", "TT-CH4", "TT-CH5"], "温度"),
        "temp_shell_ch1": find_cols_exact(headers, ["TT-CH1"], "温度"),
        "temp_shell_ch2": find_cols_exact(headers, ["TT-CH2"], "温度"),
        "temp_shell_ch3": find_cols_exact(headers, ["TT-CH3"], "温度"),
        "temp_shell_ch4": find_cols_exact(headers, ["TT-CH4"], "温度"),
        "temp_shell_ch5": find_cols_exact(headers, ["TT-CH5"], "温度"),
        "temp_tail": find_cols(headers, ["TT-111308"], "温度"),
        "temp_preheater": find_cols(headers, ["TT-111306"], "温度"),
        "temp_c1": find_cols(headers, ["TT-111301"], "温度"),
        "temp_c2": find_cols(headers, ["TT-111303"], "温度"),
        "temp_c3": find_cols(headers, ["TT-111305", "TT-111306"], "温度"),
        "temp_bag_in": find_cols_exact(headers, ["TT-111501"], "温度"),
        "temp_bag_out": find_cols_exact(headers, ["TT-111502"], "温度"),
        "temp_kiln_head": find_cols_exact(headers, ["TT-120201"], "温度"),
        "temp_cooler_air_out": find_cols_exact(headers, ["TT-120404"], "温度"),
        "temp_cooler_discharge": find_cols_exact(headers, ["TT-120405"], "温度"),
        "temp_dust_in_1211": find_cols_exact(headers, ["TT-121101"], "温度"),
        "temp_dust_in_1316": find_cols_exact(headers, ["TT-131601"], "温度"),
        "temp_cw_in": find_cols_exact(headers, ["TT-410101"], "温度"),
        "temp_cw_out": find_cols_exact(headers, ["TT-410102"], "温度"),
        "fuel_1113": find_cols(headers, ["1113燃气流量反馈"], "燃烧器"),
        "fuel_pressure_1113": find_cols(headers, ["1113燃气压力反馈"], "燃烧器"),
        "valve_1113_1": find_cols(headers, ["1113天然气调节阀1反馈"], "燃烧器"),
        "valve_1113_2": find_cols(headers, ["1113天然气调节阀2反馈"], "燃烧器"),
        "fan_current_1113": find_cols(headers, ["1113风机电流反馈"], "燃烧器"),
        "air_freq_1113": find_cols(headers, ["1113风机频率反馈"], "燃烧器"),
        "valve_1203": find_cols(headers, ["1203天然气调节阀反馈"], "燃烧器"),
        "fan_current_1203": find_cols(headers, ["1203风机电流反馈"], "燃烧器"),
        "fuel_1203": find_cols(headers, ["1203燃气流量反馈"], "燃烧器"),
        "fuel_pressure_1203": find_cols(headers, ["1203燃气压力反馈"], "燃烧器"),
        "air_1203": find_cols(headers, ["1203一次风机流量"], "燃烧器"),
        "air_freq_1203": find_cols(headers, ["1203风机频率反馈"], "燃烧器"),
        "air_pressure_1203": find_cols(headers, ["1203一次风机压力"], "燃烧器"),
        "feed_1103": find_cols(headers, ["1103流量反馈"], "皮带秤"),
        "feed_1305": find_cols(headers, ["1305流量反馈"], "皮带秤"),
        "feed_1103_set": find_cols(headers, ["1103流量给定"], "皮带秤"),
        "feed_1305_set": find_cols(headers, ["1305流量给定"], "皮带秤"),
        "feed_1103_total": find_cols(headers, ["1103累计流量"], "皮带秤"),
        "feed_1305_total": find_cols(headers, ["1305累计流量"], "皮带秤"),
        "o2": find_cols_exact(headers, ["O2"], "气体分析"),
        "co": find_cols_exact(headers, ["CO"], "气体分析"),
        "no": find_cols_exact(headers, ["NO"], "气体分析"),
        "so2": find_cols_exact(headers, ["SO2"], "气体分析"),
        "head_pressure": find_cols(headers, ["PT-120201"], "压差"),
        "tail_pressure": find_cols(headers, ["PT-111308"], "压差"),
        "motor_1104": find_cols(headers, ["UX-1104_FA"], "电机"),
        "motor_1105": find_cols(headers, ["UX-1105_FA"], "电机"),
        "motor_1106": find_cols(headers, ["UX-1106_FA"], "电机"),
        "motor_1108": find_cols(headers, ["UX-1108_FA"], "电机"),
        "motor_1109": find_cols(headers, ["UX-1109_FA"], "电机"),
        "kiln_speed_1201": find_cols(headers, ["UX-1201_FA"], "电机"),
        "vsd_1201": find_cols(headers, ["UX-1201-VSD"], "电机"),
        "cooler_oil_temp": find_cols(headers, ["1204油箱油温"], "篦冷机"),
        "cooler_freq": find_cols(headers, ["1204篦床频率反馈"], "篦冷机"),
    }
    proxy = []
    for r in rows:
        ch_vals = {
            "ch1": max_val(r, cols["temp_shell_ch1"], "temp"),
            "ch2": max_val(r, cols["temp_shell_ch2"], "temp"),
            "ch3": max_val(r, cols["temp_shell_ch3"], "temp"),
            "ch4": max_val(r, cols["temp_shell_ch4"], "temp"),
            "ch5": max_val(r, cols["temp_shell_ch5"], "temp"),
        }
        shell_vals = [v for v in ch_vals.values() if v is not None]
        temp_shell_avg = sum(shell_vals) / len(shell_vals) if shell_vals else None
        temp_shell_robust = robust_shell_value(shell_vals)
        temp_shell_max = max(shell_vals) if shell_vals else None
        temp_shell_min = min(shell_vals) if shell_vals else None
        temp_shell_spread = temp_shell_max - temp_shell_min if len(shell_vals) >= 2 else None
        temp_shell = temp_shell_robust
        temp_tail = max_val(r, cols["temp_tail"], "temp")
        temp_pre = max_val(r, cols["temp_preheater"], "temp")
        temp_c1 = max_val(r, cols["temp_c1"], "temp")
        temp_c2 = max_val(r, cols["temp_c2"], "temp")
        temp_c3 = max_val(r, cols["temp_c3"], "temp")
        temp_kiln_head = max_val(r, cols["temp_kiln_head"], "temp")
        temp_bag_in = max_val(r, cols["temp_bag_in"], "temp")
        temp_bag_out = max_val(r, cols["temp_bag_out"], "temp")
        temp_cooler_air_out = max_val(r, cols["temp_cooler_air_out"], "temp")
        temp_cooler_discharge = max_val(r, cols["temp_cooler_discharge"], "temp")
        temp_core = max_present(temp_kiln_head, temp_shell, temp_tail, temp_pre, temp_c3)
        fuel = first_val(r, cols["fuel_1203"], "flow")
        air = first_val(r, cols["air_1203"], "flow")
        feed1103 = first_val(r, cols["feed_1103"], "flow")
        feed1305 = first_val(r, cols["feed_1305"], "flow")
        feed = feed1103
        feed1103_total = first_val(r, cols["feed_1103_total"], "flow")
        feed1305_total = first_val(r, cols["feed_1305_total"], "flow")
        preheat_level = detect_preheat_level({"temp_c1_C": temp_c1, "temp_c2_C": temp_c2, "temp_c3_C": temp_c3})
        o2 = first_val(r, cols["o2"], "generic")
        co = first_val(r, cols["co"], "generic")
        no = first_val(r, cols["no"], "generic")
        so2 = first_val(r, cols["so2"], "generic")
        q_fuel = fuel * 35.8 * 0.90 if fuel is not None else None
        air_fuel = air / fuel if air is not None and fuel is not None and fuel > 0.5 else None
        rec = {
            "timestamp": r["timestamp"],
            "temp_shell_C": temp_shell,
            "temp_shell_avg_C": temp_shell_avg,
            "temp_shell_robust_C": temp_shell_robust,
            "temp_shell_max_C": temp_shell_max,
            "temp_shell_min_C": temp_shell_min,
            "temp_shell_spread_C": temp_shell_spread,
            "temp_shell_count": len(shell_vals),
            "temp_shell_ch1_C": ch_vals["ch1"],
            "temp_shell_ch2_C": ch_vals["ch2"],
            "temp_shell_ch3_C": ch_vals["ch3"],
            "temp_shell_ch4_C": ch_vals["ch4"],
            "temp_shell_ch5_C": ch_vals["ch5"],
            "temp_tail_C": temp_tail,
            "temp_preheater_C": temp_pre,
            "temp_c1_C": temp_c1,
            "temp_c2_C": temp_c2,
            "temp_c3_C": temp_c3,
            "temp_bag_in_C": temp_bag_in,
            "temp_bag_out_C": temp_bag_out,
            "temp_kiln_head_C": temp_kiln_head,
            "temp_cooler_air_out_C": temp_cooler_air_out,
            "temp_cooler_discharge_C": temp_cooler_discharge,
            "temp_dust_in_1211_C": max_val(r, cols["temp_dust_in_1211"], "temp"),
            "temp_dust_in_1316_C": max_val(r, cols["temp_dust_in_1316"], "temp"),
            "temp_cw_in_C": max_val(r, cols["temp_cw_in"], "temp"),
            "temp_cw_out_C": max_val(r, cols["temp_cw_out"], "temp"),
            "preheat_level": preheat_level,
            "temp_core_C": temp_core,
            "fuel_1113": first_val(r, cols["fuel_1113"], "flow"),
            "fuel_pressure_1113": first_val(r, cols["fuel_pressure_1113"], "pressure"),
            "valve_1113_1": first_val(r, cols["valve_1113_1"], "generic"),
            "valve_1113_2": first_val(r, cols["valve_1113_2"], "generic"),
            "fan_current_1113": first_val(r, cols["fan_current_1113"], "generic"),
            "air_freq_1113": first_val(r, cols["air_freq_1113"], "freq"),
            "valve_1203": first_val(r, cols["valve_1203"], "generic"),
            "fan_current_1203": first_val(r, cols["fan_current_1203"], "generic"),
            "fuel_1203": fuel,
            "fuel_pressure_1203": first_val(r, cols["fuel_pressure_1203"], "pressure"),
            "air_1203": air,
            "air_pressure_1203": first_val(r, cols["air_pressure_1203"], "pressure"),
            "air_freq_1203": first_val(r, cols["air_freq_1203"], "freq"),
            "air_fuel_ratio_proxy": air_fuel,
            "feed_1103": feed1103,
            "feed_1305": feed1305,
            "feed_1103_set": first_val(r, cols["feed_1103_set"], "flow"),
            "feed_1305_set": first_val(r, cols["feed_1305_set"], "flow"),
            "feed_1103_total": feed1103_total,
            "feed_1305_total": feed1305_total,
            "feed_total_proxy": feed1103_total,
            "feed_proxy": feed,
            "o2_pct": o2,
            "co": co,
            "no": no,
            "so2": so2,
            "head_pressure": first_val(r, cols["head_pressure"], "pressure"),
            "tail_pressure": first_val(r, cols["tail_pressure"], "pressure"),
            "motor_1104": first_val(r, cols["motor_1104"], "freq"),
            "motor_1105": first_val(r, cols["motor_1105"], "freq"),
            "motor_1106": first_val(r, cols["motor_1106"], "freq"),
            "motor_1108": first_val(r, cols["motor_1108"], "freq"),
            "motor_1109": first_val(r, cols["motor_1109"], "freq"),
            "kiln_speed_1201": first_val(r, cols["kiln_speed_1201"], "freq"),
            "vsd_1201": first_val(r, cols["vsd_1201"], "freq"),
            "cooler_oil_temp": first_val(r, cols["cooler_oil_temp"], "temp"),
            "cooler_freq": first_val(r, cols["cooler_freq"], "freq"),
            "q_fuel_scenario_MJ_h": q_fuel,
        }
        rec["stage"] = classify(rec)
        rec["safety_note"] = safety_note(rec)
        proxy.append(rec)
    return proxy, cols


def classify(row):
    temp = row.get("temp_core_C") or 0
    fuel = row.get("fuel_1203")
    air = row.get("air_1203")
    fuel_on = fuel is not None and fuel >= 5
    air_on = air is not None and air >= 20
    if not fuel_on and temp < 100:
        return "S0 冷态/停机"
    if fuel_on and temp < 250:
        return "S1 点火升温"
    if fuel_on and temp < 400:
        return "S2 升温过渡"
    if fuel_on and temp >= 400:
        return "S3 高温运行代理区"
    if not fuel_on and temp >= 100:
        return "S4 降温/余热"
    if air_on:
        return "S0 通风待机"
    return "S0 低负荷"


def safety_note(row):
    notes = []
    if row.get("o2_pct") is not None and row["o2_pct"] < 16:
        notes.append("O2偏低")
    if row.get("co") is not None and row["co"] > 0:
        notes.append("CO非零")
    if row.get("head_pressure") is not None and row["head_pressure"] > 0:
        notes.append("窑头罩压力为正/需核实")
    if row.get("temp_core_C") is not None and row["temp_core_C"] >= 400:
        notes.append("进入高温代理区")
    return "; ".join(notes)


def avg(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def positive_delta(values):
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return None
    total = 0.0
    has_delta = False
    prev = vals[0]
    for cur in vals[1:]:
        delta = cur - prev
        if delta >= 0:
            total += delta
            if delta > 0:
                has_delta = True
        prev = cur
    return total if has_delta else 0.0


def feed_mass_from_rows(rows):
    total1103 = positive_delta([r.get("feed_1103_total") for r in rows])
    total1305 = positive_delta([r.get("feed_1305_total") for r in rows])
    if total1103 is not None:
        return {
            "feed_total_1103": total1103 or 0,
            "feed_total_1305": total1305 or 0,
            "feed_total_raw": total1103 or 0,
            "feed_total_method": "1103累计流量正向差",
        }
    integral = sum(max(r.get("feed_proxy") or 0, 0) for r in rows) * 5 / 60
    return {
        "feed_total_1103": None,
        "feed_total_1305": total1305,
        "feed_total_raw": integral,
        "feed_total_method": "1103瞬时流量积分",
    }


def stage_segments(proxy):
    segments = []
    cur = None
    prev = None
    for row in proxy:
        if cur is None or cur["stage"] != row["stage"]:
            if cur:
                cur["end"] = prev["timestamp"]
                segments.append(finalize_segment(cur))
            cur = {"stage": row["stage"], "start": row["timestamp"], "rows": []}
        cur["rows"].append(row)
        prev = row
    if cur:
        cur["end"] = proxy[-1]["timestamp"]
        segments.append(finalize_segment(cur))
    return segments


def finalize_segment(seg):
    rows = seg["rows"]
    feed_on = [r for r in rows if (r.get("feed_proxy") or 0) >= 50]
    feed_mass = feed_mass_from_rows(rows)
    preheat = preheat_summary(rows)
    return {
        "stage": seg["stage"],
        "start": seg["start"],
        "end": seg["end"],
        "points": len(rows),
        "duration_h": len(rows) * 5 / 60,
        "avg_temp_core_C": avg([r.get("temp_core_C") for r in rows]),
        "max_temp_core_C": max([r.get("temp_core_C") for r in rows if r.get("temp_core_C") is not None], default=None),
        "avg_fuel_1203": avg([r.get("fuel_1203") for r in rows]),
        "avg_feed_proxy": avg([r.get("feed_proxy") for r in rows]),
        "avg_kiln_speed_1201": avg([r.get("kiln_speed_1201") for r in rows]),
        "preheat_level": preheat["preheat_level"],
        "preheat_label": preheat["preheat_label"],
        "preheat_coverage": preheat["preheat_coverage"],
        "feed_total_raw": feed_mass["feed_total_raw"],
        "feed_total_1103": feed_mass["feed_total_1103"],
        "feed_total_1305": feed_mass["feed_total_1305"],
        "feed_total_method": feed_mass["feed_total_method"],
        "feed_on_ratio": len(feed_on) / len(rows) if rows else None,
        "avg_o2_pct": avg([r.get("o2_pct") for r in rows]),
    }


def detect_campaigns(proxy):
    def stable_cold_at(index, threshold=120, fuel_threshold=1, points=6):
        if index < 0:
            return True
        start = max(0, index - points + 1)
        block = proxy[start:index + 1]
        return len(block) >= min(points, index + 1) and all(
            (r.get("fuel_1203") or 0) < fuel_threshold and (r.get("temp_core_C") or 999) < threshold
            for r in block
        )

    campaigns = []
    high = [i for i, r in enumerate(proxy) if (r.get("temp_core_C") or 0) >= 400 and (r.get("fuel_1203") or 0) >= 5]
    if not high:
        return campaigns
    clusters = []
    start = prev = high[0]
    for idx in high[1:]:
        if idx - prev <= 24:
            prev = idx
        else:
            clusters.append((start, prev))
            start = prev = idx
    clusters.append((start, prev))

    for n, (hs, he) in enumerate(clusters, start=1):
        s = hs
        while s > 0:
            if stable_cold_at(s - 1):
                break
            s -= 1
        e = he
        while e < len(proxy) - 1:
            block = proxy[e:min(len(proxy), e + 12)]
            if len(block) >= 6 and all((r.get("fuel_1203") or 0) < 1 and (r.get("temp_core_C") or 999) < 120 for r in block):
                break
            e += 1
        sub = proxy[s:e + 1]
        prod_idx = [i for i, r in enumerate(sub) if (r.get("temp_core_C") or 0) >= 400 and (r.get("fuel_1203") or 0) >= 5]
        prod_start = s + prod_idx[0] if prod_idx else hs
        prod_end = s + prod_idx[-1] if prod_idx else he
        prod_rows = proxy[prod_start:prod_end + 1]
        feed_mass = feed_mass_from_rows(sub)
        prod_feed_mass = feed_mass_from_rows(prod_rows)
        preheat = preheat_summary(sub)
        complete = (proxy[s].get("temp_core_C") or 999) < 150 and (proxy[e].get("temp_core_C") or 999) < 180 and e > he
        campaigns.append({
            "name": f"完整过程 {n}",
            "start_index": s,
            "end_index": e,
            "start": proxy[s]["timestamp"],
            "end": proxy[e]["timestamp"],
            "duration_h": (e - s + 1) * 5 / 60,
            "production_start_index": prod_start,
            "production_end_index": prod_end,
            "production_start": proxy[prod_start]["timestamp"],
            "production_end": proxy[prod_end]["timestamp"],
            "production_duration_h": (prod_end - prod_start + 1) * 5 / 60,
            "max_temp_core_C": max((r.get("temp_core_C") for r in sub if r.get("temp_core_C") is not None), default=None),
            "avg_fuel_1203": avg([r.get("fuel_1203") for r in sub]),
            "avg_kiln_speed_1201": avg([r.get("kiln_speed_1201") for r in sub]),
            "preheat_level": preheat["preheat_level"],
            "preheat_label": preheat["preheat_label"],
            "preheat_coverage": preheat["preheat_coverage"],
            "feed_total_raw": feed_mass["feed_total_raw"],
            "feed_total_1103": feed_mass["feed_total_1103"],
            "feed_total_1305": feed_mass["feed_total_1305"],
            "feed_total_method": feed_mass["feed_total_method"],
            "production_feed_total_raw": prod_feed_mass["feed_total_raw"],
            "feed_on_ratio": len([r for r in sub if (r.get("feed_proxy") or 0) >= 50]) / len(sub) if sub else None,
            "complete": complete,
        })
    return campaigns


def compact_for_html(proxy):
    out = []
    for r in proxy:
        feed = r.get("feed_proxy")
        temp_core = r.get("temp_core_C")
        fuel = r.get("fuel_1203")
        data_conf = 1.0
        if temp_core is None:
            data_conf *= 0.6
        if fuel is None:
            data_conf *= 0.8
        if feed is None:
            data_conf *= 0.9
        if (r.get("preheat_level") or 0) < 3:
            data_conf *= 0.95
        if r.get("o2_pct") is None:
            data_conf *= 0.9
        shell_spread = r.get("temp_shell_spread_C")
        if shell_spread is not None and shell_spread > 80:
            data_conf *= max(0.65, 1 - (shell_spread - 80) / 300)
        out.append({
            "t": r["timestamp"],
            "stage": r["stage"],
            "tempCore": temp_core,
            "tempShell": r.get("temp_shell_C"),
            "tempShellAvg": r.get("temp_shell_avg_C"),
            "tempShellRobust": r.get("temp_shell_robust_C"),
            "tempShellMax": r.get("temp_shell_max_C"),
            "tempShellMin": r.get("temp_shell_min_C"),
            "tempShellSpread": r.get("temp_shell_spread_C"),
            "tempShellCount": r.get("temp_shell_count"),
            "tempShellCh1": r.get("temp_shell_ch1_C"),
            "tempShellCh2": r.get("temp_shell_ch2_C"),
            "tempShellCh3": r.get("temp_shell_ch3_C"),
            "tempShellCh4": r.get("temp_shell_ch4_C"),
            "tempShellCh5": r.get("temp_shell_ch5_C"),
            "tempTail": r.get("temp_tail_C"),
            "tempPre": r.get("temp_preheater_C"),
            "tempC1": r.get("temp_c1_C"),
            "tempC2": r.get("temp_c2_C"),
            "tempC3": r.get("temp_c3_C"),
            "tempBagIn": r.get("temp_bag_in_C"),
            "tempBagOut": r.get("temp_bag_out_C"),
            "tempKilnHead": r.get("temp_kiln_head_C"),
            "tempCoolerAirOut": r.get("temp_cooler_air_out_C"),
            "tempCoolerDischarge": r.get("temp_cooler_discharge_C"),
            "tempDustIn1211": r.get("temp_dust_in_1211_C"),
            "tempDustIn1316": r.get("temp_dust_in_1316_C"),
            "tempCwIn": r.get("temp_cw_in_C"),
            "tempCwOut": r.get("temp_cw_out_C"),
            "preheatLevel": r.get("preheat_level"),
            "fuel": fuel,
            "fuelPressure": r.get("fuel_pressure_1203"),
            "air": r.get("air_1203"),
            "airPressure": r.get("air_pressure_1203"),
            "airFreq": r.get("air_freq_1203"),
            "airFuel": r.get("air_fuel_ratio_proxy"),
            "feed": feed,
            "feed1103": r.get("feed_1103"),
            "feed1305": r.get("feed_1305"),
            "feed1103Set": r.get("feed_1103_set"),
            "feed1305Set": r.get("feed_1305_set"),
            "feed1103Total": r.get("feed_1103_total"),
            "feed1305Total": r.get("feed_1305_total"),
            "feedTotal": r.get("feed_total_proxy"),
            "o2": r.get("o2_pct"),
            "co": r.get("co"),
            "no": r.get("no"),
            "so2": r.get("so2"),
            "headPressure": r.get("head_pressure"),
            "tailPressure": r.get("tail_pressure"),
            "motor1105": r.get("motor_1105"),
            "kilnSpeed": r.get("kiln_speed_1201"),
            "kilnVsd": r.get("vsd_1201"),
            "coolerOilTemp": r.get("cooler_oil_temp"),
            "coolerFreq": r.get("cooler_freq"),
            "qFuelMjH": r.get("q_fuel_scenario_MJ_h"),
            "dataConfidence": data_conf,
            "note": r.get("safety_note"),
        })
    return out


def load_old_dataset():
    merged_path = OLD_OUT / "merged_timeseries.csv"
    june_audit = None
    if merged_path.exists():
        rows = read_csv(merged_path)
        june_source_sample = []
        june_audit = merge_june_temperature_records(rows, june_source_sample)
        headers = ordered_headers_from_rows(rows)
        proxy, _ = proxy_from_merged(rows, headers)
        write_csv(OUT / "merged_timeseries_202666_202668_augmented.csv", rows, ["timestamp"] + headers, round_numeric=True)
        proxy_fields = [
            "timestamp", "stage", "temp_shell_C", "temp_shell_avg_C", "temp_shell_robust_C", "temp_shell_max_C", "temp_shell_min_C", "temp_shell_spread_C", "temp_shell_count",
            "temp_shell_ch1_C", "temp_shell_ch2_C", "temp_shell_ch3_C", "temp_shell_ch4_C", "temp_shell_ch5_C",
            "temp_tail_C", "temp_preheater_C", "temp_c1_C", "temp_c2_C", "temp_c3_C",
            "temp_bag_in_C", "temp_bag_out_C", "temp_kiln_head_C", "temp_cooler_air_out_C", "temp_cooler_discharge_C",
            "temp_dust_in_1211_C", "temp_dust_in_1316_C", "temp_cw_in_C", "temp_cw_out_C", "temp_core_C",
            "fuel_1113", "fuel_pressure_1113", "valve_1113_1", "valve_1113_2", "fan_current_1113", "air_freq_1113",
            "valve_1203", "fan_current_1203",
            "fuel_1203", "fuel_pressure_1203", "air_1203", "air_pressure_1203", "air_freq_1203", "air_fuel_ratio_proxy",
            "feed_1103", "feed_1305", "feed_1103_set", "feed_1305_set", "feed_1103_total", "feed_1305_total", "feed_total_proxy", "feed_proxy",
            "preheat_level", "o2_pct", "co", "no", "so2", "head_pressure", "tail_pressure", "motor_1104", "motor_1105", "motor_1106", "motor_1108", "motor_1109", "kiln_speed_1201", "vsd_1201",
            "cooler_oil_temp", "cooler_freq", "q_fuel_scenario_MJ_h", "safety_note",
        ]
        write_csv(OUT / "proxy_timeseries_202666_202668_augmented.csv", proxy, proxy_fields, round_numeric=True)
        write_csv(OUT / "source_trace_sample_202666_202668_temperature.csv", june_source_sample, ["timestamp", "column", "value", "pdf", "page", "table"], round_numeric=True)
        with open(OUT / "pdf_audit_202666_202668_temperature.json", "w", encoding="utf-8") as f:
            json.dump(june_audit, f, ensure_ascii=False, indent=2)
    else:
        path = OLD_OUT / "proxy_timeseries.csv"
        if not path.exists():
            return None
        raw = read_csv(path)
        proxy = []
        for r in raw:
            rec = {
                "timestamp": r["timestamp"],
                "stage": r.get("stage") or "",
                "temp_shell_C": num(r.get("temp_shell_C")),
                "temp_shell_avg_C": num(r.get("temp_shell_C")),
                "temp_shell_robust_C": num(r.get("temp_shell_C")),
                "temp_shell_max_C": num(r.get("temp_shell_C")),
                "temp_shell_min_C": num(r.get("temp_shell_C")),
                "temp_shell_spread_C": None,
                "temp_shell_count": 1 if num(r.get("temp_shell_C")) is not None else 0,
                "temp_shell_ch1_C": num(r.get("temp_shell_C")),
                "temp_shell_ch2_C": None,
                "temp_shell_ch3_C": None,
                "temp_shell_ch4_C": None,
                "temp_shell_ch5_C": None,
                "temp_tail_C": num(r.get("temp_tail_C")),
                "temp_preheater_C": num(r.get("temp_preheater_C")),
                "temp_c1_C": None,
                "temp_c2_C": None,
                "temp_c3_C": None,
                "temp_bag_in_C": None,
                "temp_bag_out_C": None,
                "temp_kiln_head_C": None,
                "temp_cooler_air_out_C": None,
                "temp_cooler_discharge_C": None,
                "temp_dust_in_1211_C": None,
                "temp_dust_in_1316_C": None,
                "temp_cw_in_C": None,
                "temp_cw_out_C": None,
                "preheat_level": 0,
            "temp_core_C": num(r.get("temp_core_C")),
            "fuel_1113": None,
            "fuel_pressure_1113": None,
            "valve_1113_1": None,
            "valve_1113_2": None,
            "fan_current_1113": None,
            "air_freq_1113": None,
            "valve_1203": None,
            "fan_current_1203": None,
            "fuel_1203": num(r.get("fuel_1203")),
            "fuel_pressure_1203": num(r.get("fuel_pressure_1203")),
            "air_1203": num(r.get("air_1203")),
            "air_pressure_1203": None,
            "air_freq_1203": None,
                "air_fuel_ratio_proxy": num(r.get("air_fuel_ratio_proxy")),
                "feed_1103": num(r.get("feed_1103")),
                "feed_1305": num(r.get("feed_1305")),
                "feed_1103_set": None,
                "feed_1305_set": None,
                "feed_1103_total": None,
                "feed_1305_total": None,
                "feed_total_proxy": None,
                "feed_proxy": num(r.get("feed_1103")),
                "o2_pct": num(r.get("o2_pct")),
                "co": num(r.get("co")),
                "no": num(r.get("no")),
            "so2": num(r.get("so2")),
            "head_pressure": num(r.get("head_pressure")),
            "tail_pressure": num(r.get("tail_pressure")),
            "motor_1104": None,
            "motor_1105": None,
            "motor_1106": None,
            "motor_1108": None,
            "motor_1109": None,
            "kiln_speed_1201": None,
            "vsd_1201": num(r.get("vsd_1201")),
            "cooler_oil_temp": None,
            "cooler_freq": None,
                "q_fuel_scenario_MJ_h": num(r.get("q_fuel_scenario_MJ_h")),
                "safety_note": r.get("safety_note") or "",
            }
            if not rec["stage"]:
                rec["stage"] = classify(rec)
            rec["preheat_level"] = detect_preheat_level(rec)
            proxy.append(rec)
    return {
        "id": "202666_202668",
        "label": "2026-06-06 至 2026-06-08 历史过程",
        "source": "已有抽取结果 + 新增温度PDF",
        "rows": compact_for_html(proxy),
        "segments": stage_segments(proxy),
        "campaigns": detect_campaigns(proxy),
        "temperatureAudit": june_audit,
    }


HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>锂辉石焙烧历史回放与软测量推演</title>
<style>
:root{--bg:#f4f6f5;--panel:#fff;--ink:#17211b;--muted:#5c6b66;--line:#cbd5d1;--green:#25a45b;--hot:#d94b35;--blue:#2e67c8;--gas:#c47a00;--purple:#7b4aa8}
*{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",Arial,sans-serif}
header{position:sticky;top:0;z-index:10;background:#fff;border-bottom:1px solid var(--line);padding:12px 18px;display:grid;grid-template-columns:minmax(320px,1fr) auto;gap:14px;align-items:center}
h1{margin:0;font-size:21px}.sub{margin-top:4px;color:var(--muted);font-size:12px}.toolbar{display:grid;grid-template-columns:auto auto auto auto;gap:8px;align-items:center}.toolbar label{font-size:12px;color:var(--muted)}select,button,input{font:inherit}select{height:32px;border:1px solid var(--line);border-radius:6px;background:#fff;padding:0 8px;max-width:270px}button{height:32px;border:1px solid #a9b5b0;background:#fff;border-radius:6px;padding:0 12px;cursor:pointer;font-weight:700}.segBtns{display:inline-flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}.segBtns button{border:0;border-right:1px solid var(--line);border-radius:0}.segBtns button:last-child{border-right:0}.segBtns button.active{background:#102019;color:#eafff2}
.layout{display:grid;grid-template-columns:minmax(360px,420px) minmax(0,1fr);gap:12px;width:100%;max-width:none;margin:0;padding:12px 14px 44px}.panel,.card{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px}.side{position:sticky;top:74px;align-self:start;max-height:calc(100vh - 88px);overflow:auto}.panel h2,.card h3{font-size:15px;margin:0 0 8px}.hint{font-size:12px;color:var(--muted);line-height:1.5}.rangeInfo{font-size:12px;line-height:1.55;background:#f6f9f7;border:1px solid #dce5e1;border-radius:6px;padding:8px;margin-top:8px}
details{border:1px solid #dde6e2;border-radius:7px;margin-bottom:8px;background:#fff}summary{cursor:pointer;padding:9px 10px;font-weight:800;font-size:13px;background:#f5f8f6}.paramGrid{display:grid;grid-template-columns:minmax(0,1fr) 104px;gap:8px 10px;padding:10px}.paramText{min-width:0;overflow-wrap:anywhere}.paramText label{display:block;font-weight:700;font-size:12px;line-height:1.25}.paramText small{display:block;color:var(--muted);font-size:11px;line-height:1.35;margin-top:2px}.paramGrid input{height:30px;border:1px solid var(--line);border-radius:5px;padding:3px 6px;font-size:12px;width:100%;font-variant-numeric:tabular-nums}
.viewBar{display:grid;grid-template-columns:auto minmax(220px,1fr) auto;gap:8px;align-items:center;margin:0 0 8px}.viewBar input{height:32px;border:1px solid var(--line);border-radius:6px;padding:0 8px;background:#fff;min-width:0}.model{height:560px;position:relative;overflow:hidden;background:#e8ecea;border:1px solid var(--line);border-radius:8px}.diagramStage{position:relative;width:1460px;height:560px;overflow:hidden;transform-origin:left top}.fuxaStage{display:none;width:100%;height:100%;min-height:420px;background:#f4f7f5}.fuxaStage iframe{display:block;width:100%;height:100%;border:0;background:#fff}.fuxaEmpty{height:100%;min-height:420px;display:grid;place-items:center;text-align:center;color:var(--muted);font-size:13px;line-height:1.7;padding:24px}.model.fuxaMode{background:#fff}.model.fuxaMode .diagramStage{display:none}.model.fuxaMode .fuxaStage{display:block}.gridbg{position:absolute;inset:0;width:100%;height:100%;background-image:radial-gradient(#8d9692 1px,transparent 1px);background-size:14px 14px;opacity:.75}.diagram{position:absolute;left:0;top:0;width:1460px;height:560px;transform-origin:left top}.equipment{position:absolute;background:linear-gradient(#d9dfdd,#abb4b1);border:2px solid #626d69;box-shadow:inset 0 0 10px rgba(255,255,255,.65)}.bin{clip-path:polygon(0 0,100% 0,100% 60%,63% 60%,50% 100%,37% 60%,0 60%)}.preheater{clip-path:polygon(0 0,100% 0,82% 70%,56% 70%,50% 100%,44% 70%,18% 70%)}.kiln{height:72px;border-radius:40px 16px 16px 40px;transform:rotate(-1.8deg);background:repeating-linear-gradient(90deg,#7e8783 0 22px,#b6bdb9 22px 44px,#eff0ed 44px 70px,#969f9b 70px 92px);background-size:136px 100%;animation:kilnRoll 1.6s linear infinite}.kilnHot{position:absolute;height:68px;border-radius:40px 16px 16px 40px;transform:rotate(-1.8deg);background:linear-gradient(90deg,rgba(217,75,53,0),rgba(217,75,53,.75),rgba(255,180,0,.5));pointer-events:none;opacity:.1}.pipe{position:absolute;background:#cbd3cf;border:1px solid #65706c}.pipe.gas{background:#f0d687;border-color:#b08314}.pipe.air{background:#c6d7ff;border-color:#4b68c8}.pipe.mat{background:#c9cfcb;border-color:#65706c}.flow{position:absolute;height:5px;background:linear-gradient(90deg,transparent,var(--green),transparent);background-size:90px 100%;opacity:.2;border-radius:5px;animation:flowMove 1.4s linear infinite}.flow.gas{background:linear-gradient(90deg,transparent,#d58a00,transparent);background-size:70px 100%}.flow.air{background:linear-gradient(90deg,transparent,#406ee8,transparent);background-size:70px 100%}.label{position:absolute;font-size:12px;text-align:center;font-weight:800;line-height:1.25}.tag{position:absolute;background:rgba(255,255,255,.92);border:1px solid #aeb9b4;border-radius:5px;padding:3px 5px;font-size:11px;line-height:1.22;min-width:74px;text-align:center;font-variant-numeric:tabular-nums;box-shadow:0 1px 3px rgba(0,0,0,.08)}.tag.hot{border-color:#df755f}.tag.pred{border-color:#2e67c8;background:#eef5ff}.tag.ref{border-color:#d3b044;background:#fffbed}.tag.state{border-color:#7b4aa8;background:#f7f1ff}.motor{position:absolute;width:26px;height:26px;border-radius:50%;background:#f7e518;border:2px solid #8d8d00;display:flex;align-items:center;justify-content:center;font-weight:900}.motor.run{animation:motorSpin 1.1s linear infinite}.valve{position:absolute;width:20px;height:20px;border:2px solid #25322d;background:#eef2ef;transform:rotate(45deg)}.fan{position:absolute;width:30px;height:30px;border-radius:50%;border:2px solid #4761c5;background:conic-gradient(#4761c5 0 20%,transparent 20% 40%,#4761c5 40% 60%,transparent 60% 80%,#4761c5 80%);animation:motorSpin 1s linear infinite}.flame{position:absolute;width:62px;height:28px;border-radius:70% 50% 55% 45%;background:radial-gradient(circle at 70% 50%,#fff36a 0 18%,#ff9b00 19% 45%,#e4311c 46% 75%,transparent 76%);filter:drop-shadow(0 0 10px #ff6500);transform-origin:left center;opacity:.25;animation:flamePulse .72s ease-in-out infinite alternate}.softMode .softGauge{box-shadow:0 0 0 3px rgba(46,103,200,.16),0 0 18px rgba(46,103,200,.24)}@keyframes kilnRoll{to{background-position:136px 0}}@keyframes flowMove{to{background-position:90px 0}}@keyframes motorSpin{to{transform:rotate(360deg)}}@keyframes flamePulse{from{filter:drop-shadow(0 0 6px #ff6500)}to{filter:drop-shadow(0 0 16px #ff6500)}}
.controls{display:grid;grid-template-columns:auto auto 1fr auto;gap:10px;align-items:center;margin:10px 0}.controls input[type=range]{width:100%}.timeRead{font-weight:800;font-variant-numeric:tabular-nums;min-width:145px;text-align:right}.trendHead{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:10px 0 6px;color:var(--muted);font-size:12px}.legend{display:flex;gap:10px;flex-wrap:wrap}.legend i{display:inline-block;width:18px;height:3px;border-radius:3px;margin-right:5px;vertical-align:middle}.chartShell{position:relative}canvas{width:100%;height:220px;display:block;background:#fff;border:1px solid var(--line);border-radius:8px}.chartTooltip{position:absolute;z-index:6;display:none;min-width:210px;max-width:280px;background:rgba(16,32,25,.96);color:#eafff2;border:1px solid rgba(234,255,242,.18);border-radius:7px;padding:8px 10px;font-size:12px;line-height:1.55;pointer-events:none;box-shadow:0 8px 24px rgba(0,0,0,.22)}.chartTooltip b{display:block;margin-bottom:3px}.effectNote{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:center;background:#f6f9f7;border:1px solid #dce5e1;border-radius:7px;padding:8px 10px;margin:0 0 8px;font-size:12px;color:var(--muted);line-height:1.45}.effectNote b{color:var(--ink)}.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:12px}.formula{font-family:Consolas,"SFMono-Regular",monospace;background:#102019;color:#eafff2;border-radius:7px;padding:9px;line-height:1.55;font-size:12px;overflow:auto;margin:7px 0}.result{background:#f6f9f7;border:1px solid #dce5e1;border-radius:6px;padding:8px;font-size:12px;line-height:1.55}.ok{color:#0f7b55;font-weight:700}.miss{color:#a75a00;font-weight:700}.impact{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.impact div{background:#f6f9f7;border:1px solid #dce5e1;border-radius:6px;padding:8px;font-size:12px}.impact b{display:block;font-size:17px;margin-top:4px}
@media(max-width:1100px){header{grid-template-columns:1fr}.toolbar{grid-template-columns:1fr 1fr}.layout{grid-template-columns:1fr}.side{position:static;max-height:none}.cards{grid-template-columns:1fr}.impact{grid-template-columns:repeat(2,1fr)}}
.tag.mini{min-width:48px;padding:2px 4px;font-size:10px}.tag.shell{border-color:#2e67c8;background:#eef5ff}.tag.aux{border-color:#78928a;background:#f8fbfa}.dataRibbon{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:0 0 8px}.dataChip{background:#f6f9f7;border:1px solid #dce5e1;border-radius:6px;padding:7px 8px;font-size:11px;line-height:1.35;min-width:0}.dataChip b{display:block;color:var(--ink);font-size:12px;margin-bottom:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.dataChip span{display:block;color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.actionBar{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin:10px 0}.actionBar button{height:30px;padding:0 6px;font-size:12px}.miniTable{border:1px solid #dce5e1;border-radius:6px;overflow:hidden;margin-top:8px}.miniRow{display:grid;grid-template-columns:86px 1fr;gap:8px;border-top:1px solid #e6eeea;padding:6px 8px;font-size:11px;line-height:1.35}.miniRow:first-child{border-top:0}.miniRow b{font-variant-numeric:tabular-nums}.logBox{max-height:180px;overflow:auto}.tagSearch{height:30px;border:1px solid var(--line);border-radius:5px;padding:3px 7px;width:100%;margin:8px 0 4px}.tagList{max-height:190px;overflow:auto}.tagRow{display:grid;grid-template-columns:92px 1fr;gap:8px;border-top:1px solid #e6eeea;padding:6px 8px;font-size:11px;line-height:1.35}.tagRow:first-child{border-top:0}.tagRow b{font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.tagRow span{color:var(--muted);overflow-wrap:anywhere}.pill{display:inline-block;border:1px solid #c7d2ce;border-radius:999px;padding:1px 6px;margin:1px 2px;font-size:10px;background:#fff}@media(max-width:1100px){.dataRibbon{grid-template-columns:repeat(2,minmax(0,1fr))}.viewBar{grid-template-columns:1fr}.viewBar .segBtns{width:max-content}}
</style>
</head>
<body>
<header>
  <div><h1>锂辉石焙烧历史回放与软测量推演</h1><div class="sub">支持 2026-03 历史数据与 2026-06 历史数据切换；可选择自动识别的完整升温-生产-冷却过程，并按 6.1-6.6 公式即时重算。</div></div>
  <div class="toolbar">
    <label>历史数据 <select id="datasetSelect"></select></label>
    <label>时间段 <select id="rangeSelect"></select></label>
    <div class="segBtns"><button id="flowMode" class="active">流程回放</button><button id="softMode">软测量推演</button></div>
    <button id="resetParams">重置参数</button>
  </div>
</header>
<main class="layout">
  <aside class="side">
    <section class="panel">
      <h2>可调参数输入</h2>
      <div class="hint">参数按模型分组。修改任意输入后，趋势曲线、预测物料温度、转化率和公式卡片会立即重算。</div>
      <div id="paramGroups"></div>
      <div class="rangeInfo">
        <b>标定与调参记录</b>
        <div class="hint">每次参数变化可记录一条快照，用于比较目标变化、导出标定样本，并为后续模型训练保留实验轨迹。</div>
        <div class="actionBar"><button id="recordTune">记录当前</button><button id="exportTune">导出JSON</button><button id="clearTune">清空记录</button></div>
        <div id="calibStatus" class="miniTable"></div>
        <div id="tuneLog" class="logBox"></div>
      </div>
      <div class="rangeInfo">
        <b>统一 Tag 合同</b>
        <div class="hint" id="tagSummary"></div>
        <input id="tagSearch" class="tagSearch" placeholder="搜索 tag / 说明 / 服务">
        <div id="tagList" class="miniTable tagList"></div>
      </div>
      <div class="rangeInfo" id="rangeInfo"></div>
    </section>
  </aside>
  <section>
    <div class="viewBar">
      <div class="segBtns"><button id="algView" class="active">算法图</button><button id="fuxaView">FUXA画面</button></div>
      <input id="fuxaUrlInput" placeholder="FUXA URL">
      <button id="loadFuxa">载入</button>
    </div>
    <div class="model" id="model">
      <div class="diagramStage"><div class="gridbg"></div><div class="diagram">
        <div class="tag state" id="preheatTag" style="left:22px;top:18px;min-width:126px">预热级数 --</div><div class="tag" id="gasTag" style="left:156px;top:18px;min-width:118px">烟气 --</div>
        <div class="pipe mat" style="left:70px;top:402px;width:515px;height:10px"></div><div class="flow" id="feedFlow" style="left:73px;top:404px;width:510px"></div>
        <div class="equipment bin" style="left:54px;top:218px;width:88px;height:140px"></div><div class="label" style="left:70px;top:272px;width:58px">1101<br>原料仓</div><div class="motor run" style="left:78px;top:374px">M</div><div class="tag" id="feedTag" style="left:117px;top:362px;min-width:96px">1103进料 --</div>
        <div class="equipment bin" style="left:242px;top:126px;width:88px;height:145px"></div><div class="label" style="left:266px;top:181px;width:42px">1115</div><div class="motor run" style="left:206px;top:245px">M</div><div class="tag ref" id="motor1105Tag" style="left:170px;top:214px">1105参考 --</div>
        <div class="pipe mat" style="left:410px;top:82px;width:8px;height:320px"></div><div class="pipe air" style="left:430px;top:70px;width:1050px;height:3px"></div><div class="flow air" id="airFlowTop" style="left:430px;top:70px;width:1050px"></div>
        <div class="motor run" style="left:315px;top:88px">M</div><div class="tag ref" id="m1104Tag" style="left:292px;top:54px">1104 --</div><div class="valve" style="left:353px;top:112px"></div><div class="tag ref" id="m1108Tag" style="left:342px;top:145px">1108 --</div><div class="motor run" style="left:402px;top:138px">M</div><div class="tag ref" id="m1109Tag" style="left:382px;top:170px">1109 --</div><div class="valve" style="left:438px;top:160px"></div><div class="tag ref" id="m1110Tag" style="left:430px;top:193px">1110 --</div><div class="motor run" style="left:430px;top:237px">M</div><div class="tag ref" id="m1111Tag" style="left:410px;top:269px">1111 --</div>
        <div class="equipment preheater" style="left:494px;top:96px;width:54px;height:76px"></div><div class="equipment preheater" style="left:538px;top:206px;width:54px;height:76px"></div><div class="equipment preheater" style="left:584px;top:318px;width:54px;height:76px"></div>
        <div class="label" style="left:506px;top:123px;width:30px">C1</div><div class="label" style="left:551px;top:233px;width:30px">C2</div><div class="label" style="left:597px;top:346px;width:30px">C3</div>
        <div class="tag" id="c1Tag" style="left:554px;top:92px">C1 --</div><div class="tag" id="c2Tag" style="left:599px;top:202px">C2 --</div><div class="tag" id="c3Tag" style="left:642px;top:314px">C3 --</div>
        <div class="equipment kiln" id="kilnBody" style="left:646px;top:386px;width:374px"></div><div class="kilnHot" id="kilnHot" style="left:646px;top:388px;width:374px"></div><div class="flame" id="flame" style="left:962px;top:405px"></div><div class="label" style="left:780px;top:418px;width:90px">回转窑 1201</div>
        <div class="tag hot" id="tempTag" style="left:690px;top:318px">温度 --</div><div class="tag pred softGauge" id="predTag" style="left:840px;top:318px">预测 --</div><div class="tag shell" id="shellStatsTag" style="left:850px;top:474px;min-width:126px">壳温 --</div><div class="tag" id="driveTag" style="left:738px;top:474px">窑驱动 --</div><div class="motor run" id="kilnMotor" style="left:704px;top:476px">M</div><div class="tag" id="feedTotalTag" style="left:626px;top:474px">累计 --</div>
        <div class="tag mini shell" id="shellCh1Tag" style="left:670px;top:366px">CH1 --</div><div class="tag mini shell" id="shellCh2Tag" style="left:742px;top:358px">CH2 --</div><div class="tag mini shell" id="shellCh3Tag" style="left:814px;top:352px">CH3 --</div><div class="tag mini shell" id="shellCh4Tag" style="left:886px;top:358px">CH4 --</div><div class="tag mini shell" id="shellCh5Tag" style="left:958px;top:366px">CH5 --</div>
        <div class="pipe gas" style="left:980px;top:424px;width:92px;height:4px"></div><div class="flow gas" id="gasFlow" style="left:980px;top:424px;width:92px"></div><div class="equipment" style="left:1032px;top:397px;width:152px;height:48px;border-radius:6px"></div><div class="label" style="left:1060px;top:414px;width:96px">燃烧器 1203</div><div class="tag hot" id="fuelTag" style="left:1016px;top:320px">燃气 --</div>
        <div class="fan" style="left:1160px;top:348px"></div><div class="tag" id="airTag" style="left:1195px;top:348px">一次风 --</div><div class="motor run" style="left:1140px;top:458px">M</div><div class="tag" id="coolerTag" style="left:1058px;top:452px">篦冷机 --</div><div class="equipment" style="left:1078px;top:492px;width:220px;height:40px;border-radius:4px"></div><div class="label" style="left:1142px;top:504px;width:80px">篦冷机 1204</div>
        <div class="equipment bin" style="left:1216px;top:150px;width:76px;height:118px"></div><div class="label" style="left:1240px;top:198px;width:45px">1208</div><div class="motor run" style="left:1192px;top:108px">M</div><div class="tag ref" id="m1215Tag" style="left:1160px;top:76px">1215 --</div><div class="motor run" style="left:1266px;top:108px">M</div><div class="tag ref" id="m1216Tag" style="left:1248px;top:76px">1216 --</div><div class="motor run" style="left:1200px;top:284px">M</div><div class="tag" id="m1206Tag" style="left:1178px;top:316px">1206风 --</div><div class="motor run" style="left:1064px;top:520px">M</div><div class="tag" id="m1207Tag" style="left:1036px;top:520px">1207 --</div>
        <div class="pipe mat" style="left:1240px;top:314px;width:9px;height:155px"></div><div class="pipe mat" style="left:1244px;top:466px;width:125px;height:4px;transform:rotate(-42deg);transform-origin:left center"></div>
        <div class="equipment bin" style="left:1340px;top:220px;width:86px;height:145px"></div><div class="label" style="left:1364px;top:277px;width:45px">1301</div><div class="motor run" style="left:1328px;top:366px">M</div><div class="tag ref" id="m1305Tag" style="left:1296px;top:402px">1305参考 --</div><div class="tag ref" id="m1306Tag" style="left:1376px;top:402px">1306 --</div><div class="tag" id="pressureTag" style="left:1236px;top:320px">压力 --</div>
      </div></div>
      <div class="fuxaStage" id="fuxaStage"><iframe id="fuxaFrame" title="FUXA process screen"></iframe><div class="fuxaEmpty" id="fuxaEmpty">未配置 FUXA 画面地址。部署后可用 URL 参数 fuxaUrl 指向 FUXA 画面。</div></div>
    </div>
    <div class="controls"><button id="playBtn">播放</button><button id="stepBtn">步进</button><input id="slider" type="range" value="0" min="0" max="0"><div class="timeRead" id="timeRead">--</div></div>
    <section class="panel">
      <div class="trendHead"><strong>关键趋势与软测量</strong><div class="legend"><span><i style="background:#d94b35"></i>温度代理</span><span><i style="background:#2e67c8"></i>预测物料温度</span><span><i style="background:#7b4aa8"></i>CH极差/残差</span><span><i style="background:#c47a00"></i>燃气</span><span><i style="background:#25a45b"></i>1103给料</span></div></div>
      <div class="effectNote" id="modeNote"></div>
      <div class="dataRibbon" id="tempRibbon"></div>
      <div class="chartShell"><canvas id="trend"></canvas><div class="chartTooltip" id="chartTip"></div></div>
      <div class="impact" id="impact"></div>
    </section>
    <section class="cards">
      <div class="card"><h3>6.1 物料质量衡算</h3><div class="formula">F = 1103流量反馈 · feedScale；1305/1105 不计入进料<br>m_feed=1000F; m_H2O=m_feed M_H2O; m_dry=m_feed(1-M_H2O); m_spd=m_dry clamp(G_Li2O/0.0803)</div><div class="result" id="res61"></div></div>
      <div class="card"><h3>6.2 停留时间/RTD</h3><div class="formula">n = UX-1201_FA 优先，缺失时用备用 n<br>τ_mean=M_bed/m_dry; τ_Saeman=kτ·L/(D_i n)·tanφ/tanβ·f_hold; θ_dead=τ+θ_transport+θ_measure</div><div class="result" id="res62"></div></div>
      <div class="card"><h3>6.3 动态热平衡</h3><div class="formula">按 C1/C2/C3 识别预热级数，修正 T_feed,eff 与 ηH<br>Twall=robust_avg(TT-CH1..TT-CH5); Q_shell=avg(qrad+qconv per CH)<br>CH_spread=max(CH)-min(CH); T_soft=T_dyn+Kobs(T_meas-T_dyn)</div><div class="result" id="res63"></div></div>
      <div class="card"><h3>6.4 α→β 动力学</h3><div class="formula">T_rxn=max(T_soft,T_meas,T_proxy)·gain+bias；k_arr=k0·kScale·α_mineral·f_size·exp[-Ea/R(1/TrxnK-1/TrefK)]<br>k_eff=k_arr·g_T·g_feed·g_O2；X(k+1)=X(k)+dt·k_eff(1-X)^ν·f_τ</div><div class="result" id="res64"></div></div>
      <div class="card"><h3>6.5 观测器代理</h3><div class="formula">完整 EKF 需要 Q/R/F/H；当前用动态热平衡预测 + 温度代理校正。</div><div class="result" id="res65"></div></div>
      <div class="card"><h3>6.6 灰箱软测量</h3><div class="formula">Xhat=clamp(Xphys+sat(ΔXML),0,1); confidence=Cdata Cmodel Cdomain Cshell</div><div class="result" id="res66"></div></div>
      <div class="card"><h3>公式诊断</h3><div class="formula">先判定数据闭环是否可辨识，再看参数是否需要标定。</div><div class="result" id="formulaDiag"></div></div>
      <div class="card"><h3>训练标定方案</h3><div class="formula">标定标签 + 工况切片 + 参数版本 + 调参影响记录。</div><div class="result" id="trainPlan"></div></div>
    </section>
  </section>
</main>
<script>
const DATASETS = __DATASETS__;
const PARAM_GROUPS = __PARAM_GROUPS__;
const TAG_REGISTRY = __TAG_REGISTRY__;
window.TAG_REGISTRY = TAG_REGISTRY;
const URL_PARAMS = new URLSearchParams(location.search);
let datasetId = Object.keys(DATASETS)[0], rangeIndex = 0, idx = 0, timer = null, effectMode = 'flow';
let viewMode = URL_PARAMS.get('mode') === 'fuxa' ? 'fuxa' : 'algorithm';
let fuxaUrl = URL_PARAMS.get('fuxaUrl') || localStorage.getItem('lishishu.fuxaUrl') || '';
let nodeRedUrl = URL_PARAMS.get('nodeRedUrl') || localStorage.getItem('lishishu.nodeRedUrl') || (location.protocol.startsWith('http') ? location.origin : '');
let syncMode = (URL_PARAMS.get('sync') || URL_PARAMS.get('syncMode') || (location.protocol.startsWith('http') ? 'nodeRed' : '')).toLowerCase();
let nodeRedSyncTimer = null, nodeRedSyncBusy = false;
let softParamSyncBusy = false;
let trendCache = null;
let tuneRecords = [];
const defaults = {}; PARAM_GROUPS.forEach(g => g.params.forEach(p => defaults[p.key] = p.value));
const $ = id => document.getElementById(id);
function n(v,d=1){return typeof v==='number'&&Number.isFinite(v)?v.toFixed(d):'--'}
function clamp(v,a,b){return Math.max(a,Math.min(b,v))}
function finite(...vals){for(const v of vals) if(typeof v==='number'&&Number.isFinite(v)) return v; return null}
function meanFinite(vals){const xs=vals.filter(v=>typeof v==='number'&&Number.isFinite(v)); return xs.length?xs.reduce((a,b)=>a+b,0)/xs.length:null}
function li2oToSpodumene(gLi2o, purity=1){return clamp((gLi2o/0.0803)*purity,0,1)}
function tagValue(value, unit='', quality='good'){return {value, unit, quality, ts:new Date().toISOString()}}
function registryText(item){return [item.tag,item.name,item.comment,item.service,item.loop_no,item.instrument_type,item.unit,item.role,item.source_col,(item.aliases||[]).join(' ')].filter(Boolean).join(' ').toLowerCase()}
function normalizeFuxaUrl(url){
  const raw=(url||'').trim();
  if(!raw) return '';
  if(/^(https?:|about:|file:)/i.test(raw)) return raw;
  return 'http://'+raw;
}
function normalizeBaseHttpUrl(url){
  const raw=(url||'').trim().replace(/\/+$/,'');
  if(!raw) return '';
  if(/^https?:/i.test(raw)) return raw;
  return 'http://'+raw;
}
function shellHeatFlux(temps,p,sigma){
  const vals=temps.filter(v=>typeof v==='number'&&Number.isFinite(v));
  if(!vals.length) return null;
  const TambK=p.Tamb+273.15;
  return vals.reduce((acc,Twall)=>{
    const TwallK=Twall+273.15;
    const qRad=Math.max(p.epsShell*sigma*(Math.pow(TwallK,4)-Math.pow(TambK,4)),0);
    const qConv=Math.max(p.hcShell*(Twall-p.Tamb),0);
    return acc+qRad+qConv;
  },0)/vals.length;
}
function sk(s){return s&&s.includes('S0')?'S0':s&&s.includes('S1')?'S1':s&&s.includes('S2')?'S2':s&&s.includes('S3')?'S3':'S4'}
function params(fromDefaults=false){const o={}; PARAM_GROUPS.forEach(g=>g.params.forEach(p=>{o[p.key]=fromDefaults?p.value:Number(document.querySelector('[data-param="'+p.key+'"]').value)})); return o}
function hydrateParamsFromStorage(){
  try{
    const saved=JSON.parse(localStorage.getItem('lishishu.softParams')||'null');
    if(saved&&typeof saved==='object'){
      PARAM_GROUPS.forEach(g=>g.params.forEach(p=>{if(Number.isFinite(Number(saved[p.key]))) p.value=Number(saved[p.key]);}));
    }
  }catch(e){}
}
function normalizeSoftParamsForNodeRed(src){
  const out=Object.assign({}, src || {});
  if(Object.prototype.hasOwnProperty.call(out,'TrxnGain')) out.trxnGain = out.TrxnGain;
  if(Object.prototype.hasOwnProperty.call(out,'TrxnBias')) out.trxnBias = out.TrxnBias;
  if(Object.prototype.hasOwnProperty.call(out,'QairPreheat')) out.qAirPreheat = out.QairPreheat;
  return out;
}
function syncSoftParamsToNodeRed(force=false){
  if(!nodeRedUrl || softParamSyncBusy) return;
  const payload = { params: normalizeSoftParamsForNodeRed(params(false)), source: 'soft_measurement_html' };
  softParamSyncBusy = true;
  fetch(`${nodeRedUrl}/api/soft-params`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(payload),
  }).catch(()=>{}).finally(()=>{softParamSyncBusy=false});
  localStorage.setItem('lishishu.softParams', JSON.stringify(payload.params));
}
function tagPoint(value, unit=''){
  const ok=(typeof value==='number'&&Number.isFinite(value)) || (typeof value==='string'&&value!=='');
  return tagValue(ok?value:null, unit, ok?'good':'bad');
}
function tagDisplay(point){
  if(!point || point.value===null || typeof point.value==='undefined') return '--';
  const v=typeof point.value==='number'?n(point.value, Number.isInteger(point.value)?0:2):point.value;
  return `${v}${point.unit?` ${point.unit}`:''}`;
}
function currentTagSnapshot(pack){
  const r=pack.r, c=pack.c, ds=DATASETS[datasetId], range=activeRange();
  return {
    "__meta": {datasetId, dataset: ds.label, range: range.label, index: idx, time: r.t, source: "history_soft_measurement_replay"},
    "PV.Stage.Code": tagPoint(sk(r.stage), ""),
    "PV.Preheat.Level": tagPoint(r.preheatLevel, "level"),
    "PV.1103.FeedFlow": tagPoint(r.feed1103, "raw"),
    "PV.1103.FeedTotal": tagPoint(r.feed1103Total, "raw"),
    "PV.1305.FeedFlow.Ref": tagPoint(r.feed1305, "raw"),
    "PV.1201.KilnSpeed": tagPoint(c.nRpm, "r/min"),
    "PV.1201.VSD": tagPoint(r.kilnVsd, "Hz"),
    "PV.1203.FuelFlow": tagPoint(r.fuel, "Nm3/h"),
    "PV.1203.FuelPressure": tagPoint(r.fuelPressure, "raw"),
    "PV.1203.AirFlow": tagPoint(r.air, "raw"),
    "PV.1203.AirPressure": tagPoint(r.airPressure, "raw"),
    "PV.1203.AirFreq": tagPoint(r.airFreq, "Hz"),
    "PV.Gas.O2": tagPoint(r.o2, "%"),
    "PV.Gas.CO": tagPoint(r.co, "ppm"),
    "PV.Gas.NO": tagPoint(r.no, "ppm"),
    "PV.Gas.SO2": tagPoint(r.so2, "ppm"),
    "PV.Pressure.Head": tagPoint(r.headPressure, "Pa"),
    "PV.Pressure.Tail": tagPoint(r.tailPressure, "Pa"),
    "PV.Temp.CoreProxy": tagPoint(r.tempCore, "C"),
    "PV.Temp.KilnHead": tagPoint(r.tempKilnHead, "C"),
    "PV.Temp.Shell.Robust": tagPoint(r.tempShellRobust, "C"),
    "PV.Temp.Shell.Avg": tagPoint(r.tempShellAvg, "C"),
    "PV.Temp.Shell.Spread": tagPoint(r.tempShellSpread, "C"),
    "PV.Temp.Shell.Count": tagPoint(r.tempShellCount, "count"),
    "PV.Temp.Shell.CH1": tagPoint(r.tempShellCh1, "C"),
    "PV.Temp.Shell.CH2": tagPoint(r.tempShellCh2, "C"),
    "PV.Temp.Shell.CH3": tagPoint(r.tempShellCh3, "C"),
    "PV.Temp.Shell.CH4": tagPoint(r.tempShellCh4, "C"),
    "PV.Temp.Shell.CH5": tagPoint(r.tempShellCh5, "C"),
    "PV.Temp.BagIn": tagPoint(r.tempBagIn, "C"),
    "PV.Temp.BagOut": tagPoint(r.tempBagOut, "C"),
    "PV.Temp.CoolerAirOut": tagPoint(r.tempCoolerAirOut, "C"),
    "PV.Temp.CoolerDischarge": tagPoint(r.tempCoolerDischarge, "C"),
    "SM.TSoft": tagPoint(c.tSoft, "C"),
    "SM.TRxn": tagPoint(c.Trxn, "C"),
    "SM.XPhys": tagPoint(c.xPhys, "fraction"),
    "SM.XHat": tagPoint(c.xhat, "fraction"),
    "SM.Confidence": tagPoint(c.conf, "fraction"),
    "SM.Keff": tagPoint(c.kEff, "1/min"),
    "SM.Residual.Temp": tagPoint(c.Tmeas-c.tSoft, "C"),
    "SM.Tau": tagPoint(c.tau, "min"),
    "SM.ThetaDead": tagPoint(c.thetaDead, "min"),
    "SM.ShellPenalty": tagPoint(c.shellPenalty, "fraction"),
  };
}
function updateTagSnapshot(pack){
  const snapshot=currentTagSnapshot(pack);
  window.CURRENT_TAG_SNAPSHOT=snapshot;
  const frame=$('fuxaFrame');
  if(frame && frame.contentWindow && fuxaUrl){
    try{frame.contentWindow.postMessage({type:'lishishu.tagSnapshot', payload:snapshot}, '*')}catch(e){}
  }
}
function renderTagPanel(){
  const summary=$('tagSummary'), list=$('tagList'), search=$('tagSearch');
  if(!summary||!list) return;
  const q=(search?.value||'').trim().toLowerCase();
  const snap=window.CURRENT_TAG_SNAPSHOT||{};
  const matches=(TAG_REGISTRY||[]).filter(item=>!q||registryText(item).includes(q)).slice(0,30);
  summary.textContent=`${TAG_REGISTRY.length} 个注册 tag；PV.* 是归一化现场点，SM.* 是软测量输出。`;
  if(!matches.length){list.innerHTML='<div class="hint" style="padding:8px">没有匹配项。</div>';return}
  list.innerHTML=matches.map(item=>{
    const p=snap[item.tag], meta=[item.role,item.unit].filter(Boolean).join(' · ');
    const value=p?tagDisplay(p):meta;
    return `<div class="tagRow"><b>${item.tag}</b><span>${item.comment||item.service||item.name||''}<br><span class="pill">${value}</span></span></div>`;
  }).join('');
}
function applyFuxaUrl(url, persist=true){
  fuxaUrl=normalizeFuxaUrl(url);
  const input=$('fuxaUrlInput'), frame=$('fuxaFrame'), empty=$('fuxaEmpty');
  if(input) input.value=fuxaUrl;
  if(persist) localStorage.setItem('lishishu.fuxaUrl', fuxaUrl);
  if(!frame||!empty) return;
  if(fuxaUrl){frame.src=fuxaUrl; frame.style.display='block'; empty.style.display='none'}
  else{frame.removeAttribute('src'); frame.style.display='none'; empty.style.display='grid'}
}
function configureNodeRedSync(){
  nodeRedUrl=normalizeBaseHttpUrl(nodeRedUrl);
  if(nodeRedUrl) localStorage.setItem('lishishu.nodeRedUrl', nodeRedUrl);
  if(syncMode==='nodered' || syncMode==='node-red' || syncMode==='1' || syncMode==='true'){
    syncMode='nodered';
    pollNodeRedCurrent();
    nodeRedSyncTimer=setInterval(pollNodeRedCurrent,1000);
  }
}
function findTimestampInDatasets(ts){
  if(!ts) return null;
  for(const [did,ds] of Object.entries(DATASETS)){
    const i=ds.rows.findIndex(r=>r.t===ts);
    if(i>=0) return {datasetId:did,index:i};
  }
  return null;
}
function applyNodeRedCurrent(cur){
  if(!cur||!cur.ts) return;
  const hit=findTimestampInDatasets(cur.ts);
  if(!hit) return;
  if(timer) play();
  const changedDataset=datasetId!==hit.datasetId;
  datasetId=hit.datasetId;
  rangeIndex=0;
  idx=hit.index;
  if(changedDataset) renderSelectors(); else renderRangeSelect();
  const rows=activeRows();
  $('slider').max=Math.max(rows.length-1,0);
  $('slider').value=idx;
  drawTrend();
  updateCurrent();
}
async function pollNodeRedCurrent(){
  if(nodeRedSyncBusy||syncMode!=='nodered'||!nodeRedUrl) return;
  nodeRedSyncBusy=true;
  try{
    const res=await fetch(`${nodeRedUrl}/api/current`,{cache:'no-store'});
    if(res.ok) applyNodeRedCurrent(await res.json());
  }catch(e){}
  finally{nodeRedSyncBusy=false}
}
function setViewMode(mode){
  viewMode=mode==='fuxa'?'fuxa':'algorithm';
  $('model')?.classList.toggle('fuxaMode', viewMode==='fuxa');
  $('algView')?.classList.toggle('active', viewMode!=='fuxa');
  $('fuxaView')?.classList.toggle('active', viewMode==='fuxa');
  if(viewMode==='fuxa'){const model=$('model'); if(model) model.style.height='620px';}
  else fitDiagram();
}
function renderSelectors(){
  $('datasetSelect').innerHTML = Object.values(DATASETS).map(d=>`<option value="${d.id}">${d.label}</option>`).join('');
  $('datasetSelect').value = datasetId;
  renderRangeSelect();
}
function rangeOptions(ds){
  const opts = [{label:'全量历史数据',start:0,end:ds.rows.length-1,type:'full'}];
  (ds.campaigns||[]).forEach((c,i)=>{
    opts.push({label:`${c.name}：${c.start} 至 ${c.end}`,start:c.start_index,end:c.end_index,type:'campaign',campaign:i});
    opts.push({label:`主要高温生产段 ${i+1}：${c.production_start} 至 ${c.production_end}`,start:c.production_start_index,end:c.production_end_index,type:'production',campaign:i});
  });
  return opts;
}
function renderRangeSelect(){
  const ds = DATASETS[datasetId], opts = rangeOptions(ds);
  $('rangeSelect').innerHTML = opts.map((r,i)=>`<option value="${i}">${r.label}</option>`).join('');
  rangeIndex = Math.min(rangeIndex, opts.length-1); $('rangeSelect').value = rangeIndex;
}
function activeRange(){return rangeOptions(DATASETS[datasetId])[rangeIndex]}
function activeRows(){const ds=DATASETS[datasetId], r=activeRange(); return ds.rows.slice(r.start,r.end+1)}
function positiveDelta(vals){let total=0, has=false, prev=null; vals.forEach(v=>{if(typeof v!=='number'||!Number.isFinite(v))return; if(prev!==null){const d=v-prev; if(d>=0){total+=d;if(d>0)has=true}} prev=v}); return has?total:null}
function rangeFeedStats(rows){
  const d1103=positiveDelta(rows.map(r=>r.feed1103Total)), d1305=positiveDelta(rows.map(r=>r.feed1305Total));
  if(d1103!==null){return {total:d1103||0, total1103:d1103||0, total1305:d1305||0, method:'1103累计流量正向差'};}
  return {total:rows.reduce((a,r)=>a+Math.max(r.feed1103||0,0),0)*5/60, total1103:null, total1305:d1305, method:'1103瞬时流量积分'};
}
function preheatInfo(rows){
  const levels=rows.map(r=>Number.isFinite(r.preheatLevel)?r.preheatLevel:0), max=Math.max(...levels,0), avg=levels.reduce((a,b)=>a+b,0)/Math.max(levels.length,1);
  const level=max>=3&&avg>=1.5?3:max>=2&&avg>=1?2:max>=1?1:0;
  return {level, label:level?`${level}级预热`:'无有效预热级'};
}
function renderParams(){
  $('paramGroups').innerHTML = PARAM_GROUPS.map((g,gi)=>`<details ${gi<3?'open':''}><summary>${g.group}</summary><div class="paramGrid">${g.params.map(p=>`<div class="paramText"><label for="p_${p.key}">${p.label}</label><small>${p.desc}</small></div><input id="p_${p.key}" data-param="${p.key}" type="number" step="any" value="${p.value}">`).join('')}</div></details>`).join('');
  document.querySelectorAll('[data-param]').forEach(el=>el.addEventListener('input',()=>{updateAll(false); syncSoftParamsToNodeRed();}));
}
function calcSeries(rows, p){
  const out=[]; let T=finite(rows[0]?.tempCore,p.T_feed); let Xstate=clamp(p.X0,0,1); const sigma=5.670374419e-8;
  for(const r of rows){
    const level=Number.isFinite(r.preheatLevel)?r.preheatLevel:0, preheatFactor=1+level*p.preheatGain, feedTempEff=finite(r.tempC3,r.tempPre,p.T_feed), Tfeed=clamp(p.T_feed+(feedTempEff-p.T_feed)*clamp(level/3,0,1)*p.preheatTempBlend,p.T_feed,p.Tmax);
    const F=Math.max((r.feed1103||0)*p.feedScale,0), active=F>=p.minFeedTph, mFeed=1000*F, mH2O=mFeed*p.M_H2O, mDry=mFeed*(1-p.M_H2O), wSpd=li2oToSpodumene(p.G_Li2O,p.alphaMineral), mSpd=mDry*wSpd;
    const nRpm=Math.max(finite(r.kilnSpeed, p.n_rpm) || p.n_rpm, 1e-6);
    const fHold=1+p.aFill*p.Hbed+p.aDam*p.Ndam+p.aRing*p.Iring, tauSaeman=p.kTau*(16/(1.2*nRpm))*(Math.tan(p.phiDyn*Math.PI/180)/0.035)*fHold;
    const tauBed=mDry>1e-6?p.Mbed/mDry*60:null, tau=Number.isFinite(tauBed)?tauBed:tauSaeman, thetaDead=tau+p.thetaTransport+p.thetaMeasure;
    const qFuelMj=(r.fuel||0)*p.LHV*p.etaComb, qFuelKj=qFuelMj*1000;
    const qEvap=mH2O*(p.cpw*Math.max(100-Tfeed,0)+p.hfg+p.cpv*Math.max(p.T_evap_out-100,0));
    const qRxn=mSpd*p.dHab*Math.max(p.X_out_target-p.X_in,0);
    const shellTemps=[r.tempShellCh1,r.tempShellCh2,r.tempShellCh3,r.tempShellCh4,r.tempShellCh5];
    const Twall=finite(r.tempShellRobust,r.tempShellAvg,r.tempShell,r.tempCore,T)||T, Ttail=finite(r.tempTail,r.tempPre,Twall)||Twall;
    const shellPenalty=r.tempShellSpread&&r.tempShellSpread>80?clamp(1-(r.tempShellSpread-80)/300,.65,1):1;
    const Tmeas=meanFinite([r.tempKilnHead,r.tempCore,r.tempTail,r.tempShellRobust,r.tempBagIn]) ?? finite(r.tempCore,r.tempShellRobust,r.tempShellAvg,r.tempShell,r.tempTail,T) ?? T;
    const qShellFlux=shellHeatFlux(shellTemps,p,sigma) ?? shellHeatFlux([Twall],p,sigma);
    const qShell=clamp(p.chiLoss,0,1)*3.6*p.Ashell*qShellFlux, qGas=Math.max(p.mGasCp*(Ttail-p.TrefGas),0), qFeed=mDry*p.Cmix*Math.max(T-Tfeed,0);
    const heat=p.etaH*preheatFactor*qFuelKj+p.QairPreheat-qEvap-qRxn-qGas-qShell-qFeed, dT=(p.dtMin/60)*heat/Math.max(p.Mbed*p.Cmix,1e-6);
    const tDyn=clamp(T+dT,p.Tmin,p.Tmax), tSoft=clamp(tDyn+clamp(p.Kobs,0,1)*(Tmeas-tDyn),p.Tmin,p.Tmax); T=tSoft;
    const TrxnBase=Math.max(tSoft,Tmeas,finite(r.tempCore,r.tempKilnHead,r.tempTail,T)||tSoft);
    const Trxn=clamp(TrxnBase*(p.TrxnGain||p.trxnGain||1.18)+(p.TrxnBias||p.trxnBias||110),p.Tmin,p.Tmax);
    const tempGate=clamp((Trxn-p.TreactStart)/Math.max(p.TreactFull-p.TreactStart,1),0,1);
    const feedGate=active?1:0, oxygenGate=r.o2<1?0.8:1, residenceFactor=clamp(tau/Math.max(p.tauRef,1e-6),0.15,3);
    const Tmk=Trxn+273.15, sizeFactor=Math.pow(p.rRef/Math.max(p.rp,1e-9),p.mExp)*p.finesFraction+p.coarsePenalty*(1-p.finesFraction);
    const kArr=p.k0*p.kScale*Math.max(p.alphaMineral,0)*Math.max(sizeFactor,0)*Math.exp((-p.Ea/p.Rgas)*(1/Math.max(Tmk,1)-1/p.TrefK));
    const kEff=kArr*tempGate*feedGate*oxygenGate;
    const nu=p.nu, dt=Math.max(p.dtMin,0), dXdt=kEff*Math.pow(Math.max(1-Xstate,0),nu)*residenceFactor;
    Xstate=clamp(Xstate+dXdt*dt,0,Math.max(p.Xmax,0));
    const xPhys=clamp(Xstate,0,1), dxml=clamp(p.deltaXml,-p.deltaXmax,p.deltaXmax), conf=clamp((r.dataConfidence||1)*shellPenalty*p.Cmodel*p.Cdomain*(feedGate?1:0.75),0,1), xhat=clamp(xPhys+dxml,0,1);
    out.push({F,active,mFeed,mH2O,mDry,wSpd,mSpd,level,preheatFactor,Tfeed,nRpm,fHold,tauBed,tauSaeman,tau,thetaDead,qFuelMj,qFuelKj,qEvap,qRxn,qShell,qGas,qFeed,heat,dT,tDyn,tSoft,TrxnBase,Trxn,Twall,Tmeas,shellPenalty,tempGate,feedGate,oxygenGate,residenceFactor,kArr,kEff,dXdt,xPhys,xhat,conf,dxml});
  }
  return out;
}
function currentPack(){
  const rows=activeRows(), p=params(false), base=params(true), series=calcSeries(rows,p), baseline=calcSeries(rows,base);
  idx=clamp(idx,0,rows.length-1); return {rows,p,base,series,baseline,r:rows[idx],c:series[idx],b:baseline[idx]};
}
function metrics(rows, series){
  const feedStats=rangeFeedStats(rows);
  const residuals=series.map((x,i)=>Math.abs((x.Tmeas||0)-x.tSoft)).filter(Number.isFinite);
  const avgResidual=residuals.reduce((a,b)=>a+b,0)/Math.max(residuals.length,1);
  const avgConf=series.reduce((a,x)=>a+(x.conf||0),0)/Math.max(series.length,1);
  const maxSoft=Math.max(...series.map(x=>Number.isFinite(x.tSoft)?x.tSoft:-Infinity));
  const maxRxn=Math.max(...series.map(x=>Number.isFinite(x.Trxn)?x.Trxn:-Infinity));
  const finalX=series.length?series[series.length-1].xhat:null;
  const finalPhys=series.length?series[series.length-1].xPhys:null;
  const reactiveMinutes=series.filter(x=>x.tempGate>0 && x.feedGate>0).length*(series[0]?.dtMin||params(false).dtMin||5);
  return {feedTotal:feedStats.total, feedMethod:feedStats.method, avgResidual, avgConf, maxSoft, maxRxn, finalX, finalPhys, reactiveMinutes};
}
function diffMetrics(m,b){
  return {
    dFinalX:(m.finalX??0)-(b.finalX??0),
    dMaxSoft:(m.maxSoft??0)-(b.maxSoft??0),
    dAvgResidual:(m.avgResidual??0)-(b.avgResidual??0),
    dAvgConf:(m.avgConf??0)-(b.avgConf??0),
  };
}
function renderCalibrationStatus(pack){
  const m=metrics(pack.rows,pack.series), b=metrics(pack.rows,pack.baseline), d=diffMetrics(m,b);
  const hasLabels=false;
  $('calibStatus').innerHTML=[
    ['当前目标',`Xhat末端 ${n(m.finalX*100,2)}%，Xphys ${n(m.finalPhys*100,2)}%，最高T_rxn ${n(m.maxRxn,1)}℃`],
    ['相对默认',`ΔXhat ${n(d.dFinalX*100,2)} pct，ΔTsoft ${n(d.dMaxSoft,1)}℃，Δ残差 ${n(d.dAvgResidual,1)}℃`],
    ['标定状态',hasLabels?'已有化验标签可做监督标定':'缺化验转化率/品位/粒度标签，目前只能做机理参数情景分析'],
  ].map(r=>`<div class="miniRow"><b>${r[0]}</b><span>${r[1]}</span></div>`).join('');
}
function renderTuneLog(){
  if(!tuneRecords.length){$('tuneLog').innerHTML='<div class="hint">暂无记录。调参后点“记录当前”，这里会保留参数版本和目标变化。</div>';return}
  $('tuneLog').innerHTML='<div class="miniTable">'+tuneRecords.slice().reverse().map(rec=>`<div class="miniRow"><b>${rec.timeLabel}</b><span>${rec.dataset}<br>${rec.range}<br><span class="pill">Xhat ${n(rec.metrics.finalX*100,2)}%</span><span class="pill">ΔX ${n(rec.diff.dFinalX*100,2)} pct</span><span class="pill">Δ残差 ${n(rec.diff.dAvgResidual,1)}℃</span><span class="pill">Δ置信 ${n(rec.diff.dAvgConf*100,0)}%</span></span></div>`).join('')+'</div>';
}
function recordTune(){
  const pack=currentPack(), ds=DATASETS[datasetId], range=activeRange(), m=metrics(pack.rows,pack.series), b=metrics(pack.rows,pack.baseline);
  const record={createdAt:new Date().toISOString(), timeLabel:new Date().toLocaleTimeString(), dataset:ds.label, range:range.label, params:pack.p, metrics:m, baseline:b, diff:diffMetrics(m,b), target:'Xhat/Residual/Confidence'};
  tuneRecords.push(record);
  syncSoftParamsToNodeRed(true);
  renderTuneLog();
}
function exportTune(){
  const blob=new Blob([JSON.stringify({version:1, exportedAt:new Date().toISOString(), records:tuneRecords},null,2)],{type:'application/json'});
  const url=URL.createObjectURL(blob), a=document.createElement('a'); a.href=url; a.download='soft_measurement_tuning_records.json'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function formulaDiagnostics(pack){
  const m=metrics(pack.rows,pack.series);
  const highRows=pack.series.filter(x=>x.Trxn>=pack.p.TreactStart).length, feedRows=pack.series.filter(x=>x.feedGate>0).length;
  const needs=[];
  if(!highRows) needs.push('当前选区没有达到反应起始温度，动力学为 0 属正常结果。');
  if(!feedRows) needs.push('当前选区缺少有效 1103 给料，不能解释为物料实际转化。');
  if(m.avgResidual>80) needs.push('温度观测残差偏大，需标定 T_rxn 映射、Kobs 或散热参数。');
  if(pack.p.alphaMineral===defaults.alphaMineral) needs.push('原料矿相活性仍为默认值，需要由 XRD/化验或批次标定确定。');
  return needs.length?needs:['当前公式链路可运行，但动力学仍需要化验转化率标签做监督标定。'];
}
function trainingPlanText(){
  return [
    '1. 批次标签：每个完整过程至少记录入料 Li2O/水分/粒度 P80、出料 α→β 转化率、残锂/烧失、取样时间。',
    '2. 时间对齐：用 θ_dead 把化验结果回推到对应热历程窗口，形成“窗口特征 -> 标签”的样本。',
    '3. 参数标定：先拟合 feedScale、T_rxn gain/bias、kScale、Ea/k0、tauRef，再训练残差模型 ΔXML。',
    '4. 调参审计：每次参数变化保存指标差异，筛选能降低残差且不破坏物理约束的参数集。',
  ].join('<br>');
}
function updateAll(resetIdx=true){
  const rows=activeRows(); if(resetIdx) idx=0; $('slider').max=Math.max(rows.length-1,0); $('slider').value=idx; fitDiagram(); drawTrend(); updateCurrent();
}
function fitDiagram(){
  if(viewMode==='fuxa'){const model=$('model'); if(model) model.style.height='620px'; return;}
  const model=$('model'), stage=document.querySelector('.diagramStage'), diagram=document.querySelector('.diagram');
  if(!model||!stage||!diagram) return;
  const baseW=1460, baseH=560, w=model.clientWidth;
  const scale=clamp(w/baseW,0.45,1.25);
  stage.style.width=Math.min(w,Math.floor(baseW*scale))+'px';
  stage.style.height=Math.floor(baseH*scale)+'px';
  diagram.style.transform=`scale(${scale})`;
  model.style.height=(Math.floor(baseH*scale)+2)+'px';
}
function updateCurrent(){
  const pack=currentPack(), r=pack.r, c=pack.c, b=pack.b;
  updateTagSnapshot(pack);
  const feedStats=rangeFeedStats(pack.rows), ph=preheatInfo(pack.rows), curLevel=Number.isFinite(r.preheatLevel)?r.preheatLevel:0;
  $('timeRead').textContent=r.t; $('preheatTag').innerHTML=`预热配置<br>${ph.label}<br>当前 ${curLevel}级`; $('feedTag').innerHTML=`1103进料<br>${n(r.feed1103,1)}<br>累计 ${n(r.feed1103Total,0)}`; $('c1Tag').innerHTML=`C1<br>${n(r.tempC1,1)}℃`; $('c2Tag').innerHTML=`C2<br>${n(r.tempC2,1)}℃`; $('c3Tag').innerHTML=`C3<br>${n(r.tempC3,1)}℃`;
  $('tempTag').innerHTML=`温度代理<br>${n(r.tempCore,1)}℃<br>窑头 ${n(r.tempKilnHead,1)}`; $('predTag').innerHTML=`预测物料温度<br>${n(c.tSoft,1)}℃<br>Xhat ${n(c.xhat*100,1)}%`;
  $('shellStatsTag').innerHTML=`无线测温 CH1-CH5<br>稳健 ${n(r.tempShellRobust,1)}℃ 均 ${n(r.tempShellAvg,1)}℃<br>极差 ${n(r.tempShellSpread,1)} 有效 ${r.tempShellCount||0}点`;
  $('shellCh1Tag').innerHTML=`CH1<br>${n(r.tempShellCh1,1)}`; $('shellCh2Tag').innerHTML=`CH2<br>${n(r.tempShellCh2,1)}`; $('shellCh3Tag').innerHTML=`CH3<br>${n(r.tempShellCh3,1)}`; $('shellCh4Tag').innerHTML=`CH4<br>${n(r.tempShellCh4,1)}`; $('shellCh5Tag').innerHTML=`CH5<br>${n(r.tempShellCh5,1)}`;
  $('driveTag').innerHTML=`窑转速<br>${n(c.nRpm,2)} r/min<br>VSD ${n(r.kilnVsd,1)}`; $('fuelTag').innerHTML=`燃气1203<br>${n(r.fuel,1)}<br>压力 ${n(r.fuelPressure,1)}`; $('airTag').innerHTML=`一次风<br>${n(r.air,1)}<br>频率 ${n(r.airFreq,1)}`;
  $('coolerTag').innerHTML=`1204篦冷机<br>油温 ${n(r.coolerOilTemp,1)}℃<br>频率 ${n(r.coolerFreq,1)}`; $('gasTag').innerHTML=`气体分析<br>O2 ${n(r.o2,1)}% CO ${n(r.co,1)}<br>NO ${n(r.no,1)} SO2 ${n(r.so2,1)}`; $('pressureTag').innerHTML=`压力<br>头 ${n(r.headPressure,1)} 尾 ${n(r.tailPressure,1)}`;
  $('motor1105Tag').innerHTML=`1105参考<br>${n(r.motor1105,1)}`; $('m1104Tag').innerHTML=`1104<br>${n(r.kilnVsd,1)}`; $('m1108Tag').innerHTML=`1108<br>${n(r.airFuel,2)}`; $('m1109Tag').innerHTML=`1109<br>${n(r.airPressure,1)}`; $('m1110Tag').innerHTML=`1110<br>${n(r.tempTail,1)}℃`; $('m1111Tag').innerHTML=`1111<br>${n(r.tailPressure,1)}Pa`; $('m1215Tag').innerHTML=`1215<br>${n(r.headPressure,1)}Pa`; $('m1216Tag').innerHTML=`1216<br>${n(r.tailPressure,1)}Pa`; $('m1206Tag').innerHTML=`1206风<br>${n(r.air,1)}`; $('m1207Tag').innerHTML=`1207<br>${n(r.coolerFreq,1)}Hz`; $('m1305Tag').innerHTML=`1305参考<br>${n(r.feed1305,1)}`; $('m1306Tag').innerHTML=`1306<br>${n(r.feed1305Set,1)}`;
  $('feedTotalTag').innerHTML=`1103累计<br>${n(feedStats.total,1)}`; $('flame').style.opacity=clamp((r.fuel||0)/75,.05,1); $('flame').style.transform=`scale(${0.75+clamp((r.fuel||0)/75,0,1)*.85})`; $('kilnHot').style.opacity=clamp(((r.tempCore||0)-80)/540,.05,1); $('feedFlow').style.opacity=clamp((r.feed1103||0)/500,.05,1); $('gasFlow').style.opacity=clamp((r.fuel||0)/75,.05,1); $('airFlowTop').style.opacity=clamp((r.air||0)/2500,.05,1);
  const rpmDur=clamp(18/Math.max(c.nRpm,0.2),.55,5); $('kilnBody').style.animationDuration=rpmDur+'s'; $('kilnMotor').style.animationDuration=clamp(8/Math.max(c.nRpm,0.2),.45,3)+'s';
  $('res61').innerHTML=`<span class="ok">当前</span> F=${n(c.F,3)} t/h（只取 1103）；m_dry=${n(c.mDry,1)} kg/h；m_H2O=${n(c.mH2O,1)}；m_spd=${n(c.mSpd,1)}。<br><span class="ok">选区累计</span> 1103原料量=${n(feedStats.total,1)}（${feedStats.method}）。1305=${n(feedStats.total1305,1)} 仅作后段/出料侧参考，不参与进料衡算；UX-1105 也不参与给料计算。${c.active?'':'<br><span class="miss">低于最低有效给料，质量流量只作参考。</span>'}`;
  $('res62').innerHTML=`n=${n(c.nRpm,2)} r/min（优先取 UX-1201_FA；缺失时用备用参数）；τ_mean=${n(c.tauBed,1)} min；τ_Saeman=${n(c.tauSaeman,1)} min；θ_dead=${n(c.thetaDead,1)} min。`;
  $('res63').innerHTML=`预热=${c.level}级；T_feed,eff=${n(c.Tfeed,1)}℃；ηH修正=${n(c.preheatFactor,2)}。<br>Twall=CH1-CH5稳健值 ${n(c.Twall,1)}℃；普通均值 ${n(r.tempShellAvg,1)}℃；CH极差=${n(r.tempShellSpread,1)}℃；壳温惩罚=${n(c.shellPenalty,2)}。<br>Q_fuel=${n(c.qFuelMj,1)} MJ/h；Q_evap=${n(c.qEvap,0)}；Q_rxn=${n(c.qRxn,0)}；Q_shell=${n(c.qShell,0)}；Q_gas=${n(c.qGas,0)} kJ/h。<br>T_dyn=${n(c.tDyn,1)}℃；T_soft=${n(c.tSoft,1)}℃；相对默认 ΔT=${n(c.tSoft-b.tSoft,1)}℃。`;
  $('res64').innerHTML=`T_rxn=${n(c.Trxn,1)}℃；k_arr=${n(c.kArr,6)} 1/min；k_eff=${n(c.kEff,6)} 1/min；dX/dt=${n(c.dXdt*100,4)} %/min。<br>门控：温度 ${n(c.tempGate,2)}、给料 ${n(c.feedGate,0)}、O2 ${n(c.oxygenGate,2)}、停留 ${n(c.residenceFactor,2)}；X_phys(热历程积分)=${n(c.xPhys*100,2)}%。<br>${c.tempGate<=0?'<span class="miss">当前低于有效反应起始温度，动力学应为 0 或接近 0。</span>':c.feedGate<=0?'<span class="miss">当前无有效 1103 给料，转化率不继续累积。</span>':'<span class="ok">当前处于可反应热历程段。</span>'}`;
  $('res65').innerHTML=`T_meas=${n(c.Tmeas,1)}℃；融合窑头罩、温度代理、窑尾/预热器和 CH1-CH5 均值。<br>T_soft=${n(c.tSoft,1)}℃；观测残差=${n(c.Tmeas-c.tSoft,1)}℃；CH有效点=${r.tempShellCount||0}。`;
  $('res66').innerHTML=`Xhat=${n(c.xhat*100,2)}%；confidence=${n(c.conf*100,0)}%；ΔXML=${n(c.dxml,3)}；相对默认 ΔXhat=${n((c.xhat-b.xhat)*100,2)} 个百分点。`;
  $('formulaDiag').innerHTML=formulaDiagnostics(pack).map(x=>`<div>${x}</div>`).join('');
  $('trainPlan').innerHTML=trainingPlanText();
  renderCalibrationStatus(pack);
  renderTuneLog();
  updateTempRibbon(r);
  updateModeNote(pack);
  updateImpact(pack);
  renderTagPanel();
}
function updateTempRibbon(r){
  const chips=[
    ['袋收尘',`进口 ${n(r.tempBagIn,1)}℃`, `出口 ${n(r.tempBagOut,1)}℃`],
    ['窑头/壳温',`窑头 ${n(r.tempKilnHead,1)}℃`, `CH稳健 ${n(r.tempShellRobust,1)}℃`],
    ['篦冷机温度',`出风 ${n(r.tempCoolerAirOut,1)}℃`, `下料 ${n(r.tempCoolerDischarge,1)}℃`],
    ['收尘器入口',`1211 ${n(r.tempDustIn1211,1)}℃`, `1316 ${n(r.tempDustIn1316,1)}℃`],
    ['循环水',`进 ${n(r.tempCwIn,1)}℃`, `出 ${n(r.tempCwOut,1)}℃`],
  ];
  $('tempRibbon').innerHTML=chips.map(c=>`<div class="dataChip"><b>${c[0]}</b><span>${c[1]}</span><span>${c[2]}</span></div>`).join('');
}
function updateModeNote(pack){
  const title = effectMode === 'soft' ? '软测量推演模式' : '流程回放模式';
  const feedStats=rangeFeedStats(pack.rows), ph=preheatInfo(pack.rows);
  const body = effectMode === 'soft'
    ? `突出 T_soft、观测残差和 Xhat；壳体散热使用 CH1-CH5 分点平均热通量，CH极差会降低观测置信度。`
    : `突出历史流程状态；火焰强度、1103给料流、窑转速、1103累计原料量、CH1-CH5 和新增温度点随时间回放。`;
  const rhs = effectMode === 'soft'
    ? `残差 ${n(pack.c.Tmeas-pack.c.tSoft,1)}℃ / Xhat ${n(pack.c.xhat*100,1)}%`
    : `${sk(pack.r.stage)} / ${ph.label} / 1103累计 ${n(feedStats.total,1)}`;
  $('modeNote').innerHTML=`<span><b>${title}</b>：${body}</span><b>${rhs}</b>`;
}
function updateImpact(pack){
  const maxT=Math.max(...pack.series.map(x=>x.tSoft)), maxTb=Math.max(...pack.baseline.map(x=>x.tSoft));
  const avgX=pack.series.reduce((a,x)=>a+x.xhat,0)/pack.series.length, avgXb=pack.baseline.reduce((a,x)=>a+x.xhat,0)/pack.baseline.length;
  const avgResidual=pack.series.reduce((a,x)=>a+Math.abs((x.Tmeas||0)-x.tSoft),0)/pack.series.length;
  const spreadRows=pack.rows.filter(r=>Number.isFinite(r.tempShellSpread)), avgSpread=spreadRows.reduce((a,r)=>a+r.tempShellSpread,0)/Math.max(spreadRows.length,1);
  const feedStats=rangeFeedStats(pack.rows), ph=preheatInfo(pack.rows);
  $('impact').innerHTML=`<div>1103累计原料量<b>${n(feedStats.total,1)}</b></div><div>预热级数<b>${ph.label}</b></div><div>CH平均极差<b>${n(avgSpread,1)}℃</b></div><div>平均观测残差<b>${n(avgResidual,1)}℃</b></div>`;
  const r=activeRange(), ds=DATASETS[datasetId]; $('rangeInfo').innerHTML=`<b>${ds.label}</b><br>${r.label}<br>点数 ${pack.rows.length}，当前 ${pack.r.t}<br>预热识别：${ph.label}；1103累计原料量 ${n(feedStats.total,1)}（${feedStats.method}）<br>CH1-CH5：稳健 ${n(pack.r.tempShellRobust,1)}℃，均值 ${n(pack.r.tempShellAvg,1)}℃，极差 ${n(pack.r.tempShellSpread,1)}℃，有效 ${pack.r.tempShellCount||0} 点。<br>1305仅作参考：${n(feedStats.total1305,1)}；不参与进料量计算。<br>${ds.analysis}`;
}
function drawTrend(){
  const rows=activeRows(), s=calcSeries(rows,params(false)); const c=$('trend'), ctx=c.getContext('2d'), dpr=window.devicePixelRatio||1; c.width=c.clientWidth*dpr; c.height=c.clientHeight*dpr;
  const W=c.width,H=c.height,pad={l:42*dpr,r:12*dpr,t:10*dpr,b:20*dpr},PW=W-pad.l-pad.r,PH=H-pad.t-pad.b; ctx.clearRect(0,0,W,H); ctx.strokeStyle='#d8e0dc'; ctx.lineWidth=dpr; ctx.beginPath(); for(let i=0;i<=4;i++){const y=pad.t+i/4*PH;ctx.moveTo(pad.l,y);ctx.lineTo(W-pad.r,y)} ctx.stroke();
  const line=(vals,color,max,width=1.8)=>{ctx.strokeStyle=color;ctx.lineWidth=width*dpr;ctx.beginPath();let started=false;vals.forEach((v,i)=>{if(!Number.isFinite(v)){return} const x=pad.l+i/Math.max(vals.length-1,1)*PW,y=pad.t+(1-clamp(v/max,0,1))*PH;if(!started){ctx.moveTo(x,y);started=true}else ctx.lineTo(x,y)});ctx.stroke()};
  if(effectMode==='soft'){
    const residual=s.map(x=>Math.abs((x.Tmeas||0)-x.tSoft));
    line(rows.map(r=>r.tempCore||0),'rgba(217,75,53,.45)',1150,1.2); line(s.map(x=>x.tSoft),'#2e67c8',1150,2.8); line(s.map(x=>x.xhat*100),'#0f7b55',100,2.4); line(residual,'#7b4aa8',260,1.8); line(rows.map(r=>r.tempShellSpread||0),'rgba(123,74,168,.55)',260,1.4); line(rows.map(r=>r.fuel||0),'rgba(196,122,0,.38)',80,1.1);
  }else{
    line(rows.map(r=>r.tempCore||0),'#d94b35',1150,2.4); line(rows.map(r=>r.tempShellAvg||0),'rgba(46,103,200,.45)',1150,1.4); line(s.map(x=>x.tSoft),'rgba(46,103,200,.55)',1150,1.6); line(rows.map(r=>r.fuel||0),'#c47a00',80,2); line(rows.map(r=>r.feed1103||0),'#25a45b',1600,2); line(s.map(x=>x.xhat*100),'rgba(15,123,85,.45)',100,1.1);
  }
  const x=pad.l+idx/Math.max(rows.length-1,1)*PW; ctx.strokeStyle='#17211b'; ctx.beginPath(); ctx.moveTo(x,pad.t); ctx.lineTo(x,pad.t+PH); ctx.stroke();
  trendCache={rows,series:s,pad:{l:pad.l/dpr,r:pad.r/dpr,t:pad.t/dpr,b:pad.b/dpr},width:c.clientWidth,height:c.clientHeight};
}
function showChartTip(ev){
  if(!trendCache) return;
  const c=$('trend'), tip=$('chartTip'), rect=c.getBoundingClientRect(), x=ev.clientX-rect.left;
  const pad=trendCache.pad, plotW=trendCache.width-pad.l-pad.r;
  const i=clamp(Math.round((x-pad.l)/Math.max(plotW,1)*(trendCache.rows.length-1)),0,trendCache.rows.length-1);
  const r=trendCache.rows[i], s=trendCache.series[i], feedStats=rangeFeedStats(trendCache.rows.slice(0,i+1));
  tip.innerHTML=`<b>${r.t}</b>阶段 ${r.stage||'--'} / 预热 ${r.preheatLevel||0}级<br>温度代理 ${n(r.tempCore,1)} ℃ / 预测 ${n(s.tSoft,1)} ℃ / Tmeas ${n(s.Tmeas,1)} ℃<br>CH1-5 ${n(r.tempShellCh1,1)}, ${n(r.tempShellCh2,1)}, ${n(r.tempShellCh3,1)}, ${n(r.tempShellCh4,1)}, ${n(r.tempShellCh5,1)} ℃<br>CH稳健 ${n(r.tempShellRobust,1)} ℃ / 均 ${n(r.tempShellAvg,1)} ℃ / 极差 ${n(r.tempShellSpread,1)} ℃ / 置信 ${n(s.conf*100,0)}%<br>窑头 ${n(r.tempKilnHead,1)} ℃ / 袋收尘 ${n(r.tempBagIn,1)}→${n(r.tempBagOut,1)} ℃ / 篦冷 ${n(r.tempCoolerAirOut,1)}→${n(r.tempCoolerDischarge,1)} ℃<br>Xhat ${n(s.xhat*100,2)}% / 残差 ${n(s.Tmeas-s.tSoft,1)} ℃<br>燃气 ${n(r.fuel,1)} / 1103给料 ${n(r.feed1103,1)} / 1305参考 ${n(r.feed1305,1)}<br>窑速 ${n(s.nRpm,2)} r/min / 1103累计 ${n(feedStats.total,1)}（${feedStats.method}）`;
  const left=clamp(ev.clientX-rect.left+14,8,rect.width-290), top=clamp(ev.clientY-rect.top+14,8,rect.height-120);
  tip.style.left=left+'px'; tip.style.top=top+'px'; tip.style.display='block';
}
function hideChartTip(){const tip=$('chartTip'); if(tip) tip.style.display='none'}
function play(){if(timer){clearInterval(timer);timer=null;$('playBtn').textContent='播放';return}$('playBtn').textContent='暂停';timer=setInterval(()=>{const rows=activeRows(); if(idx>=rows.length-1){play();return} idx++; $('slider').value=idx; drawTrend(); updateCurrent();},80)}
$('datasetSelect').onchange=e=>{datasetId=e.target.value; rangeIndex=0; renderRangeSelect(); updateAll(true)}
$('rangeSelect').onchange=e=>{rangeIndex=Number(e.target.value); updateAll(true)}
$('slider').oninput=e=>{idx=Number(e.target.value); drawTrend(); updateCurrent()}
$('playBtn').onclick=play; $('stepBtn').onclick=()=>{idx=Math.min(idx+1,activeRows().length-1);$('slider').value=idx;drawTrend();updateCurrent()}
$('resetParams').onclick=()=>{document.querySelectorAll('[data-param]').forEach(el=>{el.value=defaults[el.dataset.param]}); updateAll(false)}
$('recordTune').onclick=recordTune; $('exportTune').onclick=exportTune; $('clearTune').onclick=()=>{tuneRecords=[];renderTuneLog()}
$('flowMode').onclick=()=>{effectMode='flow';document.body.classList.remove('softMode');$('flowMode').classList.add('active');$('softMode').classList.remove('active');drawTrend();updateCurrent()}
$('softMode').onclick=()=>{effectMode='soft';document.body.classList.add('softMode');$('softMode').classList.add('active');$('flowMode').classList.remove('active');drawTrend();updateCurrent()}
$('algView').onclick=()=>setViewMode('algorithm'); $('fuxaView').onclick=()=>setViewMode('fuxa');
$('loadFuxa').onclick=()=>{applyFuxaUrl($('fuxaUrlInput').value); setViewMode('fuxa')};
$('fuxaUrlInput').addEventListener('keydown',e=>{if(e.key==='Enter'){$('loadFuxa').click()}});
$('tagSearch').addEventListener('input',renderTagPanel);
$('trend').addEventListener('mousemove',showChartTip); $('trend').addEventListener('mouseleave',hideChartTip);
window.addEventListener('resize',()=>{fitDiagram();drawTrend();updateCurrent()});
hydrateParamsFromStorage();
applyFuxaUrl(fuxaUrl,false); renderSelectors(); renderParams(); updateAll(true); setViewMode(viewMode); configureNodeRedSync();
syncSoftParamsToNodeRed(true);
</script>
</body>
</html>
"""


PARAM_GROUPS = [
    {"group": "6.1 物料质量衡算", "params": [
        {"key": "feedScale", "label": "给料反馈换算系数", "desc": "把报表给料反馈值换算成 t/h。", "value": 0.001},
        {"key": "minFeedTph", "label": "最低有效给料 t/h", "desc": "低于该值时避免用极小 m_dry 放大温度。", "value": 0.05},
        {"key": "M_H2O", "label": "入料含水率", "desc": "湿基质量分数。", "value": 0.08},
        {"key": "G_Li2O", "label": "干基 Li2O 品位", "desc": "用于估算锂辉石质量流量。", "value": 0.055},
        {"key": "alphaMineral", "label": "有效锂辉石活性系数", "desc": "0-1，扣除杂质、晶型、矿相活性差异。", "value": 0.85},
    ]},
    {"group": "6.2 停留时间/RTD", "params": [
        {"key": "Mbed", "label": "有效料床库存 M_bed", "desc": "kg，主停留时间与热惯性的关键量。", "value": 1800},
        {"key": "n_rpm", "label": "备用窑转速 n", "desc": "r/min；历史有 UX-1201_FA 时优先使用现场反馈，缺失时才用此值。", "value": 1.0},
        {"key": "phiDyn", "label": "动态休止角", "desc": "deg，Saeman 先验参数。", "value": 35},
        {"key": "kTau", "label": "停留时间标定 kτ", "desc": "需示踪/阶跃辨识。", "value": 1.0},
        {"key": "aFill", "label": "料层修正 a_fill", "desc": "料层对持料的修正。", "value": 0},
        {"key": "Hbed", "label": "料层高度 H_bed", "desc": "归一化料层指标。", "value": 0},
        {"key": "aDam", "label": "挡圈修正 a_dam", "desc": "挡圈/内构件修正。", "value": 0},
        {"key": "Ndam", "label": "挡圈数量 N_dam", "desc": "用于持料修正。", "value": 0},
        {"key": "aRing", "label": "结圈修正 a_ring", "desc": "结圈对持料和传热的影响。", "value": 0},
        {"key": "Iring", "label": "结圈强度 I_ring", "desc": "0 表示无明显结圈。", "value": 0},
        {"key": "thetaTransport", "label": "输送迟滞", "desc": "min，出窑到取样位置。", "value": 20},
        {"key": "thetaMeasure", "label": "化验迟滞", "desc": "min，采样到结果返回。", "value": 120},
    ]},
    {"group": "6.3 动态热平衡", "params": [
        {"key": "LHV", "label": "天然气低位热值", "desc": "MJ/Nm3。", "value": 35.8},
        {"key": "etaComb", "label": "燃烧效率", "desc": "燃料热释放效率。", "value": 0.90},
        {"key": "etaH", "label": "物料吸热效率", "desc": "进入料床的有效比例。", "value": 0.18},
        {"key": "T_feed", "label": "入窑物料温度", "desc": "℃。", "value": 25},
        {"key": "preheatTempBlend", "label": "预热温度掺混系数", "desc": "0-1，用 C3/预热器温度修正入窑物料温度。", "value": 0.35},
        {"key": "preheatGain", "label": "单级预热吸热增益", "desc": "每增加一级预热，对有效入料换热的修正。", "value": 0.04},
        {"key": "T_evap_out", "label": "水汽离开温度", "desc": "℃。", "value": 120},
        {"key": "Tamb", "label": "环境温度", "desc": "℃，用于散热。", "value": 25},
        {"key": "cpw", "label": "液态水比热", "desc": "kJ/(kg K)。", "value": 4.18},
        {"key": "cpv", "label": "水蒸气比热", "desc": "kJ/(kg K)。", "value": 2.08},
        {"key": "hfg", "label": "汽化潜热", "desc": "kJ/kg。", "value": 2257},
        {"key": "Cmix", "label": "物料等效比热", "desc": "kJ/(kg ℃)。", "value": 1.05},
        {"key": "dHab", "label": "相变焓", "desc": "kJ/kg-锂辉石。", "value": 150.5},
        {"key": "X_in", "label": "入口转化率", "desc": "烧成段入口 X。", "value": 0},
        {"key": "X_out_target", "label": "目标转化增量", "desc": "用于估算反应吸热。", "value": 0.85},
        {"key": "dtMin", "label": "计算步长", "desc": "min，报表间隔。", "value": 5},
        {"key": "Ashell", "label": "散热面积", "desc": "m2，有效高温段面积。", "value": 28},
        {"key": "chiLoss", "label": "有效散热折减", "desc": "处理点位不是严格外壁温度的情况。", "value": 0.20},
        {"key": "epsShell", "label": "壳体发射率", "desc": "辐射散热参数。", "value": 0.82},
        {"key": "hcShell", "label": "对流系数", "desc": "W/(m2 K)。", "value": 12},
        {"key": "mGasCp", "label": "烟气热容流量", "desc": "kJ/(h ℃)。", "value": 420},
        {"key": "TrefGas", "label": "烟气参考温度", "desc": "℃。", "value": 25},
        {"key": "QairPreheat", "label": "助燃风预热显热", "desc": "kJ/h，没有热风数据可为 0。", "value": 0},
        {"key": "Tmin", "label": "预测温度下限", "desc": "℃。", "value": 20},
        {"key": "Tmax", "label": "预测温度上限", "desc": "℃。", "value": 1150},
    ]},
    {"group": "6.4 动力学", "params": [
        {"key": "k0", "label": "动力学常数 k0", "desc": "1/min，需实验标定。", "value": 0.003},
        {"key": "kScale", "label": "动力学校正系数", "desc": "用化验转化率标定的全局倍率。", "value": 1.0},
        {"key": "Ea", "label": "表观活化能 Ea", "desc": "J/mol。", "value": 120000},
        {"key": "Rgas", "label": "气体常数 R", "desc": "J/(mol K)。", "value": 8.314},
        {"key": "TrefK", "label": "参考温度", "desc": "K。", "value": 1173.15},
        {"key": "TrxnGain", "label": "反应温度增益", "desc": "把软测温度映射到料芯反应温度。", "value": 1.25},
        {"key": "TrxnBias", "label": "反应温度偏置", "desc": "℃，补偿壳温/窑头温到料芯温度差。", "value": 120},
        {"key": "TreactStart", "label": "反应起始温度", "desc": "℃，低于该温度时 α→β 转化近似不累积。", "value": 780},
        {"key": "TreactFull", "label": "完全反应温度", "desc": "℃，高于该温度时温度门控为 1。", "value": 980},
        {"key": "rRef", "label": "参考粒径", "desc": "mm。", "value": 0.075},
        {"key": "rp", "label": "当前粒径", "desc": "mm。", "value": 0.075},
        {"key": "finesFraction", "label": "细粒有效占比", "desc": "0-1，代表接近参考粒径的物料比例。", "value": 0.70},
        {"key": "coarsePenalty", "label": "粗粒反应惩罚", "desc": "粗粒部分相对细粒的动力学倍率。", "value": 0.45},
        {"key": "mExp", "label": "粒径指数", "desc": "动力学粒径修正。", "value": 1},
        {"key": "tauRef", "label": "参考停留时间", "desc": "min，用于把停留时间映射为反应充分度修正。", "value": 90},
        {"key": "nu", "label": "反应级数", "desc": "ν=1 时为一级形式。", "value": 1},
        {"key": "X0", "label": "初始转化率", "desc": "动力学积分初值。", "value": 0},
        {"key": "Xmax", "label": "最大可达转化率", "desc": "受矿相、杂质和工艺上限约束。", "value": 0.96},
    ]},
    {"group": "6.5 观测器/6.6 灰箱软测量", "params": [
        {"key": "Kobs", "label": "温度观测校正", "desc": "越大越贴近温度代理。", "value": 0.65},
        {"key": "deltaXml", "label": "AI 残差 ΔXML", "desc": "无训练模型时建议保持 0。", "value": 0},
        {"key": "deltaXmax", "label": "残差限幅", "desc": "AI 修正最大幅值。", "value": 0.05},
        {"key": "Cmodel", "label": "模型置信度", "desc": "0-1。", "value": 0.8},
        {"key": "Cdomain", "label": "工况域置信度", "desc": "0-1。", "value": 0.8},
    ]},
]


def dataset_analysis(label, proxy, campaigns):
    if not proxy:
        return ""
    max_temp = max((r.get("temp_core_C") for r in proxy if r.get("temp_core_C") is not None), default=None)
    shell_counts = [r.get("temp_shell_count") or 0 for r in proxy]
    max_shell_count = max(shell_counts) if shell_counts else 0
    avg_shell_spread = avg([r.get("temp_shell_spread_C") for r in proxy])
    shell_note = f"；无线测温最多 {max_shell_count} 点，平均极差 {avg_shell_spread:.1f}℃" if avg_shell_spread is not None else ""
    if campaigns:
        best = campaigns[0]
        complete = "完整" if best["complete"] else "未完整冷却"
        return (
            f"{label} 自动识别到 {len(campaigns)} 个高温生产过程；首个过程 {best['start']} 至 {best['end']}，"
            f"{complete}，最高温度代理 {max_temp:.1f}℃{shell_note}。"
        )
    return f"{label} 未识别到温度超过 400℃ 且燃气开启的完整高温过程；最高温度代理 {max_temp:.1f}℃{shell_note}。"


def build_tag_registry():
    updates_path = ROOT / "outputs" / "point_comment_matcher" / "comment_updates.json"
    items = []
    seen = set()
    for item in APPLICATION_TAGS:
        tag = clean_header(item.get("tag"))
        comment = clean_text(item.get("comment"))
        key = (tag, comment)
        seen.add(key)
        items.append({
            "tag": tag,
            "name": clean_text(item.get("name")),
            "comment": comment,
            "sheet": "统一Tag合同",
            "matched_by": "application_defined",
            "loop_no": "",
            "instrument_type": clean_text(item.get("role")),
            "service": comment,
            "source_sheet": "HTML/Node-RED/FUXA合同",
            "source_col": ",".join(item.get("aliases") or []),
            "unit": clean_text(item.get("unit")),
            "role": clean_text(item.get("role")),
            "aliases": item.get("aliases") or [],
        })
    if updates_path.exists():
        with open(updates_path, "r", encoding="utf-8") as f:
            updates = json.load(f)
        for item in updates:
            src = item.get("source", {})
            tag = clean_header(src.get("tag_no") or item.get("name") or src.get("loop_no") or "")
            comment = clean_text(item.get("comment"))
            if not tag:
                continue
            key = (tag, comment)
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "tag": tag,
                "name": clean_text(item.get("name")),
                "comment": comment,
                "sheet": clean_text(item.get("sheet")),
                "matched_by": clean_text(item.get("matched_by")),
                "loop_no": clean_text(src.get("loop_no")),
                "instrument_type": clean_text(src.get("instrument_type")),
                "service": clean_text(src.get("service")),
                "source_sheet": clean_text(src.get("sheet")),
                "source_col": clean_text(src.get("source_col")),
                "unit": "",
                "role": "raw",
                "aliases": [],
            })
    items.sort(key=lambda x: (x["tag"], x["comment"]))
    return items


def write_tag_registry_files(tag_registry):
    json_path = OUT / "tag_registry.json"
    csv_path = OUT / "tag_registry.csv"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"count": len(tag_registry), "items": tag_registry}, f, ensure_ascii=False, indent=2)
    csv_rows = []
    for item in tag_registry:
        row = dict(item)
        row["aliases"] = "|".join(item.get("aliases") or [])
        csv_rows.append(row)
    write_csv(csv_path, csv_rows, ["tag", "name", "comment", "unit", "role", "sheet", "matched_by", "loop_no", "instrument_type", "service", "source_sheet", "source_col", "aliases"])


def build_html(datasets, tag_registry):
    data = {}
    for ds in datasets:
        data[ds["id"]] = ds
    return (
        HTML_TEMPLATE
        .replace("__DATASETS__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        .replace("__PARAM_GROUPS__", json.dumps(PARAM_GROUPS, ensure_ascii=False, separators=(",", ":")))
        .replace("__TAG_REGISTRY__", json.dumps(tag_registry, ensure_ascii=False, separators=(",", ":")))
    )


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tag_registry = build_tag_registry()
    write_tag_registry_files(tag_registry)
    series, columns, audit, source_sample = extract_new_pdf_tables()
    merged_rows, headers = write_merged(series, columns)
    march_temp_source_sample = []
    march_temp_audit = merge_supplemental_temperature_dir(merged_rows, march_temp_source_sample)
    headers = ["timestamp"] + ordered_headers_from_rows(merged_rows)
    write_csv(OUT / "merged_timeseries_202634_2026326.csv", merged_rows, headers, round_numeric=True)
    proxy_new, cols_used = proxy_from_merged(merged_rows, headers)
    segments_new = stage_segments(proxy_new)
    campaigns_new = detect_campaigns(proxy_new)

    proxy_fields = [
        "timestamp", "stage", "temp_shell_C", "temp_shell_avg_C", "temp_shell_robust_C", "temp_shell_max_C", "temp_shell_min_C", "temp_shell_spread_C", "temp_shell_count",
        "temp_shell_ch1_C", "temp_shell_ch2_C", "temp_shell_ch3_C", "temp_shell_ch4_C", "temp_shell_ch5_C",
        "temp_tail_C", "temp_preheater_C", "temp_c1_C", "temp_c2_C", "temp_c3_C",
        "temp_bag_in_C", "temp_bag_out_C", "temp_kiln_head_C", "temp_cooler_air_out_C", "temp_cooler_discharge_C",
        "temp_dust_in_1211_C", "temp_dust_in_1316_C", "temp_cw_in_C", "temp_cw_out_C", "temp_core_C",
        "fuel_1113", "fuel_pressure_1113", "valve_1113_1", "valve_1113_2", "fan_current_1113", "air_freq_1113",
        "valve_1203", "fan_current_1203",
        "fuel_1203", "fuel_pressure_1203", "air_1203", "air_pressure_1203", "air_freq_1203", "air_fuel_ratio_proxy",
        "feed_1103", "feed_1305", "feed_1103_set", "feed_1305_set", "feed_1103_total", "feed_1305_total", "feed_total_proxy", "feed_proxy",
        "preheat_level", "o2_pct", "co", "no", "so2", "head_pressure", "tail_pressure", "motor_1104", "motor_1105", "motor_1106", "motor_1108", "motor_1109", "kiln_speed_1201", "vsd_1201",
        "cooler_oil_temp", "cooler_freq", "q_fuel_scenario_MJ_h", "safety_note",
    ]
    write_csv(OUT / "proxy_timeseries_202634_2026326.csv", proxy_new, proxy_fields, round_numeric=True)
    write_csv(OUT / "stage_segments_202634_2026326.csv", segments_new, ["stage", "start", "end", "points", "duration_h", "avg_temp_core_C", "max_temp_core_C", "avg_fuel_1203", "avg_feed_proxy", "avg_kiln_speed_1201", "preheat_level", "preheat_label", "preheat_coverage", "feed_total_raw", "feed_total_1103", "feed_total_1305", "feed_total_method", "feed_on_ratio", "avg_o2_pct"], round_numeric=True)
    write_csv(OUT / "campaigns_202634_2026326.csv", campaigns_new, ["name", "start", "end", "duration_h", "production_start", "production_end", "production_duration_h", "max_temp_core_C", "avg_fuel_1203", "avg_kiln_speed_1201", "preheat_level", "preheat_label", "preheat_coverage", "feed_total_raw", "feed_total_1103", "feed_total_1305", "feed_total_method", "production_feed_total_raw", "feed_on_ratio", "complete", "start_index", "end_index", "production_start_index", "production_end_index"], round_numeric=True)
    write_csv(OUT / "source_trace_sample_202634_2026326_temperature.csv", march_temp_source_sample, ["timestamp", "column", "value", "pdf", "page", "table"], round_numeric=True)
    source_sample.extend(march_temp_source_sample[: max(0, 10000 - len(source_sample))])
    write_csv(OUT / "source_trace_sample_202634_2026326.csv", source_sample, ["timestamp", "column", "value", "pdf", "page", "table"], round_numeric=True)
    with open(OUT / "pdf_audit_202634_2026326.json", "w", encoding="utf-8") as f:
        json.dump({"base": audit, "supplemental_temperature": march_temp_audit}, f, ensure_ascii=False, indent=2)

    datasets = []
    datasets.append({
        "id": "202634_2026326",
        "label": "2026-03-04 至 2026-03-27 历史过程",
        "source": str(DATA_NEW),
        "rows": compact_for_html(proxy_new),
        "segments": segments_new,
        "campaigns": campaigns_new,
        "analysis": dataset_analysis("2026-03-04 至 2026-03-27", proxy_new, campaigns_new),
    })
    old = load_old_dataset()
    if old:
        old_norm = [{
            "timestamp": r["t"],
            "temp_core_C": r.get("tempCore"),
            "fuel_1203": r.get("fuel"),
            "preheat_level": r.get("preheatLevel"),
        } for r in old["rows"]]
        old["analysis"] = dataset_analysis(old["label"], old_norm, old["campaigns"])
        datasets.append(old)
    html_path = OUT / "process_replay_multiperiod.html"
    html_path.write_text(build_html(datasets, tag_registry), encoding="utf-8")
    summary = {
        "new_data_dir": str(DATA_NEW),
        "supplemental_temperature_dir": str(MARCH_TEMP_DIR),
        "tag_registry_count": len(tag_registry),
        "new_points": len(proxy_new),
        "new_columns": len(headers),
        "new_segments": len(segments_new),
        "new_campaigns": campaigns_new,
        "supplemental_temperature_audit": march_temp_audit,
        "html": str(html_path),
        "cols_used": cols_used,
    }
    with open(OUT / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
