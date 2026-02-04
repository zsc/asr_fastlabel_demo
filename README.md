# pinyin_fastlabel_demo（音频快速校对/标注 Demo）

基于 `FastAPI + 原生 HTML/CSS/JS` 的轻量 Demo，用于演示**多路 ASR 结果对齐、共识合并、分歧候选快速确认/编辑、替换规则提炼与批量应用（不触碰已确认片段）**等核心工作流。

> 规格说明见 `CLAUDE.md`（本项目按其 MVP 目标落地）。

![UI](screenshot.png)

---

## 快速开始

### 1) 安装依赖

```bash
python3 -m pip install -r requirements.txt
```

### 2) 启动服务

```bash
python3 -m uvicorn app.main:app --reload --port 8000
```

打开浏览器访问：

- `http://127.0.0.1:8000/`

默认会自动加载仓库根目录的 `test.wav` 作为演示音频（若不存在会自动生成一段测试 wav），并自动跑一遍 mock ASR 生成 spans。

---

## 使用方式（UI 交互）

### Stripe 与 wav 条带

- 页面按固定时长 `stripe_sec`（默认 10s）切成多个 Stripe。
- 每个 Stripe 顶部有一条 `wav` 条带：
  - **点击 wav 条带**：按点击位置 `seek + play`，并显示播放光标（cursor）。

### Cand（候选）与状态颜色

- 冲突片段会出现多个候选 `Cand_1/Cand_2/...`（最多展示 3 个）。
- **红色**：未确认（unconfirmed）
- **绿色**：已确认（confirmed / edited）
- 确认后会自动把“已确认的 Cand”排到候选列表的第一行，便于扫视。

### 点击行为（防误触）

- 点击 `wav` 条带：播放（seek+play）
- 点击 `Cand_X`：**选择并确认**该候选（绿色）
- 已确认后仍可反悔：
  - **按住 `Shift` 再点其它 Cand**：覆盖之前的确认
  - **点击当前已选中的 Cand**：进入编辑（锁定片段也允许编辑）

> 你也可以 `Option(Alt)+Click Cand` 直接进入编辑。

---

## 快捷键

- `Space`：播放/暂停
- `N` / `P`：跳转下一个/上一个“未确认”片段
- `1` / `2` / `3`：对当前 conflict span 选择并确认第 1/2/3 个候选
- `S`：两候选时快速 swap
- `E`：编辑当前 span（Enter 保存，Esc 取消）
- `Enter`：确认当前 span（常用于 common span）
- `Ctrl+Z` / `Ctrl+Y`：Undo / Redo

---

## 替换规则（Replace Rules）

右侧栏会显示规则列表：

- 来源
  - “编辑文本”产生 `edit` 规则
  - “选择/交换候选”产生 `swap` 规则
- 应用规则
  - `Preview`：预览影响范围（受影响数量 + 示例）
  - `Apply`：应用规则
- 安全策略
  - **规则应用不会改动已确认/已编辑**的 spans
  - 批量应用支持撤销（Undo）

---

## API（主要接口）

- `POST /api/demo/bootstrap`：创建/复用 demo 项目与 demo 音频（默认 `test.wav`）
- `POST /api/audio/upload`：上传音频
- `GET  /api/audio/{audio_id}/stream`：音频流（支持 Range）
- `POST /api/audio/{audio_id}/run_asr`：跑 mock ASR 并生成 spans
- `GET  /api/audio/{audio_id}/spans`：获取 spans + rules + hyperparameters
- `POST /api/audio/{audio_id}/edit_span`：确认/选择/编辑 span（支持 force 覆盖锁定）
- `POST /api/audio/{audio_id}/apply_rules`：规则预览/应用（支持 apply_all_enabled）
- `POST /api/audio/{audio_id}/undo` / `POST /api/audio/{audio_id}/redo`
- `GET  /api/audio/{audio_id}/spectrogram_tile?stripe_index=K`：频谱 tile（当前为合成图）
- `POST /api/audio/{audio_id}/export?format=json|srt|vtt|txt`

---

## 代码结构（MVC）

- Model：`app/models/`
  - `app/models/schemas.py`：Span/Variant/Rule/Project 等数据结构
- Controller：`app/controllers/`
  - `app/controllers/audio.py`：音频、spans、编辑、规则、导出
  - `app/controllers/project.py`：规则/超参数更新
  - `app/controllers/demo.py`：demo 初始化（默认 `test.wav`）
- View：`app/static/`
  - `app/static/index.html` / `app/static/app.js` / `app/static/styles.css`
- Services：`app/services/`
  - `storage.py`（项目/音频/state/history/event 持久化）
  - `asr_pipeline.py`（mock ASR pipeline）
  - `align.py`（MVP 对齐：按窗口/索引合并成 Span Graph）
  - `rules.py`（规则提炼/预览/应用，跳过 confirmed/edited）
  - `spectrogram.py`（无依赖 PNG 合成图，用于演示）

---

## 数据落盘与环境变量

- 默认数据目录：`app/projects/`（已在 `.gitignore` 中忽略）
- 可通过环境变量改路径：
  - `PFD_PROJECTS_DIR=/path/to/projects`
- demo 固定 ID（便于刷新页面保持一致）：
  - `PFD_DEMO_PROJECT_ID`（默认 `p_demo`）
  - `PFD_DEMO_AUDIO_ID`（默认 `a_demo`）

---

## 备注（当前 Demo 的取舍）

- ASR：当前使用 mock backends（用于演示一致/分歧），真实接入可按 `CLAUDE.md` 的插件接口扩展。
- 对齐：当前实现为 MVP 级（按时间窗口/索引），后续可替换为更精细的 word-level 对齐与 diff。
- 频谱：当前为合成“看起来像频谱”的 PNG tile（不依赖 librosa/numpy）；后续可接入真实 mel spectrogram 生成与缓存。

