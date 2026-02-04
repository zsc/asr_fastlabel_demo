# Python + HTML 规格说明（给 gemini-cli / codex 直接生成代码用）

> 目标：做一个**音频快速校对/标注系统**。多路 ASR（如 Whisper、FunASR 等）输出对齐到时间轴；**一致处自动合并**成一行；**分歧处显著显示为多行候选**；用户用**极少交互**快速确认/交换/编辑；系统自动提炼“替换规则”并批量应用（但不碰已确认片段），最大化提速并尽量防误触。
> 说明：你口述的 “male spectrum” 这里统一称为 **梅尔频谱图（mel spectrogram）**。

---

## 1. 范围与非目标

### 1.1 核心范围（MVP 必须做）

1. **音频播放 + 时间轴 seek**：点击任意位置从该时间播放；播放光标与文本/频谱同步。
2. **多 ASR 文本展示**：支持 N 个 backend 可扩展。
3. **一致合并 / 分歧拆分**：一致处显示单行；分歧处显示多行候选（至少支持 2 个）。
4. **确认与交换**：

   * “未确认候选”以红色/醒目提示
   * 用户选择某个候选后该片段变为“已确认”（绿色或更平静的无高亮）
5. **编辑**：用户可进入编辑模式修改文本。
6. **替换规则**：从用户“编辑”与“交换/选择”中自动提炼替换规则，提供右侧规则栏，支持应用/禁用/阈值控制；**绝不自动改动已确认片段**。
7. **频谱图可选**：默认隐藏；checkbox 打开后按条带显示频谱图；与播放光标同步。

### 1.2 非目标（可后续）

* 说话人分离、说话人标注（可扩展但不在 MVP）。
* 端到端训练模型、主动学习训练闭环（只做标注工具与可扩展接口）。

---

## 2. 体验目标（强约束）

### 2.1 提速目标（设计原则）

* 90% 校对操作不需要鼠标精确点小字：**键盘优先**（数字键选候选、空格播放、N 跳下一个未确认等）。
* 常见重复错误（专有名词/人名）能够通过替换规则与“应用到全部”显著减少重复劳动。
* UI 默认“安静”：隐藏频谱图、减少颜色噪音；只把“需要人看”的地方显著化。

### 2.2 防误触目标（设计原则）

* **“点击文本”的默认动作不得直接确认**（避免误点导致错误标注）

  * 默认单击：只做“定位到该时间并试听”
  * 确认动作：必须通过 **显式按钮/快捷键/确认模式** 完成
* **已确认片段默认锁定**：改变确认结果需要二次意图（例如按住 `Shift` 再选择，或先点“解锁”）。
* 提供**全局 Undo/Redo**（Ctrl+Z / Ctrl+Y），每次自动替换/批量应用都可撤销。
* 批量应用规则必须“预览影响范围 + 一键撤销”。

---

## 3. 总体架构

### 3.1 技术栈建议

* 后端：Python 3.11+，FastAPI（REST + 可选 WebSocket）
* 音频处理：ffmpeg（转码/抽取）、librosa（mel 频谱）、soundfile
* 可选：webrtcvad（VAD 分段），numpy
* 前端：原生 HTML + CSS + Vanilla JS（不要求打包工具），Canvas 用于频谱条带与光标

> 组织/工具实体：OpenAI、Alibaba（用于说明来源，但实现不依赖它们。）

### 3.2 数据流（从音频到可校对 UI）

1. 上传/导入音频
2. 转码到浏览器友好格式（例如 `.mp3`/`.ogg`）与处理格式（例如 `.wav`）
3. （可选）VAD 分段 -> 得到 segments（start/end）
4. 并行调用多 ASR backend -> 得到每个 backend 的 segments/words/timestamps/confidence（可选）
5. 对齐 + diff -> 生成 UI 渲染所需的 **Span Graph**（见第 5 节）
6. 前端加载音频 + span 数据
7. 用户确认/交换/编辑 -> 更新 span 状态 -> 增量保存 + 规则抽取
8. 规则应用（单次或批量）-> 不触碰已确认 -> 可撤销
9. 导出最终 transcript（含时间戳的 JSON / SRT / VTT / 纯文本）

---

## 4. 前端 UI 规格

### 4.1 布局（两栏）

* 顶部 Toolbar（固定）
* 左侧主工作区（滚动）
* 右侧规则栏（固定宽度，可折叠）
* 底部状态栏（可选）

