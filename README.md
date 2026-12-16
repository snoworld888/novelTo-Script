# 小说转剧本工坊（漫剧出图版）

> 本仓库在上游「小说转剧本工坊」基础上，改造为**漫剧（分镜出图）生产链路**，并接入**本地大模型统一路由**。

## 本版本主要改动
- **接入本地大模型路由**：LLM 走 `gpu-broker`（OpenAI 兼容），默认 `LLM_BASE_URL=http://127.0.0.1:9988/v1`、`LLM_MODEL=ornith-1.5-9b`；均可用环境变量覆盖。
  - 可调项（env）：`LLM_BASE_URL` / `LLM_MODEL` / `LLM_TIMEOUT`(默认1800s) / `LLM_BATCH_SIZE`(每批章数,默认2) / `LLM_BATCH_MAX_CHARS`(每批字数上限,默认4000) / `LLM_CHUNK_CHARS`(超长单章切块,0=关)。
  - API Key 仍按用户存库，UI「设置」里填**任意非空串**即可（broker 不校验）。
- **章节切分修复**：章节标记**锚定行首**，正文里出现的「第X章」不再被误切成多章。
- **漫剧出图字段（按小说内容自动生成）**：
  - `meta`：全篇统一 `genre`/`style`/`visual_style_prompt`/`negative_prompt`/`aspect_ratio`。
  - `characters`：`appearance`（固定外观卡）、`visual_tags`（跨镜复用保证人物一致）、`image_prompt`（定妆）、`voice_profile`（声线：gender/age_group/timbre/pace/tone）。
  - `scenes`：`camera`/`lighting`/`mood`/`image_prompt`（每镜出图提示词）。
  - `props`：道具表（name/prop_type/owner/description/visual_prompt）。
- **分批进度**：转换按批次推进，前端显示「已完成 X/Y 批」；异常完整写日志（不再静默吞错）。
- **`POST /api/complete`**：用专用小调用补全缺失的 props/声线；前端有「漫剧出图就绪度」面板 + **「AI 补全缺失信息」**按钮。
- **DramaClaw 对接**：导出的 `Script.yaml` 可由下游 `import_script_yaml.py` 写入 DramaClaw（face_prompt / environment_prompt / props 已映射）。

## 快速开始（本地）
```bash
# 后端
cd backend
uv sync
uv run uvicorn novel_to_script.main:app --host 127.0.0.1 --port 8010
# 前端
cd frontend
npm install
npm run dev   # http://localhost:5199（vite 代理 /api → 8010）
```

## 部署脚本（WSL + systemd）
- `run_local.sh`：一键起后端/前端。
- `install_system_services.sh`：以 root 注册为 **system 级服务**（`novel-script-backend` :8010 / `novel-script-frontend` :5199），不受用户会话抖动影响。
- `ensure_services.sh`：用户级服务一键重建（幂等）。

## License
MIT

---



将小说文本自动转换为结构化剧本，支持 YAML / Fountain / 打印 PDF 多格式导出，帮助作者快速获得可编辑、可进一步打磨的剧本初稿。

## 功能特性

### 📖 小说导入
- 上传 .txt 文件或粘贴文本
- 自动识别章节（支持中文数字、阿拉伯数字、Chapter X 格式）
- 按章节选择转换范围，实时字数统计与阈值提醒

### 🤖 AI 剧本生成
- 全文批量分析：一次 API 调用处理全部选中章节
- 中文 prompt 优化：原文对话保留、回忆场景独立展开
- 多阶段进度条："理解全文 → 分析角色 → 编写剧本"

### 📜 多视图预览
- **剧本预览**：行业标准排版（Courier 字体、角色居中、对白缩窄）
- **场景卡片**：Trello 式卡片视图，支持拖拽重排场景顺序
- **角色关系图谱**：Canvas 力导向图，角色节点可拖拽
- **角色列表** + **统计数据**
- **YAML 源码**：符合 Schema 定义的结构化数据

### 🎬 剧本编辑
- **内联编辑**：点击剧本任意内容直接修改（标题、对话、动作等）
- **AI 协作修改**：自然语言指令侧边栏，AI 自动定位并修改
- 修改确认/撤销，YAML 和所有 Tab 实时同步

