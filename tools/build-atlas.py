#!/usr/bin/env python3
# MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT
"""Сборка индекса SiaPLC-Atlas из живых RELEASE-каталогов FBD и HMI.

Это ещё снимок (не демон): генератор читает файлы-первоисточники и пишет
производные atlas/data/*.json. Старые gallery.json, сайтовые passports/templates/widgets
и мастер-SQLite больше не источники. У каждой записи есть относительный путь,
хеш, время изменения источника, версия программы и статус доступности.

Запуск: python tools\\build-atlas.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ATLAS = os.path.join(PROJECT, "atlas")
DATA = os.path.join(ATLAS, "data")
IMAGES = os.path.join(ATLAS, "images")
SHOWCASE = os.path.join(PROJECT, "showcase")

PROJECTS = os.path.dirname(os.path.dirname(PROJECT))
FBD = os.path.join(PROJECTS, "RELEASE", "SiaPLC-FBD-Mini")
HMI = os.path.join(PROJECTS, "RELEASE", "SiaPLC-HMI-Mini")
PASSPORTS = os.path.join(FBD, "Standards", "Passports")
I18N_DIR = os.path.join(FBD, "Standards", "i18n")
TEMPLATES = os.path.join(FBD, "Codegen", "Templates")
USER_STANDART = os.path.join(FBD, "USER-STANDART")
WIDGETS = os.path.join(HMI, "Standards", "widgets")
FBD_GALLERY = os.path.join(FBD, "assets", "fbd-mini", "widgets", "gallery.json")
FBD_PICTURES = os.path.dirname(FBD_GALLERY)
# Пользовательское руководство Атласа — отдельный многоязычный источник обо всей связке FBD + HMI.
# Старый help.json внутри FBD остаётся справкой самой программы и здесь больше не используется.
HELP = os.path.join(PROJECT, "content", "help.json")
HELP_IMAGES = os.path.join(PROJECT, "content", "images")
LIBS = os.path.join(FBD, "libs")
# Стандартная библиотека примеров живёт в самом Атласе; FBD её больше не носит.
EXAMPLES = os.path.join(PROJECT, "Projects", "SiaPlc-STANDART-Projects", "examples")
# Примеры пользователей — только явно отобранные куратором реальные проекты.
# Это не автоматическое сканирование всех папок: User_DEMO и тестовые дубли
# никогда не попадают в публичный список.
USER_EXAMPLES_SOURCE = os.path.join(PROJECT, "content", "user-examples.json")

VERSION = "3.1.0"
LICENSE = ("MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · "
           "Source: https://siaplc.ru")
BUILT_AT = datetime.now().astimezone().isoformat(timespec="seconds")
DIAG = {"errors": [], "warnings": []}


def load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mtime_of(path):
    return datetime.fromtimestamp(os.path.getmtime(path)).astimezone().isoformat(timespec="seconds")


def inspect_png(path):
    """Проверяет, что канонический файл — непустой PNG, и отдаёт его размеры."""
    try:
        size = os.path.getsize(path)
        if size < 64:
            return None, "файл слишком мал"
        with open(path, "rb") as fh:
            head = fh.read(24)
            fh.seek(max(0, size - 12))
            tail = fh.read(12)
        if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
            return None, "не PNG или нет IHDR"
        width, height = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        if width <= 0 or height <= 0:
            return None, "нулевой размер"
        if b"IEND" not in tail:
            return None, "нет конечного чанка IEND"
        return {"width": width, "height": height}, ""
    except OSError as error:
        return None, str(error)


def rel(path, root):
    return os.path.relpath(path, root).replace("\\", "/")


def t(ru, en="", zh=""):
    return {"ru": ru, "en": en or ru, "zh": zh or ru}


VISUAL_ONLY = {"ui.note": t("Заметка на схеме", "Scheme note", "电路图注释")}
VISUAL_NOTICE = t(
    "Декоративный визуальный блок для плаката/схемы оборудования. Не выполняет логику, не управляет железом, код не генерируется; на холсте просто пропускает сигнал для наглядности.",
    "Decorative visual block for a hardware poster or illustrative scheme. It performs no logic, controls no hardware and generates no code; on the canvas it only passes a signal through for visual clarity.",
    "用于设备海报或示意图的装饰性视觉模块。不执行逻辑、不控制硬件、不生成代码；在画布上仅用于直观展示信号通过。")


def csproj_version(root, project_id):
    path = os.path.join(root, project_id + ".csproj")
    try:
        text = open(path, encoding="utf-8-sig").read()
        match = re.search(r"<Version>([^<]+)</Version>", text)
        return (match.group(1).strip(), rel(path, root)) if match else ("", "")
    except OSError:
        return ("", "")


FBD_VERSION, FBD_VERSION_REL = csproj_version(FBD, "SiaPLC-FBD-Mini")
HMI_VERSION, HMI_VERSION_REL = csproj_version(HMI, "SiaPLC-HMI-Mini")
ATLAS_VERSION, _ = csproj_version(PROJECT, "SiaPLC-Atlas")


def problem(message, warning=False):
    DIAG["warnings" if warning else "errors"].append(message)


def fingerprint(files):
    """Хеш набора (относительный путь + содержимое). Время сборки сюда не входит."""
    h = hashlib.sha256()
    for path, root in sorted(files, key=lambda pair: pair[0]):
        r = rel(path, root)
        h.update(r.encode("utf-8"))
        h.update(b"\0")
        h.update(sha256_of(path).encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def meta(file_id, title, desc, source_path, *, program="", version="", files=(), extra=None):
    stamps = [os.path.getmtime(path) for path, _ in files if os.path.isfile(path)]
    actual = ""
    if source_path:
        parts = source_path.replace("\\", "/").split("/")
        if program in ("SiaPLC-FBD-Mini", "SiaPLC-HMI-Mini"):
            rest = parts[1:] if parts and parts[0] == program else parts
            actual = os.path.join(PROJECTS, "RELEASE", program, *rest)
        elif program == "SiaPLC-Atlas":
            actual = os.path.join(PROJECT, *parts)
    doc = {
        "id": file_id,
        "title": title,
        "desc": desc,
        "built_at": BUILT_AT,
        "updated_at": datetime.fromtimestamp(max(stamps)).astimezone().isoformat(timespec="seconds") if stamps else "",
        "source_path": source_path.replace("\\", "/"),
        "source_program": program,
        "source_version": version,
        "source_exists": bool(actual) and os.path.exists(actual),
        "freshness": "snapshot",
    }
    if files:
        doc["source_files"] = len(files)
        doc["source_fingerprint"] = fingerprint(files)
    if extra:
        doc.update(extra)
    return doc


# ── FBD: паспорта, переводы, шаблоны ───────────────────────────────────

def load_i18n():
    default = "ru"
    languages = [{"code": "ru", "title": "Русский"}]
    by_lang = {}
    index = os.path.join(I18N_DIR, "index.json")
    if not os.path.isfile(index):
        problem("FBD: нет Standards/i18n/index.json — только русский")
        return {"default": default, "languages": languages, "by_lang": by_lang}
    try:
        doc = load_json(index)
    except (ValueError, OSError) as error:
        problem("FBD: битый i18n/index.json: " + str(error))
        return {"default": default, "languages": languages, "by_lang": by_lang}
    default = doc.get("default") or "ru"
    for entry in doc.get("languages") or []:
        code = str(entry.get("code") or "").strip()
        if not code:
            continue
        if code not in [item["code"] for item in languages]:
            languages.append({"code": code, "title": entry.get("title") or code})
        name = str(entry.get("file") or "")
        if not name:
            continue
        path = os.path.join(I18N_DIR, name)
        if not os.path.isfile(path):
            problem(f"FBD: нет файла перевода {name}")
            continue
        try:
            td = load_json(path)
            by_lang[code] = {"passports": td.get("passports") or {}, "params": td.get("params") or {}}
        except (ValueError, OSError) as error:
            problem(f"FBD: битый перевод {name}: {error}")
    return {"default": default, "languages": languages, "by_lang": by_lang}


I18N = load_i18n()
OTHER_LANGS = [item["code"] for item in I18N["languages"] if item["code"] != I18N["default"]]


def texts(bid, field, ru_value, missing):
    """Текст поля на всех языках. Нет перевода — откат на русский и явная метка."""
    out = {I18N["default"]: ru_value}
    for code in OTHER_LANGS:
        entry = ((I18N["by_lang"].get(code) or {}).get("passports") or {}).get(bid) or {}
        value = entry.get(field)
        if value:
            out[code] = value
        else:
            out[code] = ru_value
            if ru_value:
                missing.add(code)
    return out


def param_texts(title, ru_value, missing):
    out = {I18N["default"]: ru_value}
    for code in OTHER_LANGS:
        value = ((I18N["by_lang"].get(code) or {}).get("params") or {}).get(title) if title else None
        if value:
            out[code] = value
        else:
            out[code] = ru_value
            if ru_value and title:
                missing.add(code)
    return out


def read_passports():
    found = {}
    raw_files = []
    for dirpath, _, names in os.walk(PASSPORTS):
        for name in sorted(names):
            if not name.endswith(".json"):
                continue
            full = os.path.join(dirpath, name)
            raw_files.append((full, FBD))
            try:
                doc = load_json(full)
            except (ValueError, OSError) as error:
                problem(f"FBD: битый паспорт {rel(full, FBD)}: {error}")
                continue
            bid = str(doc.get("id") or "").strip()
            if not bid:
                problem(f"FBD: паспорт без id {rel(full, FBD)}")
                continue
            if bid in found:
                problem(f"FBD: дубль id {bid}: {rel(found[bid][0], FBD)} и {rel(full, FBD)}")
                continue
            found[bid] = (full, doc)
    return found, raw_files


def resolve_template(snippet):
    """Повторяет порядок UserStandart.FindTemplate: пользовательский шаблон главнее."""
    if not snippet or not str(snippet).strip():
        return {"status": "not_required", "label": "генерация не предусмотрена"}
    rel_snippet = str(snippet).strip().replace("\\", "/").lstrip("/")
    if ".." in rel_snippet.split("/"):
        return {"status": "missing", "label": "недопустимый путь шаблона", "snippet": str(snippet)}
    candidates = [
        (os.path.join(USER_STANDART, "Templates", rel_snippet), "overridden", "USER-STANDART/Templates"),
        (os.path.join(USER_STANDART, rel_snippet), "overridden", "USER-STANDART"),
        (os.path.join(USER_STANDART, "Codegen", "Templates", rel_snippet), "overridden", "USER-STANDART/Codegen/Templates"),
        (os.path.join(FBD, "Codegen", "Templates", rel_snippet), "available", "Codegen/Templates"),
    ]
    for path, status, layer in candidates:
        if os.path.isfile(path):
            return {"status": status, "layer": layer, "path": rel(path, FBD), "sha256": sha256_of(path),
                    "source_mtime": mtime_of(path), "exists": True, "snippet": rel_snippet}
    return {"status": "missing", "layer": "", "path": "Codegen/Templates/" + rel_snippet,
            "exists": False, "snippet": rel_snippet}


def ports(value, with_title=False):
    out = []
    if isinstance(value, dict):
        for key, field in value.items():
            if not isinstance(field, dict):
                continue
            out.append({"id": str(key), "type": field.get("type", ""), "title": field.get("title", "") if with_title else ""})
    elif isinstance(value, list):
        for port in value:
            if not isinstance(port, dict):
                continue
            out.append({"id": port.get("id", ""), "type": port.get("type", "") or port.get("kind", ""),
                        "title": port.get("title", "") if with_title else ""})
    return out


def parameters(doc, missing):
    out = []
    for name, param in (doc.get("parameters") or {}).items():
        param = param or {}
        title_ru = param.get("title", "")
        item = {
            "name": name, "type": param.get("type", ""), "default": param.get("default", ""),
            "title": param_texts(title_ru, title_ru, missing),
        }
        for key in ("min", "max", "step", "options", "unit"):
            if key in param:
                item[key] = param[key]
        out.append(item)
    return out


# Утверждённая Капитаном функциональная классификация (рекомендации 20.12.2026).
# Группа — ответ на вопрос «какую задачу решает блок», а не префикс id и не технический category.
# Единственный источник вкладки — явное поле "group" в паспорте; Atlas не угадывает его по префиксу.
GROUPS = [
    ("inputs", "Входы", "Inputs", "输入",
     "Кнопки, дискретные и аналоговые входы, расширители ввода."),
    ("sensors", "Датчики", "Sensors", "传感器",
     "Измерение температуры, света, расстояния, давления и других величин; идентификация."),
    ("actuators", "Исполнители", "Actuators", "执行器",
     "Реле, приводы, силовые выходы, нагрев и звуковое оповещение."),
    ("displays", "Дисплеи и индикация", "Displays and indicators", "显示与指示",
     "Локальные экраны, индикаторы, сигнальные лампы и светодиодные ленты."),
    ("network", "Сеть и интерфейсы связи", "Network and interfaces", "网络与接口",
     "Wi-Fi, HTTP, CAN, UART, Modbus и упаковка пакетов для передачи."),
    ("timers", "Таймеры и время", "Timers and time", "定时器与时间",
     "Задержки, генераторы, часы, даты, NTP и расписания."),
    ("data", "Данные и память", "Data and memory", "数据与存储",
     "Массивы, строки, записи, журналы и энергонезависимое хранение."),
    ("web", "Веб и HMI", "Web and HMI", "网页与HMI",
     "Веб-сервер и однозадачные кубики панели оператора."),
    ("plc", "Питание и безопасность", "Power and safety", "电源与安全",
     "Питание, защита, безопасность и промышленные контроллеры."),
    ("logic", "Логика", "Logic", "逻辑",
     "Чистая алгоритмика, математика и управление внутри контроллера."),
]
GROUP_INDEX = {slug: i for i, (slug, *_rest) in enumerate(GROUPS)}


def build_blocks():
    passports, raw_files = read_passports()
    gallery_by_id = {}
    gallery_generated = ""
    if os.path.isfile(FBD_GALLERY):
        try:
            gallery_doc = load_json(FBD_GALLERY)
            gallery_generated = str(gallery_doc.get("generated") or "")
            for group in gallery_doc.get("groups") or []:
                for entry in group.get("items") or []:
                    pid = str(entry.get("id") or "").strip()
                    if pid:
                        gallery_by_id[pid] = entry
        except (ValueError, OSError) as error:
            problem("FBD: битый gallery.json: " + str(error))
    else:
        problem("FBD: нет канонического assets/fbd-mini/widgets/gallery.json")

    def block_image(bid):
        """Только канонический PNG из gallery.json; копия в Атласе — производный кэш."""
        entry = gallery_by_id.get(bid)
        if not entry:
            reason = "паспорта ещё нет в каноническом gallery.json"
            problem("FBD: нет картинки для " + bid + ": " + reason)
            return {"image": "", "image_status": "missing", "image_reason": reason,
                    "image_source": "", "image_source_exists": False}
        image_rel = str(entry.get("image") or "").replace("\\", "/").strip("/")
        if not image_rel or image_rel.startswith("/") or ".." in image_rel.split("/") or not image_rel.lower().endswith(".png"):
            reason = "в gallery.json нет допустимого относительного PNG-пути"
            problem("FBD: нет картинки для " + bid + ": " + reason)
            return {"image": "", "image_status": "missing", "image_reason": reason,
                    "image_source": "", "image_source_exists": False}
        source = os.path.abspath(os.path.join(FBD_PICTURES, *image_rel.split("/")))
        root = os.path.abspath(FBD_PICTURES)
        if not source.startswith(root + os.sep) or not os.path.isfile(source):
            reason = "канонический PNG не найден: assets/fbd-mini/widgets/" + image_rel
            problem("FBD: нет картинки для " + bid + ": " + reason)
            return {"image": "", "image_status": "missing", "image_reason": reason,
                    "image_source": rel(source, FBD), "image_source_exists": False}
        info, error = inspect_png(source)
        if info is None:
            reason = "канонический PNG не открывается: " + error
            problem("FBD: нет картинки для " + bid + ": " + reason)
            return {"image": "", "image_status": "missing", "image_reason": reason,
                    "image_source": rel(source, FBD), "image_source_exists": True}
        sha = sha256_of(source)
        destination = os.path.join(IMAGES, "blocks", *image_rel.split("/"))
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        shutil.copyfile(source, destination)
        if info["width"] != 600:
            DIAG["warnings"].append(
                f"FBD: картинка {bid} имеет ширину {info['width']}px (канон требует 600px; файл не подменяется)")
        return {
            "image": "images/blocks/" + image_rel + "?v=" + sha[:12],
            "image_status": "ready",
            "image_reason": "",
            "image_source": rel(source, FBD),
            "image_source_exists": True,
            "image_sha256": sha,
            "image_bytes": os.path.getsize(source),
            "image_mtime": mtime_of(source),
            "image_captured_at": gallery_generated or mtime_of(source),
            "image_width": info["width"],
            "image_height": info["height"],
            "image_format": "png",
        }

    groups = {}
    visual_items = []
    missing_language_count = 0
    no_template = []
    missing_template = []
    missing_images = []
    for bid in sorted(passports):
        path, doc = passports[bid]
        human = doc.get("human") or {}
        missing = set()
        codegen = doc.get("codegen") if isinstance(doc.get("codegen"), dict) else {}
        tpl = resolve_template(codegen.get("snippet") or "")
        if tpl["status"] == "not_required":
            no_template.append(bid)
        elif tpl["status"] == "missing":
            missing_template.append(bid)
            problem(f"FBD: нет шаблона для {bid}: {tpl.get('path', '')}")
        inputs = ports(doc.get("inputs")) or ports(codegen.get("inputs"))
        outputs = ports(doc.get("outputs")) or ports(codegen.get("outputs"))
        item = {
            "id": bid,
            "name": texts(bid, "name", doc.get("name") or bid, missing),
            "desc": texts(bid, "human.problem", human.get("problem") or "", missing),
            "how": texts(bid, "human.how", human.get("how") or "", missing),
            "purpose": texts(bid, "purpose", doc.get("purpose") or "", missing),
            "tip": texts(bid, "human.tip", human.get("tip") or "", missing),
            "inputs": inputs,
            "outputs": outputs,
            "terminals": doc.get("terminals") or [],
            "parameters": parameters(doc, missing),
            "version": doc.get("version", ""),
            "category": doc.get("category", ""),
            "kind": doc.get("kind", ""),
            "group": doc.get("group", "") if doc.get("kind") != "ui" else "",
            "visual_only": doc.get("kind") == "ui",
            "block_role": "visual" if doc.get("kind") == "ui" else "functional",
            "deprecated": bool(doc.get("deprecated")),
            "replaced_by": doc.get("replacedBy") or [],
            "widget": doc.get("widget", ""),
            "binding": doc.get("binding") or {},
            "codegen": {key: codegen.get(key, "" if key not in ("libraries",) else [])
                        for key in ("class", "snippet", "init", "update", "constructor", "libraries")},
            "template": tpl,
            **block_image(bid),
            "passport": rel(path, PASSPORTS),
            "source_path": rel(path, FBD),
            "source_exists": True,
            "source_sha256": sha256_of(path),
            "source_mtime": mtime_of(path),
            "source_program": "SiaPLC-FBD-Mini",
            "source_version": FBD_VERSION,
            "translation": {
                "complete": not missing,
                "fallback_to_ru": sorted(missing),
                "available_languages": [code for code in ["ru"] + OTHER_LANGS if code not in missing],
            },
            "examples": [],
        }
        if missing:
            missing_language_count += 1
        if item["image_status"] != "ready":
            missing_images.append(bid)
        if item["visual_only"]:
            item["visual_notice"] = VISUAL_NOTICE
            visual_items.append(item)
        else:
            slug = doc.get("group", "").strip()
            if slug not in GROUP_INDEX:
                problem(f"FBD: паспорт {bid} не имеет допустимого group из утверждённых 10 вкладок (получено {slug!r})")
                continue
            groups.setdefault(slug, []).append(item)

    result_groups = []
    for slug, ru_name, en_name, zh_name, ru_desc in GROUPS:
        items = groups.get(slug) or []
        if not items:
            continue
        result_groups.append({
            "slug": slug,
            "title": {"ru": ru_name, "en": en_name, "zh": zh_name},
            "desc": {"ru": ru_desc, "en": ru_desc, "zh": ru_desc},
            "items": items,
        })

    doc = {
        "meta": {
            **meta("blocks", t("Блоки", "Blocks", "模块"),
                   t("Рабочие блоки из живых паспортов SiaPLC-FBD-Mini: назначение, порты, параметры и кодогенерация. Визуальные элементы для плаката — в отдельном разделе.",
                     "Functional blocks from the live SiaPLC-FBD-Mini passports: purpose, ports, parameters and code generation. Poster-only visual elements are in a separate section.",
                     "来自实时 SiaPLC-FBD-Mini 护照的工作模块：用途、端口、参数和代码生成。仅用于海报的视觉元素单独列出。"),
                   "SiaPLC-FBD-Mini/Standards/Passports", program="SiaPLC-FBD-Mini", version=FBD_VERSION,
                   files=raw_files),
            "count": len(passports) - len(visual_items),
            "blocks_total": len(passports),
            "blocks_functional": len(passports) - len(visual_items),
            "blocks_visual": len(visual_items),
            "source_count": len(passports),
            "groups_count": len(result_groups),
            "group_source": "passport.group (явная функциональная роль, утверждённая 20.12.2026)",
            "passports_without_template": len(no_template),
            "passports_template_missing": len(missing_template),
            "passports_translation_fallback": missing_language_count,
            "image_ready_blocks": len(passports) - len(missing_images),
            "image_missing_blocks": len(missing_images),
            "missing_images": missing_images,
            "languages": I18N["languages"],
            "default_language": I18N["default"],
            "freshness": "snapshot",
            "built_at": BUILT_AT,
            "image_policy": "canonical FBD gallery.json + PNG; Атлас хранит производный кэш с SHA-256",
        },
        "kind": "blocks",
        "groups": result_groups,
        "visuals": visual_items,
    }
    return doc, passports


def build_libraries(blocks_doc):
    by_snippet = defaultdict(list)
    for group in blocks_doc.get("groups") or []:
        for item in group.get("items") or []:
            tpl_path = (item.get("template") or {}).get("path", "")
            if tpl_path.startswith("Codegen/Templates/"):
                by_snippet[tpl_path[len("Codegen/Templates/"):]].append(item["id"])

    templates = []
    template_files = []
    if os.path.isdir(TEMPLATES):
        for dirpath, _, names in os.walk(TEMPLATES):
            for name in sorted(names):
                if not name.endswith(".tpl"):
                    continue
                full = os.path.join(dirpath, name)
                template_files.append((full, FBD))
                rel_tpl = rel(full, TEMPLATES)
                users = sorted(by_snippet.get(rel_tpl) or [])
                templates.append({
                    "file": rel_tpl,
                    "block": ", ".join(users) if users else "",
                    "used_by": users,
                    "bytes": os.path.getsize(full),
                    "source_path": rel(full, FBD),
                    "source_exists": True,
                    "source_sha256": sha256_of(full),
                    "source_mtime": mtime_of(full),
                    "source_version": FBD_VERSION,
                })
    else:
        problem("FBD: нет Codegen/Templates")
    templates.sort(key=lambda entry: entry["file"])

    external = []
    if os.path.isdir(LIBS):
        for folder in sorted(os.listdir(LIBS)):
            path = os.path.join(LIBS, folder)
            if not os.path.isdir(path):
                continue
            files = sum(len(names) for _, _, names in os.walk(path))
            external.append({"name": folder, "files": files, "source_path": rel(path, FBD)})

    return {
        "meta": {
            **meta("libraries", t("Библиотеки", "Libraries", "库"),
                   t("Шаблоны кода из живого Codegen/Templates и внешние библиотеки PlatformIO.",
                     "Code templates from the live Codegen/Templates and external PlatformIO libraries.",
                     "来自实时 Codegen/Templates 的代码模板和外部 PlatformIO 库。"),
                   "SiaPLC-FBD-Mini/Codegen/Templates + SiaPLC-FBD-Mini/libs",
                   program="SiaPLC-FBD-Mini", version=FBD_VERSION, files=template_files,
                   extra={"source_exists": os.path.isdir(TEMPLATES) and os.path.isdir(LIBS)}),
            "count": len(templates) + len(external),
            "templates": len(templates),
            "external": len(external),
            "templates_used_by_passports": sum(1 for item in templates if item["used_by"]),
            "templates_without_passport_link": sum(1 for item in templates if not item["used_by"]),
        },
        "kind": "libraries",
        "templates": templates,
        "external": external,
    }


# ── HMI: виджеты ───────────────────────────────────────────────────────

def build_widgets():
    items = []
    raw_files = []
    fallback_langs = ["en", "zh"]
    missing_images = []
    # Утверждённая Капитаном функциональная таксономия HMI (8 категорий, 28 подразделов).
    # Физические папки и оба поля widget.json обязаны совпадать с этим справочником.
    taxonomy_path = os.path.join(HMI, "Standards", "widget-taxonomy.json")
    category_defs = []
    try:
        taxonomy = load_json(taxonomy_path)
        category_defs = sorted(taxonomy.get("categories") or [], key=lambda c: (c.get("order", 1000), str(c.get("name", "")).casefold()))
    except (ValueError, OSError) as error:
        problem("HMI: нет/битая утверждённая таксономия Standards/widget-taxonomy.json: " + str(error))
    allowed_taxonomy = {
        str(category.get("name", "")): {
            str(group.get("name", "")) for group in (category.get("groups") or [])
        }
        for category in category_defs
    }
    for dirpath, _, names in os.walk(WIDGETS):
        if "widget.json" not in names:
            continue
        full = os.path.join(dirpath, "widget.json")
        raw_files.append((full, HMI))
        try:
            doc = load_json(full)
        except (ValueError, OSError) as error:
            problem(f"HMI: битый widget.json {rel(full, HMI)}: {error}")
            continue
        wid = str(doc.get("id") or os.path.basename(dirpath)).strip()
        rel_parts = os.path.relpath(dirpath, WIDGETS).split(os.sep)
        tree_path = rel_parts[:-1] if len(rel_parts) >= 3 else []
        category_name = str(doc.get("category") or "").strip()
        group_name = str(doc.get("group") or "").strip()
        if len(tree_path) != 2:
            problem(f"HMI: {wid}: папка должна быть <категория>/<подраздел>/<widget>, получено {tree_path!r}")
        elif category_name not in allowed_taxonomy:
            problem(f"HMI: {wid}: category {category_name!r} отсутствует в утверждённой таксономии 20.12.2026")
        elif group_name not in allowed_taxonomy[category_name]:
            problem(f"HMI: {wid}: group {group_name!r} отсутствует в категории {category_name!r}")
        elif tree_path != [category_name, group_name]:
            problem(f"HMI: {wid}: физический путь {tree_path!r} не совпадает с widget.json {[category_name, group_name]!r}")
        preview = os.path.join(dirpath, "preview.png")
        preview_source = rel(preview, HMI)
        if os.path.isfile(preview):
            raw_files.append((preview, HMI))
            info, error = inspect_png(preview)
            if info is None:
                problem(f"HMI: нет картинки для {wid}: preview.png не открывается ({error})")
                image_fields = {
                    "image": "", "image_status": "missing",
                    "image_reason": "канонический preview.png не открывается: " + error,
                    "image_source": preview_source, "image_source_exists": True,
                }
            else:
                image_sha = sha256_of(preview)
                safe = re.sub(r"[^A-Za-z0-9._-]+", "_", wid).strip("._") or "widget"
                target = os.path.join(IMAGES, "widgets", safe + ".png")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(preview, target)
                if (info["width"], info["height"]) != (360, 200):
                    DIAG["warnings"].append(
                        f"HMI: preview.png {wid} имеет размер {info['width']}x{info['height']} (канон требует 360x200; файл не подменяется)")
                image_fields = {
                    "image": f"images/widgets/{safe}.png?v={image_sha[:12]}",
                    "image_status": "ready", "image_reason": "",
                    "image_source": preview_source, "image_source_exists": True,
                    "image_sha256": image_sha, "image_bytes": os.path.getsize(preview),
                    "image_mtime": mtime_of(preview), "image_captured_at": mtime_of(preview),
                    "image_width": info["width"], "image_height": info["height"], "image_format": "png",
                }
        else:
            reason = "канонический preview.png ещё не создан поставщиком HMI"
            problem("HMI: нет картинки для " + wid + ": Standards/widgets/.../preview.png отсутствует")
            image_fields = {
                "image": "", "image_status": "missing", "image_reason": reason,
                "image_source": preview_source, "image_source_exists": False,
            }
        if image_fields["image_status"] != "ready":
            missing_images.append(wid)
        items.append({
            "id": wid,
            "name": doc.get("name") or wid,
            "purpose": doc.get("purpose") or "",
            "how": doc.get("how") or "",
            "hint": doc.get("hint") or "",
            "category": doc.get("category") or "",
            "group": doc.get("group") or "",
            "folder": os.path.basename(dirpath),
            "tree_path": tree_path,
            "version": doc.get("version") or "",
            "display": doc.get("display") or [],
            "files": doc.get("files") or [],
            "demo": doc.get("demo") or {},
            **image_fields,
            "source_path": rel(full, HMI),
            "source_exists": True,
            "source_sha256": sha256_of(full),
            "source_mtime": mtime_of(full),
            "source_program": "SiaPLC-HMI-Mini",
            "source_version": HMI_VERSION,
            "translation": {"complete": False, "fallback_to_ru": fallback_langs, "available_languages": ["ru"]},
        })
    items.sort(key=lambda entry: entry["id"])
    tree = []
    for category_def in category_defs:
        top = str(category_def.get("name", ""))
        top_ids = [item["id"] for item in items if item.get("tree_path", [])[:1] == [top]]
        groups = []
        for group_def in sorted(category_def.get("groups") or [], key=lambda g: (g.get("order", 1000), str(g.get("name", "")).casefold())):
            sub = str(group_def.get("name", ""))
            ids = [item["id"] for item in items if item.get("tree_path", [])[:2] == [top, sub]]
            if ids:
                groups.append({"name": sub, "count": len(ids), "widget_ids": ids})
            else:
                problem(f"HMI: утверждённый подраздел {top} / {sub} пуст — нулевые категории запрещены")
        if not top_ids:
            problem(f"HMI: утверждённая категория {top} пуста — нулевые категории запрещены")
            continue
        tree.append({"name": top, "count": len(top_ids), "groups": groups})
    return {
        "meta": {
            **meta("widgets", t("Виджеты", "Widgets", "组件"),
                   t("Живой каталог виджетов SiaPLC-HMI-Mini. Показываются только канонические preview.png из папок виджетов.",
                     "Live SiaPLC-HMI-Mini widget catalogue. Only canonical preview.png files from the widget folders are shown.",
                     "实时 SiaPLC-HMI-Mini 组件目录。仅显示组件文件夹中的标准 preview.png。"),
                   "SiaPLC-HMI-Mini/Standards/widgets", program="SiaPLC-HMI-Mini", version=HMI_VERSION,
                   files=raw_files),
            "count": len(items),
            "image_ready_widgets": len(items) - len(missing_images),
            "image_missing_widgets": len(missing_images),
            "missing_images": missing_images,
            "translations_ru_only": True,
            "freshness": "snapshot",
            "built_at": BUILT_AT,
            "image_policy": "только canonical Standards/widgets/.../preview.png; старые сайтовые preview не используются",
            "tree_source": "Standards/widget-taxonomy.json + совпадающие физические папки Standards/widgets/<категория>/<подраздел>/<widget>; пустые категории запрещены",
            "taxonomy_schema": taxonomy.get("schema", "") if category_defs else "",
            "taxonomy_categories": len(category_defs),
        },
        "kind": "widgets",
        "items": items,
        "tree": tree,
    }


# ── Живой стандарт, руководство и своя витрина ──────────────────────────

def count_files(folder, exts=None):
    if not os.path.isdir(folder):
        return 0
    total = 0
    for _, _, names in os.walk(folder):
        for name in names:
            if not exts or name.lower().endswith(exts):
                total += 1
    return total


def build_standards():
    parts_spec = [
        ("passports", "Паспорта", os.path.relpath(PASSPORTS, FBD), "Что делает блок: порты, параметры, кодогенерация."),
        ("templates", "Шаблоны кода", os.path.relpath(TEMPLATES, FBD), "Реальные .tpl из Codegen/Templates."),
        ("widgets", "Виджеты HMI", os.path.relpath(WIDGETS, HMI), "Master-каталог Standards/widgets программы HMI."),
        ("boards", "Платы", os.path.relpath(os.path.join(FBD, "Standards", "Boards"), FBD), "Платы и цели из FBD."),
        ("panel_templates", "Шаблоны панели", os.path.relpath(os.path.join(FBD, "Standards", "panel_templates"), FBD), "Шаблоны панели FBD."),
        ("targets", "Цели сборки", os.path.relpath(os.path.join(FBD, "Standards", "Targets"), FBD), "Цели сборки FBD."),
        ("i18n", "Переводы", os.path.relpath(I18N_DIR, FBD), "Файлы языков паспортов."),
    ]
    parts = []
    for pid, title, folder, purpose in parts_spec:
        root = HMI if pid == "widgets" else FBD
        count = count_files(os.path.join(root, folder))
        parts.append({"id": pid, "title": title, "count": count, "purpose": t(purpose)})
    total = sum(part["count"] for part in parts)
    return {
        "meta": {
            **meta("standards", t("Стандарты", "Standards", "标准"),
                   t("Состав живых каталогов FBD и HMI. Это файлы стандартов, а не копии Атласа.",
                     "The live FBD and HMI catalogue contents. These are standard files, not Atlas copies.",
                     "FBD 与 HMI 实时目录的组成，是标准文件而不是图集副本。"),
                   "SiaPLC-FBD-Mini/Standards + SiaPLC-HMI-Mini/Standards", program="SiaPLC-FBD-Mini", version=FBD_VERSION,
                   extra={"source_exists": os.path.isdir(os.path.join(FBD, "Standards")) and os.path.isdir(os.path.join(HMI, "Standards"))}),
            "version": f"FBD {FBD_VERSION} · HMI {HMI_VERSION}",
            "count": total,
        },
        "kind": "standards",
        "numbered": {"items": []},
        "parts": parts,
    }


def build_help():
    doc = load_json(HELP)
    chapters = []
    copied = []
    problem_languages = []
    target_dir = os.path.join(IMAGES, "help")
    if os.path.isdir(target_dir):
        for name in os.listdir(target_dir):
            full = os.path.join(target_dir, name)
            if os.path.isfile(full):
                os.remove(full)
    os.makedirs(target_dir, exist_ok=True)

    # Руководство Atlas — единый трёхъязычный источник о связке двух программ.
    # Тексты обязаны быть на RU/EN/ZH; нельзя тихо отдать пустой перевод.
    def text_map(value, where):
        if isinstance(value, str):
            return {"ru": value, "en": value, "zh": value}
        out = {}
        for code in ("ru", "en", "zh"):
            item = value.get(code) if isinstance(value, dict) else None
            if not isinstance(item, str) or not item.strip():
                problem_languages.append(where + ":" + code)
                item = value.get("ru", "") if isinstance(value, dict) and isinstance(value.get("ru"), str) else ""
            out[code] = item
        return out

    def lines_map(value, where):
        if isinstance(value, list):
            return {code: [str(line) for line in value if str(line).strip()] for code in ("ru", "en", "zh")}
        out = {}
        for code in ("ru", "en", "zh"):
            lines = value.get(code) if isinstance(value, dict) else None
            if not isinstance(lines, list) or not [line for line in lines if str(line).strip()]:
                problem_languages.append(where + ".text:" + code)
                lines = value.get("ru", []) if isinstance(value, dict) and isinstance(value.get("ru"), list) else []
            out[code] = [str(line) for line in lines if str(line).strip()]
        return out

    def walk(node, parent=None, depth=0):
        cid = str(node.get("id") or "").strip()
        if not cid:
            problem("Руководство: узел без id")
            return
        title = text_map(node.get("title") or cid, cid + ".title")
        text = lines_map(node.get("text") or [], cid)
        figures = []
        # Показываем только реально существующий файл. Пустых пунктирных рамок в руководстве нет.
        for figure in node.get("figures") or []:
            raw = str(figure.get("image") or "").replace("\\", "/")
            name = os.path.basename(raw)
            src = os.path.join(HELP_IMAGES, name)
            if not name or not name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")) or not os.path.isfile(src):
                continue
            shutil.copyfile(src, os.path.join(target_dir, name))
            copied.append((src, PROJECT))
            figures.append({"image": "images/help/" + name,
                            "caption": text_map(figure.get("caption") or "", cid + ".figure.caption")})
        chapters.append({"id": cid, "title": title, "text": text, "figures": figures,
                         "parent": parent or "", "depth": depth})
        for child in node.get("children") or []:
            walk(child, cid, depth + 1)

    for section in doc.get("sections") or []:
        walk(section)
    if problem_languages:
        problem("Руководство: отсутствуют тексты языков: " + ", ".join(problem_languages[:20]) +
                (" …" if len(problem_languages) > 20 else ""))
    fallback = {"ru": "рабочее место инженера", "en": "engineer workstation", "zh": "工程师工作站"}
    hmi_role = {"ru": "экран оператора", "en": "operator screen", "zh": "操作员画面"}
    help_meta = meta("help", text_map(doc.get("title") or "Руководство SiaPLC", "meta.title"),
                     text_map(doc.get("subtitle") or "Две программы — один проект: FBD и HMI.", "meta.subtitle"),
                     "content/help.json", program="SiaPLC-Atlas", version=ATLAS_VERSION,
                     files=[(HELP, PROJECT)] + copied)
    help_meta.update({
        "count": len([chapter for chapter in chapters if chapter["depth"] == 0]),
        "chapters": len(chapters),
        "version": doc.get("version", ""),
        "manual_version": doc.get("version", ""),
        "manual_updated": doc.get("updated", ""),
        "source_programs": [
            {"program": "SiaPLC-FBD-Mini", "version": FBD_VERSION, "role": fallback},
            {"program": "SiaPLC-HMI-Mini", "version": HMI_VERSION, "role": hmi_role},
        ],
        "languages": ["ru", "en", "zh"],
        "translation_complete": not problem_languages,
        "freshness": "snapshot",
        "built_at": BUILT_AT,
    })
    return {"meta": help_meta, "kind": "help", "chapters": chapters}


def build_showcase():
    by_lang = {}
    manifests = []
    for code in ["ru", "en", "zh"]:
        path = os.path.join(SHOWCASE, "program." + code + ".json")
        if not os.path.isfile(path):
            problem("Atlas showcase: нет " + rel(path, PROJECT), warning=True)
            continue
        try:
            doc = load_json(path)
        except (ValueError, OSError) as error:
            problem("Atlas showcase: битый " + rel(path, PROJECT) + ": " + str(error))
            continue
        manifests.append((path, PROJECT))
        images = []
        for theme in doc.get("themes") or []:
            tid = str(theme.get("id") or "")
            if not tid:
                continue
            images.append({
                "id": tid, "title": theme.get("title") or tid,
                "preview": _showcase_image(theme.get("preview"), PROJECT),
                "screen": _showcase_image(theme.get("screen"), PROJECT),
            })
        by_lang[code] = {"title": doc.get("title") or "", "summary": doc.get("summary") or "",
                         "app_version": doc.get("app_version") or "",
                         "captured_at": doc.get("captured_at") or "",
                         "description": doc.get("description") or [], "features": doc.get("features") or [],
                         "themes": images}
    return {
        "schema": "sia.showcase/1",
        "source_program": "SiaPLC-Atlas",
        "source_version": ATLAS_VERSION,
        "source_path": "showcase",
        "source_exists": os.path.isdir(SHOWCASE),
        "source_files": len(manifests),
        "source_fingerprint": fingerprint(manifests),
        "observed_at": datetime.fromtimestamp(max([os.path.getmtime(p) for p, _ in manifests], default=0)).astimezone().isoformat(timespec="seconds") if manifests else "",
        "by_lang": by_lang,
    }


def _showcase_image(name, root):
    if not name or "/" in name or "\\" in name or ".." in name:
        return {"exists": False, "name": "", "url": ""}
    path = os.path.join(SHOWCASE, name)
    if not os.path.isfile(path):
        return {"exists": False, "name": name, "url": ""}
    # Байт-в-байт копия канонического файла витрины: нужна для уже запущенной
    # прошлой версии сервера, которая ещё не знает маршрута /showcase/.
    target_dir = os.path.join(IMAGES, "showcase")
    os.makedirs(target_dir, exist_ok=True)
    shutil.copyfile(path, os.path.join(target_dir, name))
    return {"exists": True, "name": name, "url": "images/showcase/" + name,
            "source_url": "showcase/" + name, "sha256": sha256_of(path),
            "bytes": os.path.getsize(path), "source_mtime": mtime_of(path)}


# ── Примеры схем: канонический каталог FBD ─────────────────────────────

def collect_block_ids(value):
    ids = []
    if isinstance(value, dict):
        blocks = value.get("blocks")
        if isinstance(blocks, list):
            for block in blocks:
                if isinstance(block, str):
                    ids.append(block)
                elif isinstance(block, dict):
                    passport = block.get("passport")
                    if isinstance(passport, str) and passport.strip():
                        ids.append(passport.strip())
                    elif isinstance(passport, dict):
                        pid = passport.get("id") or passport.get("passportId") or passport.get("type")
                        if isinstance(pid, str) and pid.strip():
                            ids.append(pid.strip())
                    elif isinstance(block.get("passportId"), str):
                        ids.append(block["passportId"].strip())
        for key in ("scheme", "project", "diagram", "canvas"):
            child = value.get(key)
            if isinstance(child, dict):
                ids.extend(collect_block_ids(child))
    return list(dict.fromkeys(ids))


def build_examples(blocks_doc):
    known = {}
    for group in blocks_doc.get("groups") or []:
        for item in group.get("items") or []:
            known[item["id"]] = item
    for item in blocks_doc.get("visuals") or []:
        known[item["id"]] = item
    items = []
    source_files = []
    if not os.path.isdir(EXAMPLES):
        DIAG["warnings"].append("Atlas examples: каталог Projects/SiaPlc-STANDART-Projects/examples ещё отсутствует")
        return {"meta": {"id": "examples", "title": t("Примеры схем", "Examples", "示例"),
                         "desc": t("Канонический каталог примеров FBD пока не найден.",
                                   "The canonical FBD examples catalogue is not present yet.",
                                   "尚未找到 FBD 标准示例目录。"),
                         "built_at": BUILT_AT, "updated_at": "", "freshness": "snapshot",
                         "source_path": "Projects/SiaPlc-STANDART-Projects/examples",
                         "source_program": "SiaPLC-Atlas", "source_version": ATLAS_VERSION,
                         "source_exists": False, "count": 0, "status": "not_present"}, "kind": "examples",
                "items": []}, known, []
    for slug in sorted(os.listdir(EXAMPLES)):
        folder = os.path.join(EXAMPLES, slug)
        if not os.path.isdir(folder):
            continue
        example_path = os.path.join(folder, "example.json")
        scheme_path = os.path.join(folder, "project", "scheme.json")
        settings_path = os.path.join(folder, "project", "settings.json")
        if not os.path.isfile(example_path) or not os.path.isfile(scheme_path):
            problem(f"Atlas examples: {slug}: нет example.json или project/scheme.json")
            continue
        try:
            ex = load_json(example_path)
            scheme = load_json(scheme_path)
            settings = load_json(settings_path) if os.path.isfile(settings_path) else None
        except (ValueError, OSError) as error:
            problem(f"Atlas examples: битый {slug}: {error}")
            continue
        if ex.get("publication") != "published":
            DIAG["warnings"].append(f"Atlas examples: {slug} не published — не включён")
            continue
        block_ids = collect_block_ids(scheme)
        if not block_ids:
            problem(f"Atlas examples: {slug}: в scheme.json не найдены blocks[].passport")
        unknown = [bid for bid in block_ids if bid not in known and bid not in VISUAL_ONLY]
        if unknown:
            DIAG["warnings"].append(f"Atlas examples: {slug}: неизвестные passport id: {', '.join(unknown)}")
        files = [(example_path, PROJECT), (scheme_path, PROJECT)]
        if settings_path and os.path.isfile(settings_path):
            files.append((settings_path, PROJECT))
        # Новый контракт: example.json -> screenshots[0].src = "media/scheme.png".
        # Разрешаем только относительный безопасный PNG под media/ папки примера.
        declared = ex.get("screenshots")
        screenshot_src = ""
        screenshot_parts = []
        screenshot_problem = ""
        legacy_screenshot = False
        declared_src = ""
        if isinstance(declared, list) and declared:
            first = declared[0] if isinstance(declared[0], dict) else {}
            declared_src = str(first.get("src") or "").strip().replace("\\", "/")
            if declared_src:
                parts = declared_src.split("/")
                if (declared_src.startswith("/") or ".." in parts or "." in parts or "" in parts
                        or parts[0] != "media" or not declared_src.lower().endswith(".png")):
                    screenshot_problem = "screenshots[0].src должен быть относительным media/...png"
                else:
                    screenshot_src = declared_src
                    screenshot_parts = parts
        elif declared not in (None, []):
            screenshot_problem = "screenshots должен быть массивом"

        # Поддерживаем старый вариант: файл screenshots/media/scheme.png без нового поля.
        if not screenshot_src and not screenshot_problem:
            legacy_path = os.path.join(folder, "screenshots", "media", "scheme.png")
            if os.path.isfile(legacy_path):
                screenshot_src = "screenshots/media/scheme.png"
                screenshot_parts = screenshot_src.split("/")
                legacy_screenshot = True

        if screenshot_problem:
            screenshot = {"exists": False, "url": "", "source_path": "", "declared_src": declared_src, "reason": screenshot_problem}
            DIAG["warnings"].append(f"Atlas examples: {slug}: {screenshot_problem}")
        elif not screenshot_src:
            screenshot = {"exists": False, "url": "", "source_path": "",
                          "reason": "screenshots[] отсутствует или пуст; старый screenshots/media/scheme.png тоже не найден"}
        else:
            example_root = os.path.abspath(folder)
            screenshot_path = os.path.abspath(os.path.join(example_root, *screenshot_parts))
            screenshot_source = f"Projects/SiaPlc-STANDART-Projects/examples/{slug}/{screenshot_src}"
            if not screenshot_path.startswith(example_root + os.sep):
                screenshot = {"exists": False, "url": "", "source_path": screenshot_source,
                              "reason": "путь скриншота выходит за папку примера"}
                DIAG["warnings"].append(f"Atlas examples: {slug}: путь скриншота выходит за папку примера")
            elif not os.path.isfile(screenshot_path):
                screenshot = {"exists": False, "url": "", "source_path": screenshot_source,
                              "reason": screenshot_src + " отсутствует"}
                DIAG["warnings"].append(f"Atlas examples: {slug}: заявленный {screenshot_src} отсутствует")
            else:
                screen_info, screen_error = inspect_png(screenshot_path)
                if screen_info is None:
                    screenshot = {"exists": False, "url": "", "source_path": screenshot_source,
                                  "reason": screenshot_src + " не открывается: " + screen_error}
                    problem(f"Atlas examples: {slug}: {screenshot_src} не открывается: {screen_error}")
                else:
                    files.append((screenshot_path, PROJECT))
                    screen_sha = sha256_of(screenshot_path)
                    safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", slug).strip("._") or "example"
                    target = os.path.join(IMAGES, "examples", safe_slug, *screenshot_parts)
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    shutil.copyfile(screenshot_path, target)
                    screenshot = {
                        "exists": True,
                        "url": f"images/examples/{safe_slug}/{screenshot_src}?v={screen_sha[:12]}",
                        "source_path": screenshot_source,
                        "declared_src": declared_src,
                        "legacy": legacy_screenshot,
                        "sha256": screen_sha, "bytes": os.path.getsize(screenshot_path),
                        "width": screen_info["width"], "height": screen_info["height"],
                        "mtime": mtime_of(screenshot_path), "captured_at": mtime_of(screenshot_path),
                    }
        source_files.extend(files)
        blocks_count = len(block_ids)
        examples_item = {
            "schema": ex.get("schema") or "",
            "id": str(ex.get("id") or ""),
            "slug": str(ex.get("slug") or slug),
            "contentVersion": str(ex.get("contentVersion") or ""),
            "title": ex.get("title") or {"ru": slug, "en": slug, "zh": slug},
            "summary": ex.get("summary") or {"ru": "", "en": "", "zh": ""},
            "learn": ex.get("learn") or {},
            "difficulty": ex.get("difficulty") or "",
            "relatedBlocks": ex.get("relatedBlocks") or [],
            "publication": ex.get("publication") or "",
            "blocks_count": blocks_count,
            "screenshot": screenshot,
            "blocks": [{"id": bid, "name": known[bid]["name"] if bid in known else VISUAL_ONLY.get(bid, {"ru": bid, "en": bid, "zh": bid}),
                        "known": bid in known, "passport_exists": bid in known,
                        "visual_only": bool((known.get(bid) or {}).get("visual_only", False)) or (bid in VISUAL_ONLY and bid not in known)} for bid in block_ids],
            "unresolved_blocks": unknown,
            "blocks_source": "project/scheme.json blocks[].passport",
            "source_path": "Projects/SiaPlc-STANDART-Projects/examples/" + slug + "/example.json",
            "source_exists": True,
            "source_files": [rel(path, PROJECT) for path, _ in files],
            "source_sha256": {"example.json": sha256_of(example_path), "project/scheme.json": sha256_of(scheme_path)},
            "source_mtime": max(mtime_of(path) for path, _ in files),
            "source_program": "SiaPLC-Atlas",
            "source_version": ATLAS_VERSION,
            "learn_kind": type(ex.get("learn")).__name__,
        }
        if settings is not None:
            examples_item["source_sha256"]["project/settings.json"] = sha256_of(settings_path)
            examples_item["has_settings"] = True
        items.append(examples_item)

    by_block = defaultdict(list)
    for ex in items:
        for block in ex["blocks"]:
            if block["id"] in known:
                by_block[block["id"]].append({"slug": ex["slug"], "title": ex["title"],
                                              "difficulty": ex["difficulty"], "summary": ex["summary"],
                                              "blocks_count": ex["blocks_count"],
                                              "screenshot": ex["screenshot"]})
    for bid, links in by_block.items():
        known[bid]["examples"] = links
    latest_example_mtime = max([os.path.getmtime(path) for path, _ in source_files], default=0)
    meta_doc = {
        "id": "examples", "title": t("Примеры схем", "Examples", "示例"),
        "desc": t("Опубликованные канонические примеры FBD. Связи с блоками взяты из blocks[].passport в scheme.json.",
                  "Published canonical FBD examples. Block links come from blocks[].passport in scheme.json.",
                  "已发布的 FBD 标准示例。模块链接来自 scheme.json 的 blocks[].passport。"),
        "built_at": BUILT_AT,
        "updated_at": datetime.fromtimestamp(latest_example_mtime).astimezone().isoformat(timespec="seconds") if latest_example_mtime else "",
        "source_path": "Projects/SiaPlc-STANDART-Projects/examples",
        "source_program": "SiaPLC-Atlas", "source_version": ATLAS_VERSION, "source_exists": True,
        "source_files": len(source_files), "source_fingerprint": fingerprint(source_files) if source_files else "",
        "freshness": "snapshot", "count": len(items), "block_ids_with_examples": len(by_block),
        "unresolved_block_links": sum(len(ex["unresolved_blocks"]) for ex in items),
    }
    return {"meta": meta_doc, "kind": "examples", "items": items}, known, source_files


def build_user_examples(blocks_doc):
    """Отобранные проекты из Projects/<пользователь>/<проект>.

    Схема и settings.json читаются из живой папки пользователя. Кураторский
    content/user-examples.json задаёт только текст, автора и точный скриншот.
    User_DEMO здесь запрещён: хорошие работы должны лежать у реального
    пользователя. Компиляция проверяется отдельно в FBD; здесь фиксируется
    заявленный результат и хеши исходных файлов.
    """
    known = {}
    for group in blocks_doc.get("groups") or []:
        for item in group.get("items") or []:
            known[item["id"]] = item
    for item in blocks_doc.get("visuals") or []:
        known[item["id"]] = item
    if not os.path.isfile(USER_EXAMPLES_SOURCE):
        problem("User examples: нет content/user-examples.json")
        return {"meta": {"id": "user-examples", "title": t("Примеры пользователей", "User examples", "用户示例"),
                         "desc": t("Кураторские примеры пользователей.", "Curated user examples.", "精选用户示例。"),
                         "built_at": BUILT_AT, "freshness": "snapshot", "count": 0}, "kind": "user-examples", "items": []}, []
    try:
        source = load_json(USER_EXAMPLES_SOURCE)
    except (ValueError, OSError) as error:
        problem(f"User examples: битый content/user-examples.json: {error}")
        return {"meta": {"id": "user-examples", "title": t("Примеры пользователей", "User examples", "用户示例"),
                         "desc": t("Кураторские примеры пользователей.", "Curated user examples.", "精选用户示例。"),
                         "built_at": BUILT_AT, "freshness": "snapshot", "count": 0}, "kind": "user-examples", "items": []}, []
    projects_dir = os.path.join(FBD, "Projects")
    items = []
    source_files = []
    seen = set()
    for entry in source.get("items") or []:
        slug = str(entry.get("slug") or "").strip()
        user = str(entry.get("user") or "").strip()
        project = str(entry.get("project") or "").strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug) or slug in seen:
            problem(f"User examples: недопустимый или повторный slug: {slug!r}")
            continue
        seen.add(slug)
        if (not user or not project or user == "User_DEMO" or any(x in user for x in ("/", "\\", ".."))
                or any(x in project for x in ("/", "\\", ".."))):
            problem(f"User examples: {slug}: автор или проект недопустимы (User_DEMO запрещён)")
            continue
        folder = os.path.join(projects_dir, user, project)
        scheme_path = os.path.join(folder, "scheme.json")
        settings_path = os.path.join(folder, "settings.json")
        panel_path = os.path.join(folder, "panel.json")
        if not os.path.isfile(scheme_path):
            problem(f"User examples: {slug}: нет {rel(scheme_path, FBD)}")
            continue
        try:
            scheme = load_json(scheme_path)
            settings = load_json(settings_path) if os.path.isfile(settings_path) else None
        except (ValueError, OSError) as error:
            problem(f"User examples: {slug}: битый исходник: {error}")
            continue
        block_ids = collect_block_ids(scheme)
        if not block_ids:
            problem(f"User examples: {slug}: в схеме нет blocks[].passport")
            continue
        unknown = [bid for bid in block_ids if bid not in known and bid not in VISUAL_ONLY]
        if unknown:
            DIAG["warnings"].append(f"User examples: {slug}: неизвестные passport id: {', '.join(unknown)}")
        shot_rel = str(entry.get("screenshot") or "").replace("\\", "/").strip()
        shot_parts = shot_rel.split("/") if shot_rel else []
        if (not shot_rel or shot_rel.startswith("/") or ".." in shot_parts or "." in shot_parts or "" in shot_parts
                or not shot_rel.lower().endswith(".png")):
            problem(f"User examples: {slug}: screenshot должен быть относительным путём к PNG внутри проекта")
            continue
        shot_path = os.path.abspath(os.path.join(folder, *shot_parts))
        if not shot_path.startswith(os.path.abspath(folder) + os.sep) or not os.path.isfile(shot_path):
            problem(f"User examples: {slug}: скриншот не найден внутри проекта: {shot_rel}")
            continue
        screen_info, screen_error = inspect_png(shot_path)
        if screen_info is None:
            problem(f"User examples: {slug}: скриншот не открывается: {screen_error}")
            continue
        files = [(scheme_path, FBD)]
        if settings is not None:
            files.append((settings_path, FBD))
        if os.path.isfile(panel_path):
            files.append((panel_path, FBD))
        files.append((shot_path, FBD))
        source_files.extend(files)
        target = os.path.join(IMAGES, "user-examples", slug, "media", "scheme.png")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(shot_path, target)
        screen_sha = sha256_of(shot_path)
        screenshot = {
            "exists": True,
            "url": f"images/user-examples/{slug}/media/scheme.png?v={screen_sha[:12]}",
            "source_path": rel(shot_path, FBD),
            "sha256": screen_sha, "bytes": os.path.getsize(shot_path),
            "width": screen_info["width"], "height": screen_info["height"],
            "mtime": mtime_of(shot_path),
        }
        item = {
            "schema": "siaplc/atlas/user-example/1",
            "id": slug,
            "slug": slug,
            "contentVersion": "1.0.0",
            "title": entry.get("title") or {"ru": slug, "en": slug, "zh": slug},
            "summary": entry.get("summary") or {"ru": "", "en": "", "zh": ""},
            "learn": entry.get("learn") or {},
            "difficulty": entry.get("difficulty") or "practice",
            "relatedBlocks": block_ids,
            "publication": "user",
            "author": user,
            "project": project,
            "blocks_count": len(block_ids),
            "screenshot": screenshot,
            "blocks": [{"id": bid, "name": known[bid]["name"] if bid in known else VISUAL_ONLY.get(bid, {"ru": bid, "en": bid, "zh": bid}),
                        "known": bid in known, "passport_exists": bid in known,
                        "visual_only": bool((known.get(bid) or {}).get("visual_only", False)) or (bid in VISUAL_ONLY and bid not in known)}
                       for bid in block_ids],
            "unresolved_blocks": unknown,
            "blocks_source": "project/scheme.json blocks[].passport",
            "source_path": rel(scheme_path, FBD),
            "source_exists": True,
            "source_files": [rel(path, FBD) for path, _ in files],
            "source_sha256": {rel(path, FBD): sha256_of(path) for path, _ in files},
            "source_mtime": max(mtime_of(path) for path, _ in files),
            "source_program": "SiaPLC-FBD-Mini",
            "source_version": FBD_VERSION,
            "has_settings": settings is not None,
            "has_panel": os.path.isfile(panel_path),
            "verification": entry.get("verification") or {},
            "learn_kind": type(entry.get("learn")).__name__,
        }
        items.append(item)
    latest = max([os.path.getmtime(path) for path, _ in source_files], default=0)
    meta_doc = {
        "id": "user-examples",
        "title": t("Примеры пользователей", "User examples", "用户示例"),
        "desc": t("Отобранные работы пользователей SiaPLC-FBD-Mini. Схема и скриншот взяты из папки пользователя; указано, что именно проверено.",
                  "Curated works by SiaPLC-FBD-Mini users. Scheme and screenshot come from the user's folder; the verification scope is stated explicitly.",
                  "精选的 SiaPLC-FBD-Mini 用户作品。电路图和截图取自用户文件夹，并明确说明验证范围。"),
        "built_at": BUILT_AT,
        "updated_at": datetime.fromtimestamp(latest).astimezone().isoformat(timespec="seconds") if latest else "",
        "source_path": "SiaPLC-FBD-Mini/Projects",
        "source_program": "SiaPLC-FBD-Mini", "source_version": FBD_VERSION, "source_exists": True,
        "source_files": len(source_files), "source_fingerprint": fingerprint(source_files) if source_files else "",
        "freshness": "snapshot", "count": len(items),
        "authors": sorted({item["author"] for item in items}),
        "unresolved_block_links": sum(len(ex["unresolved_blocks"]) for ex in items),
        "excluded": ["User_DEMO: служебный каталог не включается в публичную витрину"],
    }
    return {"meta": meta_doc, "kind": "user-examples", "items": items}, source_files


# ── Навигация, главная, версия ────────────────────────────────────────────

def build_sections(counts):
    return {
        "meta": {"id": "sections", "title": t("Разделы атласа", "Atlas sections", "图集栏目"),
                 "desc": t("Единая навигация по атласу.", "Single navigation across the atlas.", "图集统一导航。"),
                 "built_at": BUILT_AT, "freshness": "snapshot"},
        "kind": "sections",
        "sections": [
            {"id": "home", "path": "/", "count": 0, "title": t("Главная", "Home", "首页"), "desc": t("Что такое SiaPLC и с чего начать.", "What SiaPLC is and where to start.", "SiaPLC 是什么、从哪里开始。")},
            {"id": "standards", "path": "/standards", "count": counts.get("standards", 0), "title": t("Стандарты", "Standards", "标准"), "desc": t("Состав живых каталогов FBD и HMI.", "Live FBD and HMI catalogue contents.", "FBD 与 HMI 实时目录的组成。")},
            {"id": "libraries", "path": "/libraries", "count": counts.get("libraries", 0), "title": t("Библиотеки", "Libraries", "库"), "desc": t("Шаблоны кода и внешние библиотеки.", "Code templates and external libraries.", "代码模板与外部库。")},
            {"id": "blocks", "path": "/blocks", "count": counts.get("blocks", 0), "title": t("Блоки", "Blocks", "模块"), "desc": t("Карточки из живых паспортов FBD.", "Cards from live FBD passports.", "来自实时 FBD 护照的卡片。")},
            {"id": "visual", "path": "/visual", "count": counts.get("visual", 0), "title": t("Визуал", "Visual", "视觉"), "desc": t("Только для плаката: декоративные элементы схемы оборудования, не рабочие блоки.", "Poster only: decorative hardware-scheme elements, not functional blocks.", "仅用于海报：设备示意图的装饰元素，不是工作模块。")},
            {"id": "widgets", "path": "/widgets", "count": counts.get("widgets", 0), "title": t("Виджеты", "Widgets", "组件"), "desc": t("Живой каталог виджетов HMI.", "Live HMI widget catalogue.", "实时 HMI 组件目录。")},
            {"id": "examples", "path": "/examples", "count": counts.get("examples", 0), "title": t("Примеры", "Examples", "示例"), "desc": t("Проверенные схемы и связи с блоками.", "Validated schemes and block links.", "已验证电路图及模块关联。")},
            {"id": "user-examples", "path": "/user-examples", "count": counts.get("user-examples", 0), "title": t("Примеры Пользователей", "User Examples", "用户示例"), "desc": t("Отобранные проекты пользователей FBD: от учебного разреза часов до домофона и панели HMI.", "Curated FBD user projects: from an ordinary-block clock study to an intercom and an HMI panel.", "精选 FBD 用户项目：从普通模块时钟教学到门禁对讲和 HMI 面板。")},
            {"id": "help", "path": "/help", "count": counts.get("help", 0), "title": t("Руководство", "Manual", "手册"), "desc": t("Две программы — один проект: FBD и HMI, от первой схемы до панели и прошивки.", "Two programs, one project: FBD and HMI, from the first scheme to the panel and firmware.", "两个程序，一个项目：从第一张 FBD 电路图到 HMI 面板和固件。")},
        ],
     }


def build_visual_document(blocks):
    items = blocks.get("visuals") or []
    return {
        "meta": {
            "id": "visual",
            "title": t("Визуальные блоки — только для плаката", "Visual blocks — poster only", "视觉模块 — 仅用于海报"),
            "desc": t("Это не рабочие FBD-блоки. Декоративные элементы для плаката или схемы оборудования: не выполняют логику, не управляют железом, код не генерируется. На холсте просто пропускают сигнал для наглядности.",
                      "These are not functional FBD blocks. They are decorative elements for a hardware poster or illustrative scheme: they perform no logic, control no hardware and generate no code. On the canvas they only pass a signal through for visual clarity.",
                      "这些不是可工作的 FBD 模块，而是用于设备海报或示意图的装饰元素：不执行逻辑、不控制硬件、不生成代码；在画布上仅用于直观展示信号通过。"),
            "built_at": BUILT_AT,
            "updated_at": blocks["meta"].get("updated_at", ""),
            "source_path": "SiaPLC-FBD-Mini/Standards/Passports",
            "source_program": "SiaPLC-FBD-Mini",
            "source_version": FBD_VERSION,
            "source_exists": True,
            "freshness": "snapshot",
            "count": len(items),
            "visual_only": True,
            "blocks_total": blocks["meta"].get("blocks_total", 0),
            "blocks_functional": blocks["meta"].get("blocks_functional", 0),
            "blocks_visual": len(items),
        },
        "kind": "visual",
        "items": items,
    }


def build_home(sections, counts, examples_doc, showcase):
    doors = [
        {"section": "help", "title": t("Руководство пользователя", "User manual", "用户手册"),
         "text": t("Две программы — один проект: схема FBD, экран HMI, проверка на стенде, сборка и прошивка простыми словами.",
                   "Two programs, one project: FBD scheme, HMI screen, bench check, build and flashing in plain language.",
                   "两个程序，一个项目：用通俗语言讲解 FBD 电路图、HMI 画面、试验台检查、构建和烧录。")},
        {"section": "blocks", "title": t("Блоки", "Blocks", "模块"),
         "text": t("Карточки из живых паспортов FBD: порты, параметры, шаблон и примеры применения.",
                   "Cards from live FBD passports: ports, parameters, template and usage examples.",
                   "来自实时 FBD 护照的卡片：端口、参数、模板与应用示例。")},
        {"section": "visual", "title": t("Визуал — только для плаката", "Visual — poster only", "视觉 — 仅用于海报"),
         "text": t("Декоративные блоки для плаката и схемы оборудования. Не логика, не управление железом, код не генерируется.",
                   "Decorative blocks for a hardware poster or illustrative scheme. No logic, no hardware control, no generated code.",
                   "用于设备海报或示意图的装饰模块。不含逻辑、不控制硬件、不生成代码。")},
        {"section": "widgets", "title": t("Виджеты", "Widgets", "组件"),
         "text": t("Живой каталог HMI. Если канонического превью нет, карточка честно показывает заглушку.",
                   "Live HMI catalogue. Without a canonical preview the card shows an explicit placeholder.",
                   "实时 HMI 目录。没有标准预览时，卡片会明确显示占位图。")},
        {"section": "examples", "title": t("Примеры схем", "Examples", "示例"),
         "text": t("Опубликованные схемы FBD, связи «где применяется» и обратные ссылки на паспорта.",
                   "Published FBD schemes, usage links and backlinks to passports.",
                   "已发布的 FBD 电路图、用途关联和护照反向链接。")},
        {"section": "user-examples", "title": t("Примеры Пользователей", "User Examples", "用户示例"),
         "text": t("Проекты пользователей FBD из их рабочих папок: домофон, часы, MAX7219, CAN, панель HMI и учебный стенд.",
                   "FBD user projects from their working folders: intercom, clocks, MAX7219, CAN, an HMI panel and a study stand.",
                   "来自用户工作文件夹的 FBD 项目：门禁对讲、时钟、MAX7219、CAN、HMI 面板和教学展示。")},
        {"section": "libraries", "title": t("Библиотеки", "Libraries", "库"),
         "text": t("Шаблоны кода из Codegen/Templates и внешние библиотеки PlatformIO.",
                   "Code templates from Codegen/Templates and external PlatformIO libraries.",
                   "来自 Codegen/Templates 的代码模板与外部 PlatformIO 库。")},
        {"section": "standards", "title": t("Стандарты", "Standards", "标准"),
         "text": t("Состав живых каталогов стандартов FBD и HMI.",
                   "Contents of the live FBD and HMI standard catalogues.",
                   "实时 FBD 与 HMI 标准目录的组成。")},
    ]
    for door in doors:
        door["count"] = counts.get(door["section"], 0)
    steps = [
        {"n": 1, "title": t("Открыть холст", "Open the canvas", "打开画布"), "text": t("Запустить SiaPLC-FBD-Mini и создать проект.", "Start SiaPLC-FBD-Mini and create a project.", "启动 SiaPLC-FBD-Mini 并新建项目。"), "chapter": "canvas"},
        {"n": 2, "title": t("Поставить блок и кнопку", "Place a block and a button", "放置模块和按钮"), "text": t("Перетащить блок из палитры, соединить проводом, добавить кнопку.", "Drag a block from the palette, wire it, add a button.", "从面板拖入模块、连线并添加按钮。"), "chapter": "blocks"},
        {"n": 3, "title": t("Проверить на стенде", "Test on the bench", "在试验台上验证"), "text": t("Стендовый контур подставит виртуальные датчики и заблокирует силовой выход.", "The bench contour substitutes virtual sensors and blocks the power output.", "试验台回路会代入虚拟传感器并锁定功率输出。"), "chapter": "bench"},
        {"n": 4, "title": t("Прошить плату", "Flash the board", "烧录开发板"), "text": t("Собрать прошивку и записать её на ESP32 через PlatformIO.", "Build firmware and write it to ESP32 via PlatformIO.", "编译固件并通过 PlatformIO 写入 ESP32。"), "chapter": "flash"},
    ]
    return {
        "meta": {**meta("home", t("Главная", "Home", "首页"),
                        t("SiaPLC-Atlas: паспорта FBD, виджеты HMI, примеры и руководство.", "SiaPLC-Atlas: FBD passports, HMI widgets, examples and manual.", "SiaPLC-Atlas：FBD 护照、HMI 组件、示例和手册。"),
                        "showcase/program.ru.json", program="SiaPLC-Atlas", version=ATLAS_VERSION, files=[]),
                 "source_exists": os.path.isdir(SHOWCASE),
                 "blocks_total": counts.get("blocks_total", 0),
                 "blocks_functional": counts.get("blocks", 0),
                 "blocks_visual": counts.get("visual", 0)},
        "kind": "home",
        "intro": {
            "title": t("SiaPLC — это схема, панель и прошивка в одном окне", "SiaPLC is a scheme, panel and firmware in one window", "SiaPLC：电路图、面板与固件，一个窗口完成"),
            "lead": t("Атлас читает паспорта и шаблоны из установленного FBD, виджеты — из HMI. Это сборка-снимок: дата и версии источников видны в шапке; после изменения программ индекс нужно пересобрать.",
                      "The Atlas reads passports and templates from installed FBD and widgets from HMI. This is a snapshot build: source dates and versions are visible above; rebuild the index after programs change.",
                      "图集从已安装的 FBD 读取护照和模板，从 HMI 读取组件。这是快照构建：来源的日期和版本显示在上方；程序变更后需要重建索引。"),
            "points": [
                t("Блок — паспорт: что делает, какие входы и выходы, какие настройки.", "A block is a passport: what it does, its pins, its settings.", "模块就是护照：做什么、输入输出、参数。"),
                t("Пример показывает блок в настоящей схеме; связь строится по паспортам внутри scheme.json.", "An example shows the block in a real scheme; links come from passports in scheme.json.", "示例展示模块在真实电路图中的用法；链接来自 scheme.json 中的护照。"),
                t("Нет перевода или канонической картинки — это видно на карточке, запись не исчезает молча.", "A missing translation or canonical picture is visible on the card; an entry is never dropped silently.", "缺少翻译或标准图片时会在卡片上标明，不会悄悄丢弃条目。"),
            ],
        },
        "doors": doors,
        "route": {"title": t("С чего начать за пять минут", "Where to start in five minutes", "五分钟上手"), "steps": steps},
        "showcase": showcase,
    }


def build_examples_text_export(examples):
    """Компактный JSON только с текстами примеров. Ни путей к картинкам, ни URL, ни screenshot-полей."""
    items = []
    for ex in examples.get("items") or []:
        blocks = []
        for block in ex.get("blocks") or []:
            blocks.append({
                "id": block.get("id", ""),
                "name": block.get("name") or {},
                "passport_exists": bool(block.get("passport_exists")),
            })
        items.append({
            "id": ex.get("id", ""),
            "slug": ex.get("slug", ""),
            "contentVersion": ex.get("contentVersion", ""),
            "title": ex.get("title") or {},
            "summary": ex.get("summary") or {},
            "learn": ex.get("learn") or {},
            "difficulty": ex.get("difficulty", ""),
            "relatedBlocks": ex.get("relatedBlocks") or [],
            "blocks": blocks,
            "blocks_count": ex.get("blocks_count", len(blocks)),
            "publication": ex.get("publication", ""),
        })
    difficulties = {}
    for item in items:
        key = item["difficulty"] or "unknown"
        difficulties[key] = difficulties.get(key, 0) + 1
    return {
        "schema": "siaplc/atlas/examples-text/1",
        "description": "Тексты опубликованных примеров SiaPLC-Atlas для анализа. Без изображений, скриншотов и медиа-URL.",
        "built_at": examples.get("meta", {}).get("built_at", ""),
        "source_program": examples.get("meta", {}).get("source_program", ""),
        "source_version": examples.get("meta", {}).get("source_version", ""),
        "count": len(items),
        "difficulties": difficulties,
        "examples": items,
    }


def main():
    if "--dry-run" in sys.argv:
        print("--dry-run: файлы не пишу")
        return 0

    for folder in [FBD, HMI]:
        if not os.path.isdir(folder):
            print("НЕТ ИСТОЧНИКА: " + folder)
            return 2

    os.makedirs(DATA, exist_ok=True)
    os.makedirs(IMAGES, exist_ok=True)
    # Убираем старые скопированные снимки блоков/виджетов, оставляя каталог help
    # (build_help перезапишет его из живого RELEASE FBD).
    for name in os.listdir(IMAGES):
        path = os.path.join(IMAGES, name)
        if name == "help":
            continue
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)

    blocks, _passports = build_blocks()
    libraries = build_libraries(blocks)
    widgets = build_widgets()
    standards = build_standards()
    help_doc = build_help()
    examples, _known, _example_files = build_examples(blocks)
    user_examples, _user_example_files = build_user_examples(blocks)
    visual = build_visual_document(blocks)
    showcase = build_showcase()

    counts = {
        "blocks": blocks["meta"]["count"],
        "visual": visual["meta"]["count"],
        "blocks_total": blocks["meta"].get("blocks_total", blocks["meta"]["count"]),
        "help": help_doc["meta"]["count"],
        "widgets": widgets["meta"]["count"],
        "libraries": libraries["meta"]["count"],
        "standards": standards["meta"]["count"],
        "examples": examples["meta"]["count"],
        "user-examples": user_examples["meta"]["count"],
    }
    sections = build_sections(counts)
    sections["languages"] = I18N["languages"]
    sections["default_language"] = I18N["default"]
    home = build_home(sections, counts, examples, showcase)

    block_items = [item for group in blocks.get("groups") or [] for item in group.get("items") or []]
    visual_items = blocks.get("visuals") or []
    widget_items = widgets.get("items") or []
    # ── Контроль примеров: сколько проверенных схем использует каждый блок и виджет ──
    # Для FBD-блока источник — его связи examples[] из опубликованного каталога.
    # HMI-виджет не является FBD-блоком: считаем только явные связи passport.widget →
    # блоки, которые реально стоят в опубликованных scheme.json. Ноль — честный ноль.
    for item in block_items:
        links = item.get("examples") or []
        item["examples_count"] = len(links)
        item["example_slugs"] = sorted({str(ex.get("slug") or "") for ex in links if ex.get("slug")})
    widget_usage = {}
    for item in block_items:
        widget_id = str(item.get("widget") or "").strip()
        if not widget_id:
            continue
        bucket = widget_usage.setdefault(widget_id, {"slugs": set(), "blocks": set()})
        bucket["slugs"].update(str(ex.get("slug") or "") for ex in (item.get("examples") or []) if ex.get("slug"))
        if item.get("examples"):
            bucket["blocks"].add(item["id"])
    for widget in widget_items:
        bucket = widget_usage.get(widget.get("id"), {"slugs": set(), "blocks": set()})
        widget["examples_count"] = len(bucket["slugs"])
        widget["example_slugs"] = sorted(bucket["slugs"])
        widget["example_source_blocks"] = sorted(bucket["blocks"])
    blocks["meta"]["with_examples"] = sum(1 for item in block_items if item["examples_count"] > 0)
    blocks["meta"]["without_examples"] = sum(1 for item in block_items if item["examples_count"] == 0)
    blocks["meta"]["example_links"] = sum(item["examples_count"] for item in block_items)
    widgets["meta"]["with_examples"] = sum(1 for item in widget_items if item["examples_count"] > 0)
    widgets["meta"]["without_examples"] = sum(1 for item in widget_items if item["examples_count"] == 0)
    widgets["meta"]["example_usage_rule"] = ("examples_count = число опубликованных примеров, где blocks[].id содержит FBD-блок, "
                                               "в passport.json которого widget равен id этого HMI-виджета")
    # Both lists are real FBD blocks. "Блоки" is the functional working set, "Визуал" is the
    # poster-only set; image completeness is counted over their sum (196), not over only one tab.
    all_block_items = block_items + visual_items
    image_ready_blocks = sum(1 for item in all_block_items if item.get("image_status") == "ready")
    image_ready_functional = sum(1 for item in block_items if item.get("image_status") == "ready")
    image_ready_visual = sum(1 for item in visual_items if item.get("image_status") == "ready")
    image_ready_widgets = sum(1 for item in widget_items if item.get("image_status") == "ready")
    missing_blocks = [item["id"] for item in all_block_items if item.get("image_status") != "ready"]
    missing_widgets = [item["id"] for item in widget_items if item.get("image_status") != "ready"]
    hash_ids = defaultdict(list)
    for item in all_block_items + widget_items:
        if item.get("image_status") == "ready" and item.get("image_sha256"):
            hash_ids[item["image_sha256"]].append(item["id"])
    duplicate_images = [{"sha256": sha, "ids": ids} for sha, ids in hash_ids.items() if len(ids) > 1]
    for duplicate in duplicate_images:
        DIAG["warnings"].append("одинаковый PNG у разных id: " + ", ".join(duplicate["ids"]))
    images_summary = {
        "blocks_ready": image_ready_blocks, "blocks_total": len(all_block_items),
        "blocks_functional_ready": image_ready_functional, "blocks_visual_ready": image_ready_visual,
        "widgets_ready": image_ready_widgets, "widgets_total": len(widget_items),
        "missing_blocks": missing_blocks, "missing_widgets": missing_widgets,
        "missing_images": ["block:" + item for item in missing_blocks] + ["widget:" + item for item in missing_widgets],
        "duplicate_images": duplicate_images,
    }

    diagnostics = {
        "schema": "siaplc/atlas/diagnostics/1", "built_at": BUILT_AT,
        "sources": {
            "SiaPLC-FBD-Mini": {"version": FBD_VERSION, "version_source": FBD_VERSION_REL, "root": "RELEASE/SiaPLC-FBD-Mini", "passports": blocks["meta"].get("blocks_total", blocks["meta"]["count"]), "functional": blocks["meta"].get("blocks_functional", 0), "visual": blocks["meta"].get("blocks_visual", 0), "templates": libraries["meta"]["templates"]},
            "SiaPLC-HMI-Mini": {"version": HMI_VERSION, "version_source": HMI_VERSION_REL, "root": "RELEASE/SiaPLC-HMI-Mini", "widgets": widgets["meta"]["count"]},
        },
        "counts": counts,
        "blocks_total": blocks["meta"].get("blocks_total", 0),
        "blocks_functional": blocks["meta"].get("blocks_functional", 0),
        "blocks_visual": blocks["meta"].get("blocks_visual", 0),
        "translation_fallback_blocks": blocks["meta"]["passports_translation_fallback"],
        "template_missing_blocks": blocks["meta"]["passports_template_missing"],
        "passports_without_codegen_template": blocks["meta"]["passports_without_template"],
        "example_block_links": examples["meta"].get("block_ids_with_examples", 0),
        "example_unresolved_links": examples["meta"].get("unresolved_block_links", 0),
        "images": images_summary,
        "errors": DIAG["errors"], "warnings": DIAG["warnings"],
    }

    documents = {"sections": sections, "home": home, "blocks": blocks, "visual": visual, "help": help_doc,
                 "widgets": widgets, "standards": standards, "libraries": libraries,
                 "examples": examples, "user-examples": user_examples, "diagnostics": diagnostics}
    for name, document in documents.items():
        path = os.path.join(DATA, name + ".json")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(document, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"  {name}.json — {os.path.getsize(path) // 1024} КБ")

    exports_dir = os.path.join(ATLAS, "exports")
    os.makedirs(exports_dir, exist_ok=True)
    export_path = os.path.join(exports_dir, "examples-text.json")
    with open(export_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(build_examples_text_export(examples), fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"  exports/examples-text.json — {os.path.getsize(export_path) // 1024} КБ (тексты без картинок)")

    files = []
    for dirpath, _, names in os.walk(ATLAS):
        for name in names:
            if name == "version.json":
                continue
            full = os.path.join(dirpath, name)
            files.append({"path": rel(full, ATLAS), "bytes": os.path.getsize(full), "sha256": sha256_of(full)})
    files.sort(key=lambda entry: entry["path"])

    version = {
        "format": "siaplc/atlas/3", "license": LICENSE, "version": VERSION,
        "built_at": BUILT_AT,
        "updated": home["meta"].get("updated_at") or BUILT_AT,
        "freshness": "snapshot",
        "counts": counts,
        "sources": diagnostics["sources"],
        "images": images_summary,
        "files": files,
        "bytes_total": sum(entry["bytes"] for entry in files),
    }
    with open(os.path.join(ATLAS, "version.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(version, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    print("источники: FBD " + FBD_VERSION + ", HMI " + HMI_VERSION + "; built_at " + BUILT_AT)
    print("счётчики:", counts)
    print("предупреждений/ошибок диагностики:", len(diagnostics["warnings"]), "/", len(diagnostics["errors"]))
    for line in diagnostics["errors"]:
        print("  ОШИБКА:", line)
    return 1 if diagnostics["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