#### Toolbar 必备控件

* 播放/暂停（Space）
* 播放速度（0.5x/1x/1.25x/1.5x/2x）
* 跳转：上一未确认 / 下一未确认（P / N）
* “显示频谱图” checkbox（默认 OFF）
* “确认模式” toggle（默认 OFF，防误触关键）
* 导出按钮（JSON/SRT/VTT/TXT）
* Undo/Redo（Ctrl+Z / Ctrl+Y）

#### 右侧规则栏

* Tabs：

  1. 替换规则（Replace Rules）
  2. 参数（Hyperparameters）
  3. 统计（Stats）

---

## 4.2 主工作区：时间轴条带（Stripe）

### Stripe 定义

* 每条 stripe 覆盖固定时长 `stripe_sec`（建议 10s 或 15s，可配置）
* 内容顺序（从上到下）：

  1. （可选）mel 频谱 Canvas（默认隐藏）
  2. 可点击时间轴/进度条（与音频一致）
  3. 文本区：按 span 对齐渲染（可能 1 行或多行）

### 频谱图显示规则

* 默认隐藏；勾选后显示
* 频谱图按 stripe 切片，前端只请求视口附近条带（虚拟滚动）
* 光标（竖线）随播放移动；用户点击频谱任意 x -> seek 到对应时间

---

## 4.3 文本渲染与对齐（核心）

### 4.3.1 Span 的视觉呈现

* 以时间轴为横轴，把文本 span 映射到 stripe 内的 x 区间：

  * 有 word timestamps：用 word 的 start/end 映射
  * 无 word timestamps：用 segment 的 start/end + 字符/词长度近似分配（接受“差不多对齐”）
* 每个 span 渲染为一个 `span` DOM 元素（或多个 token span），带数据属性：

  * `data-span-id`
  * `data-start-ms`, `data-end-ms`
  * `data-state`（unconfirmed/confirmed/edited/conflict）
  * `data-variant-count`

### 4.3.2 多行候选（分歧处）

* 若该时间范围内仅一个候选（所有 backends 一致）：显示单行（平静颜色）
* 若存在多个候选：显示多行（建议最多 3 行直接展示；超过 3 行时折叠成“+N more”并可展开）
* 未确认状态：候选区域整体以“红色提示”（但不要全屏大红，建议仅下划线/边框/浅背景）
* 已确认：恢复中性；或轻微绿色标识（可配置）

---

## 4.4 交互设计（提速 + 防误触）

### 4.4.1 默认单击行为（安全）

* **单击任何文本 token / span：只做 `seek + play`（或 seek + 预听）**
* 单击不会改变候选选择、不会写入确认状态

> 这是防误触的第一道门。

### 4.4.2 确认候选（必须显式意图）

提供三种方式，推荐默认方式是 **键盘**：

1. **确认模式 toggle**（Toolbar）

   * OFF：点击只试听
   * ON：点击候选行可确认（仍保留 Undo）

2. **键盘数字键选择**（推荐默认）

   * 当光标位于某个 conflict span 内（或该 span 高亮/聚焦）：

     * `1` 选择第 1 行候选
     * `2` 选择第 2 行候选
     * `3` 选择第 3 行候选（如有）
   * `Enter`：确认当前默认候选（若只有一个也可确认，用于锁定）

3. **小型显式按钮**

   * 每个 conflict span 右上角浮出微型按钮：`A/B/C`
   * 只有 hover 或聚焦时出现，避免视觉噪音

### 4.4.3 “交换/切换”语义（你提到的 single-click swap）

* 在 conflict span 上，系统维护一个 `selected_variant_id`
* “swap”是两候选情况下的快速切换：在确认模式 ON 或按快捷键 `S` 时执行
* 交换动作也会被记录为**替换规则来源**（见第 6 节）

### 4.4.4 编辑（双击不可靠，建议更安全）

双击在网页上容易误触（尤其是在密集文本），建议采用 **更明确的编辑触发**：

* `E`：编辑当前 span（最推荐）
* 或在 span 左侧出现 ✎（pencil）小图标点击进入编辑
* 若仍想支持双击：仅在“编辑模式允许”开关开启时生效

编辑 UI：

* 弹出 inline 输入框（textarea 或 contenteditable）
* Enter 保存，Esc 取消
* 保存后 span 状态变为 confirmed（或 edited-confirmed）并锁定

