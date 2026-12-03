# HiDrawing IP Design Skill

把「给参考、提要求」变成可复用的原创 IP 展板制作流程。

A portable Codex skill for reference analysis, original character systems, theme lettering, multi-board print layouts, visual review, and complete delivery packages.

[GitHub 仓库](https://github.com/hidrawing1201-byte/hidrawing-ip-design-skill) · [下载完整安装包](https://github.com/hidrawing1201-byte/hidrawing-ip-design-skill/releases/latest/download/hidrawing-ip-design-skill.zip)

它运行在使用者自己的 Codex 中，不需要 HiDrawing 网站账号或作者的服务器，也不包含作者的账号或 API 密钥。创意分析和工具调度由 Codex 完成；脚本负责可重复的项目记录、矢量字稿、排版、打印导出和打包。

## 安装到 Codex

推荐直接把下面这段发给自己的 Codex，让它完成安装和检查：

```text
请安装这个仓库里的 skills/hidrawing-ip-design 技能，并检查安装是否成功：
https://github.com/hidrawing1201-byte/hidrawing-ip-design-skill
```

需要保存文件时，直接[下载完整安装包](https://github.com/hidrawing1201-byte/hidrawing-ip-design-skill/releases/latest/download/hidrawing-ip-design-skill.zip)。只提供这一个安装包，解压后也可以把整个目录交给 Codex 安装。

<details>
<summary>手动安装、更新与自定义目录（可选）</summary>

下载并解压完整安装包后，在解压出的仓库目录运行 `python install.py`；也可以先克隆仓库：

```sh
git clone https://github.com/hidrawing1201-byte/hidrawing-ip-design-skill.git
cd hidrawing-ip-design-skill
python install.py
```

默认将完整 Skill 文件夹复制到 `~/.agents/skills/hidrawing-ip-design`。也可手动复制 `skills/hidrawing-ip-design` 到 Codex 的技能目录；仅项目使用时放入项目的 `.agents/skills/`。

已有同名安装默认不会被覆盖。要更新本 Skill，可执行 `python install.py --upgrade`；旧版本会保留为备份。使用自定义/旧版客户端目录时：

```sh
python install.py --target /path/to/your/skills
```

Codex 支持显式 `$hidrawing-ip-design` 调用，也可按任务自动匹配。若新安装未出现，重启 Codex。目录与调用方式参见 [OpenAI 官方 Skill 文档](https://learn.chatgpt.com/docs/build-skills)。

</details>

## 能做什么

- 逐张分析参考的视觉语言、版式、模块职责和实际图数，保留用户选定的借鉴范围。
- 从新主题推导原创角色、母版、动作、表情、服装、场景和应用，保持同套身份。
- 设计中英文主题字形，生成独立 SVG/PDF 实稿与由真实路径导出的构字网格。
- 按参考与需求做成套展板；支持不同主题、不同字体和色调，不固定套用某个案例。
- 核对实际成图数量、衣型、三视、留白、对齐、载体外形、官方标志与实景透视。
- 按内容收紧或重分配过大的文字/配色区，按真实主体边界检查同级图卡、白底居中和图注基线。
- 区分联名图案、辅助图形与应用职责；支持按授权重构横幅或3D风格主视觉，避免重复图库充当延展。
- 交付已选定素材、字形源稿、打印 PDF、同稿 PNG/JPG、分析与实际提示词 DOCX、含校验清单的 ZIP。
- 保存阶段、版本、哈希、修订原因和图片任务账本，支持中断后续做，避免把已完成图从头重画。

默认在授权范围内自主推进。需要时可要求方向、角色与主视觉、最终打印稿三个确认点。单张测试、仅分析或定点修改不会自动扩大成整套。

## 开始使用

在 Codex 中附上参考图、任务书和需要保留原样的官方 LOGO，再发送：

```text
使用 $hidrawing-ip-design。

根据我提供的参考和任务书，制作一套原创IP展板。
请先辨明参考的风格、元素和版式，再从新主题推导独有元素。
需要4张A3竖版，中英文标题，主标题独立字形设计并附真实构字网格。
保留官方LOGO原文件；主视觉动态有张力；同套IP保持一致。
在预算范围内自动完成，最终交付素材、字稿、打印PDF/PNG、分析文稿和ZIP。
图片任务最多20次，最多两轮局部修正；额度不足时保留成果，不自动追加。
```

页数、主题数、模型、语言与交付范围均可修改；上面的文字是可编辑的任务示例，不是固定模板。

续做时：

```text
使用 $hidrawing-ip-design，继续这个工作目录的项目。
先检查project.json和实际文件，复用已完成且仍符合要求的素材。
这次只修标签居中和图片留白，不重新生成角色。
```

## 运行条件

- Codex 需要能读写工作文件并运行 Python 3.10+。生图能力由使用者自己的 Codex 工具或明确选定的提供方提供，安装 Skill 不会自动开通生图权限或增加额度。
- 默认使用可用的内置生图工具；缺少工具时会明确说明。脚本不代发付费 API、不存储密钥、不暗中切换模型或服务。
- 首次使用渲染/文稿脚本时，在隔离环境安装公开依赖：

```sh
python -m venv .venv
# macOS / Linux
.venv/bin/python -m pip install -r requirements.txt
# Windows
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

也可以让 Codex 在私有工作目录中执行 `scripts/setup_env.py --venv <工作目录>/.venv`。依赖检查使用 `scripts/doctor.py`；脚本路径均相对于安装后的 Skill 文件夹。

正文使用本机可用的静态 TrueType 字体，缺少中文覆盖时显式提供 `--font`。主标题使用独立路径几何，字体文件不会被捆绑或冒充为原创标题。要求真正的旧版 `.doc` 时，需另有 LibreOffice 的 `soffice`；默认交付 `.docx`，不改后缀伪造 `.doc`。

## 长任务与边界

这是 Codex Skill，不是常驻后台服务。制作需要在有相应工具权限的 Codex 会话中运行；关闭或中断后，可凭工作目录记录恢复，但 Skill 不会自行在远端继续执行。供应商状态不明的任务会保留记录，先核对再决定是否重试。

检查脚本能验证文件、实际像素、路径、哈希和包的完整性，不能数学证明字体原创、替代文化研究或代替看图判断。独立字体实稿和最终 PDF 渲染页必须实际检查。A3 PNG 的 300dpi 输出元数据不等于每张原始图片都具有原生 300dpi 细节。

## 仓库内容

```text
skills/hidrawing-ip-design/
  SKILL.md                 Skill入口
  agents/openai.yaml       Codex显示信息
  references/              分析、视觉、验收、提示词与数据格式
  scripts/                 记录、字稿、排版、文稿与打包工具
  examples/                自造几何测试素材，不是成品IP案例
  requirements.txt         独立安装所需依赖
install.py                 本地安装/备份更新
tests/                     离线测试，不调用生图服务
```

演示视频将由维护者后续录制；本版不附他人的设计案例或伪造的视频链接。

## 开发与校验

```sh
python -m pip install -r requirements-dev.txt
python tools/validate_skill.py
python -m unittest discover -s tests -p "test_*.py"
python tools/package_release.py
```

CI 覆盖 Windows、macOS、Linux。渲染测试使用本仓库自造几何和临时素材；不调用真实模型，不需要 API key。完整技术契约见 [项目记录](skills/hidrawing-ip-design/references/project-schema.md) 和 [渲染格式](skills/hidrawing-ip-design/references/render-schema.md)。

## 许可与作品

本仓库代码和流程文档采用 [MIT License](LICENSE)。依赖、字体、用户参考图、官方标志和用户生成作品分别遵循其自己的许可或授权，不因安装本 Skill 自动改为 MIT。仓库不收集、附带或自动上传用户作品。请勿把私人工作目录提交到开源仓库。
