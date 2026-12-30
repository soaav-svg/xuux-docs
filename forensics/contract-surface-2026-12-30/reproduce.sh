#!/usr/bin/env bash
# إعادة إنتاج خريطة سطح العقد عند SHA محدد. يتطلب نسخة من soaav-svg/xoox.
# الاستخدام: bash reproduce.sh [SHA]
set -euo pipefail
SHA="${1:-5242bd70b1192fddf1db449b03417b29fd00dd6b}"
cd "$(git rev-parse --show-toplevel)"
echo "SHA: $SHA"
echo "--- أهداف مميزة وإشارات ---"
git grep -h -o -E "[A-Za-z0-9_./-]+\.md" "$SHA" -- scripts tests src | sort -u | wc -l
git grep -h -o -E "[A-Za-z0-9_./-]+\.md" "$SHA" -- scripts tests src | wc -l
echo "--- قراءات فعلية ---"
git grep -n -E "(readFileSync|readFile\(|readOrEmpty|existsSync|statSync|openSync|readText)" "$SHA" -- scripts tests src | wc -l
echo "--- نسخ ---"
git grep -n -E "(cpSync|copyFileSync)" "$SHA" -- scripts tests src | wc -l
echo "--- الحالة الوحيدة المؤكدة: قراءة هدف غير موجود ---"
if git cat-file -e "$SHA:docs/PROJECT_STATUS.md" 2>/dev/null; then echo "موجود"; else echo "غير موجود — يطابق XC3-001/R2"; fi
git log --all --oneline -- docs/PROJECT_STATUS.md | head -1 || true
echo "(فراغ في السطر أعلاه = لم يوجد في أي تاريخ)"
