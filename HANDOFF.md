# 项目交接文档 · 学生单词复习检测系统

> 这份文档给「接手本项目的人或新的 AI 智能体」看。读完即可立刻上手继续开发，
> 无需重新理解需求。配合同目录的 `README.md`（面向使用者）一起看。

---

## 1. 一句话概括

面向英语教学的轻量单词系统：**教师在后台按「课次」批量录入单词，学生用手机点开班级链接就能复习和检测，成绩自动汇总回教师后台**。技术上是 **Flask + SQLite 单文件后端 + 手机优先的 H5 网页前端**，零配置、一条命令即可运行。

适配江苏教材体系：初中=牛津译林版，高中=译林版(2020)必修/选择性必修（已联网核实）。也支持任意自定义教材。

---

## 2. 需求来源与关键决策（为什么这么做）

原始诉求（用户口述要点）：
- 教师后台录入词汇，按「每次课」组织
- 学生端要 C 端形式 —— **考虑过微信小程序，最终选 H5 网页**
- 复习 + 检测掌握度：词义、相关短语、重点用法
- **分层**：初中 / 高中（江苏，译林版）
- 检测时给**发音提示 + 音标**，既能练又能听
- 教师端是个录入窗口，按课次填单词
- 可分不同年级/班级，老师把某班的词录进去
- 后续再扩展成**多名教师共用**的系统

已拍板的设计决策：
| 决策点 | 结论 | 理由 |
|---|---|---|
| 学生端形态 | **H5 网页**（非小程序） | 小程序要主体注册+审核，周期长；H5 发微信群点开即用，零安装。后端是通用 JSON API，将来升级小程序可直接复用 |
| 发音方案 | 有道词典真人发音 `dict.youdao.com/dictvoice`，失败降级浏览器 TTS | 国内秒开、覆盖全、免 key；支持英/美音切换 |
| 数据库 | SQLite 单文件 | 零配置，教师个人/小机构够用；备份只需拷 `data/` |
| 学生身份 | 只存姓名到 localStorage，无需注册登录 | 降低使用门槛；成绩用「班级+课次+姓名」归集 |
| 多教师 | **数据结构已预留**（`teachers` 表 + `classes.teacher_id`），当前单管理员 | 先跑通单教师，扩展时不改表结构 |

---

## 3. 目录结构与文件职责

```
Student-English-Word-Review-and-Testing-System/
├── app.py                    # 全部后端逻辑（路由/数据库/导入解析），单文件约 500 行
├── requirements.txt          # 仅 flask
├── README.md                 # 使用说明（部署、录入格式、路线图）
├── HANDOFF.md                # 本文件
├── .gitignore                # 忽略 data/、__pycache__ 等
├── static/
│   ├── style.css             # 全部样式（手机优先，含闪卡/测验/后台表格）
│   └── audio.js              # 发音(有道+TTS)、英美音切换、学生姓名、洗牌、HTML转义、发音按钮事件委托
└── templates/
    ├── base.html             # 母版：顶栏 + flash 消息 + favicon
    ├── admin/                # 教师后台
    │   ├── login.html        # 登录
    │   ├── dashboard.html    # 班级列表 + 新建班级（教材联想）
    │   ├── class.html        # 单班级：班级码/链接 + 课次管理
    │   ├── lesson.html       # 单课次：批量导入 + 单词表
    │   ├── word_edit.html    # 编辑单个单词
    │   ├── results.html      # 检测成绩汇总 + 高频错词榜
    │   └── password.html     # 改密码
    └── student/              # 学生端
        ├── index.html        # 首页：输班级码 + 班级列表（按学段分组）
        ├── lessons.html      # 某班的课次列表
        ├── lesson.html       # 单课次入口：复习/检测两个按钮
        ├── review.html       # 复习模式（闪卡，纯前端 JS 驱动）
        └── quiz.html         # 检测模式（五种题型，纯前端 JS 驱动）
```

---

## 4. 数据模型（SQLite，见 `app.py` 里 `SCHEMA`）

```
teachers(id, username, password_hash, display_name, created_at)
classes(id, teacher_id→teachers, name, level['初中'/'高中'/'其他'], textbook, code[6位唯一], created_at)
lessons(id, class_id→classes[ON DELETE CASCADE], title, note, position, created_at)
words(id, lesson_id→lessons[CASCADE], word, phonetic, meaning, phrases, usage, position)
quiz_records(id, class_id, lesson_id, student_name, modes, score, total, wrong_words[JSON数组], duration_sec, created_at)
```

关系：一个教师→多班级→多课次→多单词；学生每次交卷写一条 `quiz_records`（`wrong_words` 存错词 JSON）。
`PRAGMA foreign_keys=ON` 已开，删班级/课次会级联删子数据。

---

## 5. 路由地图（app.py）