### 💾 格式导出
| 格式 | 用途 |
|------|------|
| YAML | 结构化数据，可编程处理 |
| Fountain | 行业标准，可导入 Final Draft / Fade In |
| 纯文本 | 复制粘贴，通用兼容 |
| 打印 PDF | 浏览器打印 → 另存为 PDF |

### 🔐 用户系统
- 注册 / 登录（JWT 认证）
- 项目管理（创建、打开、删除）
- 历史版本（每次生成自动记录，支持回溯查看）
- 个人中心（资料编辑、使用统计、修改密码）
- API Key 由用户自行设置，不写入代码仓库

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | React 19 + TypeScript + Vite + Tailwind CSS 4 |
| 后端 | Python 3.12 + FastAPI + Pydantic + aiosqlite |
| AI 引擎 | 抽象 LLM Provider 接口（支持 DeepSeek / OpenAI 兼容 API）|
| 数据存储 | SQLite（用户 + 项目 + 历史版本）|
| 数据格式 | YAML（剧本 Schema）、JSON（API）、Fountain（导出）|

## 快速开始

### 环境要求

- Python 3.12+
- Node.js 18+
- uv（Python 包管理工具）

### 安装与运行

```bash
# 1. 克隆仓库
git clone https://github.com/FengJiahao123/project.git
cd project

# 2. 启动后端
cd backend
uv sync
uv run uvicorn novel_to_script.main:app --reload --port 8000

# 3. 启动前端（新终端）
cd frontend
npm install
npm run dev
```

4. 浏览器打开 `http://localhost:5173`
5. 注册账户 → 创建项目 → 上传小说 → 选择章节 → 开始转化

## 项目结构

```
├── backend/                     # Python FastAPI 后端
│   └── src/novel_to_script/
│       ├── main.py              # FastAPI 入口
│       ├── models.py            # Pydantic 数据模型
│       ├── router.py            # API 路由
│       ├── chapter_splitter.py  # 章节分块引擎
│       ├── llm_provider.py      # LLM Provider（协议 + DeepSeek）
│       ├── assembler.py         # 剧本组装 + YAML 序列化
│       ├── auth.py              # 用户认证（JWT）
│       ├── database.py          # SQLite 数据库
│       ├── projects.py          # 项目管理 + 版本历史
│       └── config.py            # 配置管理
├── frontend/                    # React 前端
│   └── src/
│       ├── App.tsx              # 主应用 + 路由
│       ├── types.ts             # TypeScript 类型
│       ├── api.ts               # API 客户端
│       ├── utils/fountain.ts    # Fountain 格式导出
│       └── components/          # UI 组件
└── docs/
    ├── schema-design.md         # YAML Schema 设计文档
    └── superpowers/             # 设计文档与实现计划
```

## 剧本 YAML Schema

详见 `docs/schema-design.md`。

```yaml
meta:
  title: "剧本标题"
  original_work: "原著小说"
  original_author: "作者"

characters:
  - id: "char_001"
    name: "陈平安"
    role: "主角"
    description: "泥瓶巷贫寒少年"
    traits: ["坚韧", "善良"]
    relationships:
      - target: "char_002"
        relation: "朋友"

scenes:
  - scene_number: 1
    location:
      name: "泥瓶巷"
      time: "清晨"
      description: "老旧巷弄"
    characters_present: ["char_001", "char_002"]
    elements:
      - type: "action"
        content: "陈平安起床煮粥"
      - type: "dialogue"
        speaker: "char_002"
        lines: ["平安，今天赶集"]
        emotion: "爽朗"
      - type: "transition"
        content: "淡出"
```

## Demo 视频

[![小说转剧本工坊 Demo](https://img.shields.io/badge/Bilibili-观看视频-00A1D6?logo=bilibili)](https://www.bilibili.com/video/BV1hpEs6uER5/)

## 依赖说明

### 后端

| 包 | 用途 |
|----|------|
| fastapi / uvicorn | Web 框架 |
| pydantic / pyyaml | 数据校验 / YAML |
| openai | LLM API（兼容 DeepSeek）|
| aiosqlite / pyjwt | 数据库 / 认证 |
| pytest / httpx | 测试 |

### 前端

| 包 | 用途 |
|----|------|
| react / react-dom | UI 框架 |
| vite / typescript | 构建工具 |
| tailwindcss | CSS |
| js-yaml | 前端 YAML 生成 |
