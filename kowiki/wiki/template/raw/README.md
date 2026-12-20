# raw

原始资料放在这里：书、文章、课程文稿、对话记录。放进来之后不再修改，agent 只读不写。每份资料在 `wiki/` 里对应一篇资料摘要页（`source` 类型）。

放什么进来由人决定。agent 学习之前会先评估资料的可信度和价值，并和人讨论学到什么程度，见 `protocols/ingest.md`。

小提示：

- 网页文章可以用 Obsidian Web Clipper 转成 markdown 再放进来。
- 图片下载到 `raw/assets/`，不要只留网址，网址会失效。agent 读带图的资料时先读文字，再单独看图，并把图里的要点和数字写进页面正文。
- `raw/assets/` 里的图要压缩（webp 或 jpg，每张 500 KB 以内）。这是 agent 唯一可以往 `raw/` 里写的地方。
- 大文件（高清原图、扫描版 PDF、音视频，单个超过 20 MB）放进 `raw/large/`。新建的知识库自带的 `.gitignore` 会让 git 忽略这个文件夹，所以它只在本地，记得加进离线备份。已有的知识库没有这个文件时，在知识库根目录的 `.gitignore` 里加一行 `raw/large/`。

详细规则见 `kowiki/wiki/protocols/ingest.md` 的“图片和大文件”一节。