### 4.4.5 已确认锁定与反悔（防误触第二道门）

* confirmed span 默认锁定：

  * 点击只试听
  * 变更确认需 `Shift+数字键` 或先点“解锁确认”（toolbar 或 span 菜单）
* 所有变更都进入 undo 栈

---

## 5. 多 ASR 对齐、合并、分歧拆分（Span Graph 生成）

### 5.1 统一输入格式（每个 ASR backend 必须输出）

后端把各 ASR 的原始输出转换为统一结构：

```json
{
  "backend_id": "whisper_like",
  "segments": [
    {
      "start_ms": 1230,
      "end_ms": 5320,
      "text": "some text",
      "words": [
        {"w": "some", "start_ms": 1230, "end_ms": 1600, "conf": 0.82},
        {"w": "text", "start_ms": 1600, "end_ms": 2100, "conf": 0.55}
      ]
    }
  ]
}
```

> 备注：
>
> * 有的 ASR（例如 Whisper）通常更容易拿到 token/segment 的概率或 logprob，但不一定有“标准化 word-level confidence”。本系统允许 `conf` 缺失；缺失时 UI 不画置信度或用灰色默认。

### 5.2 对齐策略（先实现可用，再迭代精度）

**MVP 推荐：按时间窗口对齐 + 文本序列 diff**

1. 生成全局时间窗口（以 VAD 段或固定窗口为主）
2. 在每个窗口内，取各 backend 的 word 序列（无 word 时把 segment text 粗分词）
3. 选择一个“基准 backend”（默认第一个或可配置）
4. 对每个其它 backend 与基准做序列对齐（LCS / difflib / 最短编辑距离）
5. 合并为 Span Graph：

   * common span：所有 backends 在该范围一致
   * conflict span：存在 ≥2 个不同候选

### 5.3 Span Graph 输出（给前端）

```json
{
  "audio_id": "a1",
  "stripe_sec": 10,
  "spans": [
    {
      "span_id": "s_0001",
      "start_ms": 1200,
      "end_ms": 1800,
      "type": "common",
      "selected": {"text": "hello", "source_backends": ["b1","b2"]},
      "state": "unconfirmed"
    },
    {
      "span_id": "s_0002",
      "start_ms": 1800,
      "end_ms": 2600,
      "type": "conflict",
      "variants": [
        {"variant_id": "v1", "text": "John Smith", "backends": ["b1"], "avg_conf": 0.42},
        {"variant_id": "v2", "text": "Jones Smith", "backends": ["b2"], "avg_conf": 0.38}
      ],
      "selected_variant_id": "v1",
      "state": "unconfirmed"
    }
  ]
}
```

状态定义建议：

* `unconfirmed`: 未确认（红色提示）
* `confirmed`: 用户确认（锁定）
* `edited`: 用户手动编辑并保存（默认也视为 confirmed）
* `auto_applied`: 由替换规则自动改动（但仍建议保持 unconfirmed，避免自动误改后被当成真）

---

## 6. 替换规则（右侧规则栏 + 自动提炼 + 安全应用）

### 6.1 规则来源

1. **编辑产生规则**：用户把 `A -> B`（提炼最小替换片段或直接用整段）
2. **交换/选择产生规则**：用户在 conflict span 选择 `variant_i` 代替 `variant_j`

   * 这也产生 `from_text -> to_text`

### 6.2 规则结构

```json
{
  "rule_id": "r_001",
  "type": "edit" ,            // edit | swap
  "from": "Jhon",
  "to": "John",
  "min_len": 2,
  "apply_scope": "project",    // file | project
  "enabled": true,
  "created_at": 1730000000,
  "hit_count": 12,
  "last_applied_at": 1730001000
}
```

### 6.3 默认阈值与可配置项（你提到的超参数）

* `min_len_for_edit_rules` 默认 = 2

  * from 长度 < 2 的编辑规则：**不自动应用**（只能手动“应用一次”）
* `min_len_for_swap_rules` 默认 = 1

  * swap 规则允许 1 字符替换（但仍要预览 + 可撤销）
* “不触碰 confirmed”：任何规则应用时，跳过 state=confirmed/edited 的 spans
* 是否允许跨词边界替换：默认 ON（用于专有名词）
* 匹配模式：

  * 默认：**全词匹配**优先（减少误替换）
  * 可选：子串匹配（更激进，需更强预览提示）

