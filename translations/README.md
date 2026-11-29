# 《The Swift Programming Language》中英双语版

本目录维护 TSPL 的简体中文翻译，并生成**逐段中英对照**的 DocC 文档。

- `TSPL.docc/` **始终与 Apple 上游（swiftlang/swift-book）保持一致，不要直接修改。**
- 中文译文以 [gettext PO](https://www.gnu.org/software/gettext/manual/html_node/PO-Files.html)
  格式保存在 `translations/zh-Hans/`，每个英文章节对应一个 `.po` 文件，
  每个英文段落（标题、正文、列表、提示框、表格）对应一个条目。
- 代码块、测试注释和形式语法块保持英文原样，在双语版中只出现一次。
- 初始译文来自 [SwiftGG 中文版](https://github.com/SwiftGGTeam/the-swift-programming-language-in-chinese)
  （对应英文 `swift-6.2.3-fcs`，Apache License 2.0），感谢所有 SwiftGG 译者。

| 文件 | 用途 |
| --- | --- |
| `tspl_i18n.py` | 提取、合并、检查、生成工具（只依赖 Python 3 标准库） |
| `zh-Hans/**/*.po` | 译文 |
| `TRANSLATING.md` | 翻译规范与批量翻译流程（人和 agent 通用） |
| `glossary.md` | 术语表 |

## 命令

```sh
python3 translations/tspl_i18n.py stats          # 各章节进度
python3 translations/tspl_i18n.py update         # 上游同步后重新提取英文段落，合并已有译文
python3 translations/tspl_i18n.py todo -o todo.json      # 导出未翻译 / 待复核条目
python3 translations/tspl_i18n.py apply todo.json        # 写回填好的译文
python3 translations/tspl_i18n.py check          # 检查格式、行内代码、链接
python3 translations/tspl_i18n.py build          # 生成 site/build/TSPL-zh-Hans.docc
```

本地预览：`python3 translations/tspl_i18n.py build && xcrun docc preview site/build/TSPL-zh-Hans.docc`。
部署见 [site/README.md](../site/README.md)。

## 与上游同步

```sh
git remote add upstream https://github.com/swiftlang/swift-book.git   # 只需一次
git fetch upstream
git merge upstream/main                          # TSPL.docc 未被改动，通常不会有冲突
python3 translations/tspl_i18n.py update
python3 translations/tspl_i18n.py stats          # 看哪些章节出现了待翻译 / 待复核
```

`update` 的合并规则：

| 英文段落的变化 | 结果 |
| --- | --- |
| 未变（或只是重新换行） | 保留译文 |
| 有改动，与旧段落相似度 ≥ 75% | 保留旧译文并标记 `#, fuzzy`，`#| msgid` 中记录旧英文供对比 |
| 全新段落 | `msgstr ""`，等待翻译 |
| 段落被删除 | 译文以 `#~` 形式保留在文件末尾，日后段落移回来时会自动复用 |

之后按 [TRANSLATING.md](TRANSLATING.md) 处理待翻译 / 待复核条目（可以直接交给 agent）。
构建时只输出已确认的译文，fuzzy 和未翻译的段落只显示英文，所以未处理完也可以部署。

## 从 SwiftGG 中文版重新导入

一般不需要。若 SwiftGG 更新了译文，可以再导入一次（已确认的译文不会被覆盖，只补充空缺和待复核条目）：

```sh
python3 translations/tspl_i18n.py import-legacy /path/to/the-swift-programming-language-in-chinese \
    --en-ref swift-6.2.3-fcs                     # 中文版所对应的英文版本标签
```

导入时按 Markdown 块结构，以代码块和语法块为锚点，把中文版和对应版本的英文逐段对齐，
再合并到当前英文版本；对齐不确定的段落会标记为 fuzzy。
