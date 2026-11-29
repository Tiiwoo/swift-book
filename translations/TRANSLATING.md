# 翻译规范（人和 agent 通用）

## 工作流程

```sh
python3 translations/tspl_i18n.py todo --with-problems -o todo.json   # 导出待处理条目
#   在 todo.json 中填写每条的 "translation" 字段
python3 translations/tspl_i18n.py apply todo.json                     # 写回 PO，清除 fuzzy
python3 translations/tspl_i18n.py check                               # 必须输出 “共 0 个问题”
site/build.sh                                                         # 生成双语站点到 site/dist
```

可以用 `--file Attributes`（可重复）只导出部分章节，用 `--limit N` 分批。
导出的 `todo.json` 是临时文件，不要提交。

`todo.json` 中每条的字段：

| 字段 | 含义 |
| --- | --- |
| `file` | 英文章节 |
| `status` | `untranslated` 未翻译；`fuzzy` 英文已改动，需对照修改旧译文；`problem` 已有译文但 `check` 发现问题 |
| `msgid` | 当前英文原文（一个 Markdown 块） |
| `previous_msgid` | （fuzzy）旧译文所对应的旧英文，对比它和 `msgid` 的差异即可知道改了什么 |
| `old_translation` | 现有译文 |
| `problems` | `check` 报告的问题 |
| `translation` | **填写最终译文**；留空表示跳过 |

## 格式规则（`check` 会检查）

1. 一个条目 = 一个 Markdown 块，译文中**不能有空行**，块类型必须与英文一致：
   标题保留同级 `#`，列表保留同样数量的列表项和标记，表格保留同样的行数和列数。
2. 中文段落写在一行里，不需要像英文那样按语义换行；列表项、表格行、引用块的每一行照常换行。
3. **行内代码 `` `...` `` 原样保留**，不翻译、不去掉反引号。
   英文里 `` ` `` 包起来的标识符、关键字、类型名在译文里必须同样出现。
4. 提示框：英文 `> Note:` → `> 注意:`。**必须用半角冒号**，DocC 才会把它作为提示框标题。
   对照：Note 注意、Important 重要、Warning 警告、Tip 提示、Experiment 实验、Deprecated 已弃用。
   多行提示框的每一行都以 `> ` 开头。
5. 链接：`<doc:章节>`、`<doc:章节#锚点>` 照抄英文原文；`[文字](URL)` 只翻译方括号里的文字；
   `[`Symbol`][]` 这种引用式链接保持原样。
6. 不要写双反引号 ``` `` ```（DocC 会把它当成符号链接）；需要显示反引号字符时写 `\``。
7. 强调 `*term*` 保留：英文中首次出现的术语用 `*` 标出，中文对应的术语同样用 `*` 包起来，
   例如 `*常量*`。必要时可在术语后用括号注明英文，例如 `*闭包*（closure）`。
8. 代码块、`<!-- -->` 注释和形式语法块不需要翻译，它们不会出现在 `todo.json` 中。

## 文风

- 术语以 [glossary.md](glossary.md) 为准；表里没有的新术语，先在已有译文里搜索
  （`grep -r 关键词 translations/zh-Hans`）沿用已有译法，确实没有再新增到术语表。
- 遵循 [SwiftGG 排版指南](https://github.com/SwiftGGTeam/translation/blob/master/SwiftGG%20排版指南.md)：
  中英文之间加空格，中文与数字之间加空格；使用全角中文标点（行内代码、链接内部除外）；
  “你”而不是“您”。
- 译文要忠实、完整，不增删信息；句式按中文习惯调整，不必逐词对应。
- 类型名、关键字、API 名称（`Int`、`async`、`Sendable` 等）不翻译。
- 修改 fuzzy 条目时尽量在旧译文基础上改，只改英文变化的部分，保持前后文风一致。
