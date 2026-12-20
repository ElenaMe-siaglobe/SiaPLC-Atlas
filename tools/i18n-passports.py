#!/usr/bin/env python3
# MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT
"""Проверка переводов паспортов: сколько языков, сколько полей, где русский остался.

Языки стандарта живут в Standards\\i18n:
  index.json           — список языков (код, название, файл); русский — сами паспорта;
  passports.<код>.json — переводы полей всех паспортов на один язык.

Проверяется каждый язык из index.json: у каждого непустого русского поля паспорта
(name, purpose, human.problem, human.how, human.tip) и у каждого названия параметра
должен быть перевод, а в переводе не должно быть кириллицы.

Запуск:
  python tools\\i18n-passports.py            # отчёт, код 1 если чего-то не хватает
  python tools\\i18n-passports.py --quiet    # только итог
"""

import json
import os
import re
import sys

FBD = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "SiaPLC-FBD-Mini"))
PASSPORTS = os.path.join(FBD, "Standards", "Passports")
I18N_DIR = os.path.join(FBD, "Standards", "i18n")
INDEX = os.path.join(I18N_DIR, "index.json")

FIELDS = ("name", "purpose", "human.problem", "human.how", "human.tip")
CYRILLIC = re.compile(r"[\u0400-\u04FF]")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def passports():
    found = {}
    for dirpath, _, names in os.walk(PASSPORTS):
        for name in names:
            if not name.endswith(".json"):
                continue
            full = os.path.join(dirpath, name)
            try:
                doc = load(full)
            except (ValueError, OSError):
                continue
            pid = str(doc.get("id") or "").strip()
            if pid:
                found[pid] = doc
    return found


def ru_value(doc, field):
    if field.startswith("human."):
        return (doc.get("human") or {}).get(field.split(".", 1)[1]) or ""
    return doc.get(field) or ""


def main():
    quiet = "--quiet" in sys.argv
    docs = passports()

    if not os.path.isfile(INDEX):
        print("нет Standards\\i18n\\index.json — языков, кроме русского, нет")
        return 1

    index = load(INDEX)
    languages = [entry for entry in index.get("languages") or [] if entry.get("code") != index.get("default", "ru")]
    if not languages:
        print(f"паспортов: {len(docs)} | языков перевода: 0")
        return 1

    fields_total = 0
    problems = 0

    for language in languages:
        code = language.get("code", "")
        name = language.get("file", "")
        path = os.path.join(I18N_DIR, name)
        if not os.path.isfile(path):
            print(f"{code}: нет файла {name}")
            problems += 1
            continue

        doc = load(path)
        translations = doc.get("passports") or {}
        params = doc.get("params") or {}

        missing = []
        cyrillic = []
        done = 0
        total = 0

        for pid in sorted(docs):
            entry = translations.get(pid) or {}
            gaps = []

            for field in FIELDS:
                value = ru_value(docs[pid], field).strip()
                if not value:
                    continue
                total += 1
                text = str(entry.get(field) or "").strip()
                if not text:
                    gaps.append(field)
                elif CYRILLIC.search(text):
                    cyrillic.append(f"{pid} {field}: {text[:60]}")

            for param_name, param in (docs[pid].get("parameters") or {}).items():
                title = str((param or {}).get("title") or "").strip()
                if not title:
                    continue
                total += 1
                text = str(params.get(title) or "").strip()
                if not text:
                    gaps.append("param:" + param_name)
                elif CYRILLIC.search(text):
                    cyrillic.append(f"{pid} param:{param_name}: {text[:60]}")

            if gaps:
                missing.append((pid, gaps))
            else:
                done += 1

        fields_total = total
        print(f"{code} ({doc.get('title') or name}): паспортов полностью {done} из {len(docs)}, "
              f"полей {total}, пропусков у {len(missing)} паспортов, кириллицы {len(cyrillic)}")

        if missing and not quiet:
            for pid, gaps in missing[:12]:
                print(f"  {pid}: {', '.join(gaps[:8])}")
        if cyrillic:
            problems += 1
            for line in cyrillic[:10]:
                print("  КИРИЛЛИЦА:", line)
        if missing:
            problems += 1

    print(f"\nИТОГ: паспортов {len(docs)}, языков {len(languages)}, полей на язык {fields_total}")
    if problems:
        print("есть непереведённые поля — см. список выше")
        return 1
    print("переводы полные — русского текста в чужих языках нет")
    return 0


if __name__ == "__main__":
    sys.exit(main())