### 6.4 应用方式（强制预览 + 可撤销）

规则栏每条规则提供按钮：

* `Preview`：展示将影响的 span 数量与样例（前 10 个）
* `Apply`：执行应用，写入 undo 栈
* `Disable`：禁用规则
* `Edit`：改规则 from/to

批量应用：

* “Apply all enabled rules” 按钮：先汇总预览 -> 再执行

### 6.5 规则应用的细粒度安全策略（防误触第三道门）

* 自动应用后的 span 不要直接变 confirmed；建议标记为 `auto_applied` 并保持红色但更轻（例如橙色虚线下划线），提示用户“这是机器改的，最好扫一眼”
* 提供“只应用到当前 stripe / 当前 VAD 段”的局部应用，避免一次改全文件

---

## 7. 置信度可视化（不加重频谱负担）

### 7.1 渲染原则

* 只在文本层做轻量提示：

  * 低置信度：点状下划线 / 更浅颜色 / 轻微背景
  * 高置信度：不强调
* 对冲突 span：

  * 让每个候选行显示一个小 “conf bar”（细条）或数值（可隐藏）
* 提供开关：`Show confidence`（默认 ON 或 OFF 由你决定）

### 7.2 置信度来源兼容

* 若 backend 提供 word conf：直接用
* 若只提供 token logprob：后端把 token 聚合成 word/片段 avg_conf（简单平均或加权）
* 若完全没有：avg_conf=null，UI 不绘制

---

## 8. 音频播放与光标同步（必须顺滑）

### 8.1 音频播放

* 使用 `<audio>` 元素播放（简单可靠）
* seek：`audio.currentTime = t_sec`
* 可选：WebAudio 做更精确/更快波形/增益控制（非必须）

### 8.2 光标同步（频谱与文本）

* 每帧（requestAnimationFrame）读取 currentTime
* 更新：

  1. 频谱 canvas 上画竖线（x = time->pixel）
  2. 文本行高亮当前 span（可选）
* 提供“跟随播放自动滚动”开关：

  * ON：光标跑出视口则自动滚动到当前 stripe
  * OFF：不滚动（防眩晕）

### 8.3 A/B 循环（提速）

* 快捷键：

  * `[` 设置循环起点 A（当前时间）
  * `]` 设置终点 B
  * `\` 开关 loop
* 未确认 span 可提供“一键 loop 该 span”（按 `L`）

---

## 9. 频谱图（mel spectrogram）生成与切片

### 9.1 后端生成策略

* 对每个 audio 生成 mel spectrogram（例如 80 mel bins）
* 生成“长图”会过宽：必须按 stripe 切成 tile 图片（PNG）
* tile 接口按需生成或预生成并缓存到磁盘

建议参数（可配置）：

* `n_mels = 80`
* `hop_length` 适中以控制横向分辨率
* 每 stripe 输出固定宽度（例如 1200px），高度（例如 200px）

### 9.2 前端加载策略

* 默认不加载任何频谱资源（因为默认隐藏）
* 勾选后：

  * 只加载视口附近 ±2 个 stripe 的 tile（虚拟滚动 + cache）
  * 滚动时释放远处 tile（避免内存爆）

---

## 10. 后端 API 规格（FastAPI）

### 10.1 基础对象

* Project：包含多个 audio 文件、backend 配置、规则、全局超参数
* Audio：音频文件 + 处理产物（转码文件、频谱缓存、ASR 输出、span graph）
* Backend：ASR 插件（可本地模型、可远程服务）

### 10.2 REST API（建议）

1. `POST /api/project/create`
2. `GET /api/project/{project_id}`
3. `POST /api/audio/upload`（multipart）
4. `GET /api/audio/{audio_id}/stream`（range 支持）
5. `POST /api/audio/{audio_id}/run_asr`（选择 backends）
6. `GET /api/audio/{audio_id}/spans`（Span Graph）
7. `POST /api/audio/{audio_id}/edit_span`（保存选择/编辑）
8. `POST /api/audio/{audio_id}/apply_rules`（带 preview_only=true/false）
9. `GET /api/audio/{audio_id}/spectrogram_tile?stripe_index=K`
10. `POST /api/audio/{audio_id}/export?format=json|srt|vtt|txt`

### 10.3 保存策略

* 所有用户动作（选择/交换/编辑/应用规则）追加到 `events.jsonl`
* 定期生成 `state.json`（快照）方便快速加载
* Undo/Redo：

  * 前端维护栈 + 后端也存事件以便跨会话恢复

---

## 11. ASR Backend 插件接口（可扩展）

### 11.1 统一 Python 接口

```python
class ASRBackend:
    backend_id: str
    display_name: str

    def transcribe(self, wav_path: str, segments: list[tuple[int,int]] | None) -> dict:
        """
        Returns unified format: {backend_id, segments:[{start_ms,end_ms,text,words:[...]}]}
        """
