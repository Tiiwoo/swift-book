#!/bin/bash
# 构建可部署到 Cloudflare 的中英双语静态站点，输出到 site/dist。
# 需要：python3、docc（Xcode 自带，或 Swift.org 工具链 usr/bin/docc）。
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
root="$PWD"
out="$root/site/dist"
catalog="$root/site/build/TSPL-zh-Hans.docc"
summary="TSPL.docc/ReferenceManual/SummaryOfTheGrammar.md"

if command -v docc >/dev/null; then
	docc=(docc)
else
	docc=(xcrun docc)
fi

# “语法总结”一章由英文原文生成，构建完删除，保持 TSPL.docc 与上游一致
generated_summary=0
if [[ ! -f "$summary" ]]; then
	bin/generate-grammar >/dev/null
	generated_summary=1
fi
trap '[[ $generated_summary == 1 ]] && rm -f "$root/$summary"' EXIT

python3 translations/tspl_i18n.py build -o "$catalog"

rm -rf "$out"
DOCC_JSON_PRETTYPRINT=NO "${docc[@]}" convert "$catalog" \
	--experimental-enable-custom-templates \
	--fallback-display-name "The Swift Programming Language" \
	--output-path "$out"

cp site/_headers site/_redirects "$out/"
# 用 Swift 图标（与 swift.org 一致）替换 DocC 默认的地球图标
cp site/static/favicon.svg site/static/favicon.ico site/static/apple-touch-icon.png "$out/"
find "$out" -name index.html -exec sed -i.bak \
	-e 's#<link rel="icon" href="\([^"]*\)favicon.ico">#<link rel="icon" href="\1favicon.svg" type="image/svg+xml"><link rel="icon" href="\1favicon.ico" sizes="any">#' \
	-e 's#<link rel="mask-icon" href="\([^"]*\)favicon.svg" color="[^"]*">#<link rel="apple-touch-icon" href="\1apple-touch-icon.png">#' {} +
find "$out" -name index.html.bak -delete
echo "已生成 $out"
