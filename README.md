# Markdown Section Guard

让脚本更新笔记中的一个区块，保留正文和手写补充。如果有人改过自动生成的内容，更新会停下来，原文留在原处。

Update one named region of a Markdown note. Preview a diff, detect edits, and restore a whole-file backup. Runs locally with the Python standard library.

## 试一次周报更新

需要 Python 3.10 或更高版本，无第三方依赖。以下命令在项目根目录的 POSIX 终端中运行。先用全新的 `out` 目录演练，原始样例保持不动。

```sh
mkdir out && cp examples/notes.md out/notes.md
python3 guard.py out/notes.md --section summary --from examples/summary.md --create
```

预览会在 [河岸录音手记](examples/notes.md) 的「我的补充」之后插入 [录音表](examples/summary.md)。表格前后各有一行 HTML 注释。在普通 Markdown 阅读视图里，注释通常不可见。

```sh
python3 guard.py out/notes.md --section summary --from examples/summary.md --create --write
python3 guard.py out/notes.md --section summary --from examples/summary.md
```

第一次真正写入时，终端会打印备份文件名。下一次内容相同，输出 `Unchanged`。给自己的定时脚本使用时，先人工检查第一次插入，日常更新省略 `--create`，避免标记被删除后误加一个新区块。

## 怎样保护手写内容

- 目标须为已有的 UTF-8 普通文件。替换片段单独存放。区块名区分大小写，限 1 至 64 位，首位为英文字母或数字，其余还可用 `_` 和 `-`。
- 在区块外自由写作。更新时仅替换命名区块，保留其他字节、UTF-8 BOM 和原有换行，并按原文换行风格插入新内容。
- 区块内正文的 SHA-256 摘要记在起始标记。手改正文、标记破损、重复或嵌套都会阻止相应更新。保留两行标记原样，代码块中也不要演示这些保留标记。摘要用于比较内容，无法证明作者身份。
- 试着在 `out/notes.md` 里把区块内的 `04:00` 改成 `04:15`，再次执行更新。命令将以状态码 2 退出。先把手写改动复制到区块外或合并进片段，再从已核对的版本恢复该区块，预览并重试。

## 恢复整份文件

将下方的 `BACKUP` 改成写入时打印的实际路径。只能选同一目录、对应文件名的备份。先看差异，确认没有遗漏近期笔记后再执行第二条命令。

```sh
BACKUP='out/.notes.md.guard-REPLACE_ME.bak'
python3 guard.py out/notes.md --restore "$BACKUP"
python3 guard.py out/notes.md --restore "$BACKUP" --write
```

**恢复会一起替换后写的正文。** 恢复前会再保存一份当前文件。只想找回几行时，可打开备份手工复制。备份包含整篇笔记，保留在隐藏文件中，请按需清理，勿提交到公共仓库或共享同步盘。

## 适用范围和测试

仅在可信本地目录中使用。工具拒绝直接操作符号链接或写回多重硬链接。写入使用同目录临时文件、锁和替换，保留普通权限位，其他文件属性、ACL 和编辑器状态未保证。锁只协调本工具的写入。预览和写入是两次独立读取，其他程序仍可能同时改文档。运行前保存并暂停外部写入。异常终止后，先确认进程已退出并核对备份，再处理同目录的 `.文件名.guard-lock`。

```sh
python3 -m unittest discover -s tests
```

包括换行与 BOM、重复运行、手改冲突、锁、写入失败、符号链接、硬链接和完整命令行恢复流程。示例文字为虚构内容。提交问题时请用最小虚构样例替代原始笔记。

[MIT License](LICENSE)

[Source and dependency notices](NOTICE.md)