```

### 11.2 Backend 配置

* 支持启用/禁用
* 支持并行运行
* 支持“只跑当前 stripe / 当前未确认段”（提速）

---

## 12. 进一步提速招（强烈建议做）

### 12.1 “只看需要看的地方”模式

* Focus Mode：只显示 conflict spans + 低置信 spans，common spans 折叠为省略号
* 一键切换回完整视图

### 12.2 自动跳转策略

* `N`：跳到下一个 **未确认 conflict**（优先）
* 若没有 conflict，则跳到下一个低置信 common span（可配置阈值）

### 12.3 半自动确认（减少点击）

* 若多个 backend 一致且 avg_conf > 阈值：

  * 可自动标记为 confirmed（默认 OFF，用户可开）
* 仍保留“抽样复检”：

  * 每隔 X 秒随机停一下提醒用户听一听（可选）

### 12.4 个人词典 / 专有名词表

* 右侧规则栏旁增加 “词典”：

  * 用户可维护：人名/机构名/产品名
  * ASR 后处理时优先替换（但不碰 confirmed）
  * 也可用于高亮提示（出现词典词但被识别成别的）

---

## 13. 防误触招（务必落地）

1. **默认点击只试听，不确认**（最关键）
2. **确认模式**必须显式打开，且 UI 明显提示当前模式（例如 toolbar 小灯）
3. **已确认锁定**，改动需 Shift 或解锁
4. **大按钮/键盘优先**：避免小目标点击
5. **操作后 toast 提示**：`已选择候选 2（Ctrl+Z 撤销）`
6. **批量替换必须预览**：展示影响数量与样例
7. **自动替换后不自动 confirmed**：让用户能快速扫红/橙标确认

---

## 14. 导出与结果格式

### 14.1 导出内容

* 最终文本（按 span 的 selected 文本串起来）
* 可选带时间戳（每个 span/segment）
* 导出规则表（JSON）
* 导出审计事件（events.jsonl）

### 14.2 导出格式

* JSON（结构化，推荐）
* SRT/VTT（以 segment 或 stripe 合并为字幕块）
* TXT（纯文本）

---

## 15. 验收标准（Codex 必须满足的“完成定义”）

1. 上传音频后能播放、seek、显示时间轴
2. 至少支持 2 个 backend 的文本加载（哪怕先用 mock 也行），并能渲染：

   * 一致处单行
   * 分歧处双行
3. 单击文本只试听；不会改确认状态
4. 能用数字键 1/2 选择候选并确认，confirmed 片段锁定
5. 能编辑 span（E 进入编辑，Enter 保存，Esc 取消）
6. 右侧能看到规则列表；编辑/交换会产生规则；规则应用不会触碰 confirmed
7. 支持 Undo/Redo（至少覆盖：选择候选、编辑、应用规则）
8. 频谱图默认隐藏；勾选后按 stripe 显示并同步光标；点击频谱能 seek

---

## 16. 代码组织建议（给 codex 的落地结构）

```
app/
  main.py                # FastAPI entry
  models.py              # pydantic models: Span, Variant, Rule, Event
  storage.py             # load/save project, events, snapshots
  audio.py               # ffmpeg convert, waveform meta
  spectrogram.py         # mel compute + tile cache
  align.py               # alignment + diff -> span graph
  backends/
    base.py
    whisper_like.py
    funasr_like.py
  static/
    index.html
    app.js
    styles.css
  projects/
    {project_id}/
      project.json
      audio/
      cache/
      events.jsonl
      state.json
```

---

如果你愿意进一步把“single-click swap”保持为真的单击行为，也可以，但我强烈建议把它放到**确认模式 ON** 或 `S` 快捷键里，否则误触成本很高。上面这份 spec 的交互分层（试听 vs 确认）基本能把“快”和“稳”同时拿到。
好的。

