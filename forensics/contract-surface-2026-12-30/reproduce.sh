#!/usr/bin/env bash
# إعادة إنتاج جدول سطح العقد ومقارنته بالمودع بايتاً ببايت.
# الاستخدام: bash reproduce.sh [SHA] [مسار نسخة xoox]
#   الافتراضي: 5242bd70b1192fddf1db449b03417b29fd00dd6b و XOOX_REPO أو المجلد الحالي.
set -euo pipefail
SHA="${1:-5242bd70b1192fddf1db449b03417b29fd00dd6b}"
REPO="${2:-${XOOX_REPO:-.}}"
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

echo "SHA: $SHA"
echo "REPO: $REPO"
echo "--- توليد الجدول (يتضمن فحوص التناقض الآلية) ---"
python3 "$HERE/classify.py" --sha "$SHA" --repo "$REPO" --selftest --out "$TMP/out.csv"

echo "--- مقارنة بايتاً ببايت ---"
if cmp -s "$TMP/out.csv" "$HERE/CORRECTED_CONTRACT_SURFACE_MAP.csv"; then
  echo "BYTE-IDENTICAL: CORRECTED_CONTRACT_SURFACE_MAP.csv"
else
  echo "MISMATCH: CORRECTED_CONTRACT_SURFACE_MAP.csv"; cmp "$TMP/out.csv" "$HERE/CORRECTED_CONTRACT_SURFACE_MAP.csv" || true; exit 1
fi
if cmp -s "$TMP/out_FRAGMENTS.csv" "$HERE/EXCLUDED_FRAGMENTS.csv"; then
  echo "BYTE-IDENTICAL: EXCLUDED_FRAGMENTS.csv"
else
  echo "MISMATCH: EXCLUDED_FRAGMENTS.csv"; exit 1
fi

echo "--- بصمات ---"
sha256sum "$HERE/CORRECTED_CONTRACT_SURFACE_MAP.csv" "$TMP/out.csv" "$HERE/EXCLUDED_FRAGMENTS.csv"
echo "--- الترميز ونهايات الأسطر ---"
echo "UTF-8 بلا BOM؛ نهايات الأسطر LF فقط (لا CR). عدد أسطر CR: $(grep -c $'\r' "$HERE/CORRECTED_CONTRACT_SURFACE_MAP.csv" || true)"