**学生端（无需登录）**
- `GET  /`                                 首页（班级码 + 分层班级列表）
- `POST /enter`                            提交班级码跳转
- `GET  /s/<code>`                         班级的课次列表
- `GET  /s/<code>/lesson/<id>`             课次入口
- `GET  /s/<code>/lesson/<id>/review`      复习页
- `GET  /s/<code>/lesson/<id>/quiz`        检测页
- `GET  /api/lesson/<id>/words?code=`      取本课单词 JSON（校验 code，否则 403）
- `POST /api/quiz_record`                  上报成绩（JSON）

**教师后台（`@login_required`）**
- `GET/POST /admin/login`、`/admin/logout`
- `GET  /admin`                            仪表盘（班级列表+统计）
- `POST /admin/class/add`、`/admin/class/<id>/delete`
- `GET  /admin/class/<id>`                 课次管理
- `POST /admin/class/<id>/lesson/add`、`/admin/lesson/<id>/delete`
- `GET  /admin/lesson/<id>`               单词管理
- `POST /admin/lesson/<id>/import`         批量导入
- `GET/POST /admin/word/<id>/edit`、`POST /admin/word/<id>/delete`
- `GET  /admin/class/<id>/results`         成绩（可 `?lesson_id=` 筛选）
- `GET/POST /admin/password`

---

## 6. 关键实现细节（改代码前必看）

- **批量导入解析** `parse_import_lines()`（app.py）：每行一词，`|`（或全角`｜`）或 `Tab` 分隔，字段序 `单词|音标|词义|短语|用法`，只有单词+词义必填；能识别「漏写音标」（音标位是中文时自动前移）；音标自动补 `/.../`。返回 `(词条, 错误行)`。
- **发音** `static/audio.js` `playWord(word, accent)`：`type=1`英音/`type=2`美音，存 localStorage；`onerror`→`ttsSpeak()` 降级。
- **发音按钮**：统一用 `audioBtn(word,label,style)` 生成 `<button class=audio-btn data-word=...>`，由 audio.js 里 **capture 阶段的全局 click 监听** 处理并 `stopPropagation`——这样闪卡上的发音按钮点了不会连带把卡片翻面。**新增发音按钮务必用 `audioBtn()`，别写内联 onclick。**
- **复习模式** `review.html`：`queue` 队列驱动，标「不认识」的词 `splice` 回队列靠后位置循环，直到全部「认识」。纯前端。
- **检测模式** `quiz.html`：五题型 `mc_e2c/mc_c2e/listen_spell/mean_spell/phrase`；选项干扰项从同课其他词随机取；短语填空 `phraseBlank()` 仅在短语里能整词匹配到该词时才出；拼写不区分大小写；交卷 `POST /api/quiz_record` 且本地展示错词回顾。
- **成绩百分比/错词榜**：`results.html` 用 Jinja 过滤器 `fromjson`（app.py 里注册）解析 `wrong_words`；高频错词榜在 `admin_results()` 用 Counter 统计。
- **首次启动** `init_db()` 自动建库 + 建一个「示例班级」（含 8 个示例词），跑通流程后可在后台删。

---

## 7. 如何运行 / 验证

```bash
pip install flask
python app.py                 # → http://localhost:5000  ；后台 /admin  admin/admin123
# 可用环境变量：PORT、ADMIN_PASSWORD、FLASK_DEBUG=1
```

测试脚本在 `tests/`（打包时一并附上）：
- `smoke_test.py` —— 纯 HTTP 端到端（22 项：登录/建班/建课/导入/API/成绩/错词榜/改密…）。跑法：`no_proxy=localhost python3 tests/smoke_test.py`（需先启动服务）
- `browser_test.js` —— Playwright 真浏览器全流程（复习循环→答题→成绩到账，校验发音按钮不翻卡、无 JS 报错）。跑法：`node tests/browser_test.js`（需 `npm i playwright-core`，并把 `executablePath` 指向本机 Chromium）

上次验证：**两套测试全绿，无 JS 报错。**

---

## 8. 部署（给学生外网访问）

```bash
pip install flask gunicorn
gunicorn -w 2 -b 0.0.0.0:5000 app:app
```
再 Nginx 反代 + 域名 + HTTPS（微信内打开建议 HTTPS）。数据全在 `data/`，备份该目录即可。

---

## 9. 路线图 / 下一步（按优先级）

1. **多教师账号**（数据已预留 `teacher_id`）：加教师注册/管理、后台按 `teacher_id` 过滤班级、`login_required` 里带上归属校验。
2. 学生**错词本** / 遗忘曲线跨课次复习（可基于 `quiz_records.wrong_words` 聚合）。
3. 成绩**导出 Excel**（教师批改留档）。
4. 单词**乱序/防截屏**、限时检测等考试化选项。
5. 微信小程序壳（复用现有 `/api/*`）。

⚠️ 已知可改进点（非阻断）：当前学生成绩以「姓名字符串」归集，同名会混；上多教师时建议引入学生标识或让教师核对花名册。

---

## 10. Git

- 远程分支：`claude/wonderful-wright-0uw1w2`（已推送）
- 提交：见 git log，首个功能提交含完整实现。
- `data/`（含 SQLite 库、secret key）在 `.gitignore` 中，不入库。
