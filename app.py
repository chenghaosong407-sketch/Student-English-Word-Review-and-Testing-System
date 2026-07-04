# -*- coding: utf-8 -*-
"""学生单词复习检测系统 — 教师后台 + 学生端(H5)

运行: python app.py  (默认 http://0.0.0.0:5000)
教师后台: /admin  默认账号 admin / admin123 (登录后请在后台修改密码)
学生端:   /       学生凭班级码或班级链接进入
"""
import json
import os
import random
import re
import sqlite3
import string
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "vocab.db")
SECRET_PATH = os.path.join(DATA_DIR, ".secret_key")

os.makedirs(DATA_DIR, exist_ok=True)


def _load_secret():
    if os.path.exists(SECRET_PATH):
        with open(SECRET_PATH) as f:
            return f.read().strip()
    key = "".join(random.choices(string.ascii_letters + string.digits, k=48))
    with open(SECRET_PATH, "w") as f:
        f.write(key)
    return key


app = Flask(__name__)
app.secret_key = _load_secret()


@app.template_filter("fromjson")
def fromjson_filter(s):
    try:
        return json.loads(s or "[]")
    except (ValueError, TypeError):
        return []

# 教材版本建议（江苏地区，译林出版社）
TEXTBOOK_SUGGESTIONS = {
    "初中": [f"牛津译林版 {g}{t}" for g in ("七年级", "八年级", "九年级") for t in ("上册", "下册")],
    "高中": ["译林版(2020) 必修第一册", "译林版(2020) 必修第二册", "译林版(2020) 必修第三册",
           "译林版(2020) 选择性必修第一册", "译林版(2020) 选择性必修第二册",
           "译林版(2020) 选择性必修第三册", "译林版(2020) 选择性必修第四册"],
    "其他": [],
}
LEVELS = ["初中", "高中", "其他"]


# ---------------------------------------------------------------- 数据库
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS teachers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT DEFAULT '',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id INTEGER NOT NULL DEFAULT 1 REFERENCES teachers(id),
    name TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT '初中',
    textbook TEXT DEFAULT '',
    code TEXT UNIQUE NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    note TEXT DEFAULT '',
    position INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    word TEXT NOT NULL,
    phonetic TEXT DEFAULT '',
    meaning TEXT NOT NULL,
    phrases TEXT DEFAULT '',
    usage TEXT DEFAULT '',
    position INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS quiz_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id INTEGER REFERENCES classes(id) ON DELETE CASCADE,
    lesson_id INTEGER REFERENCES lessons(id) ON DELETE CASCADE,
    student_name TEXT NOT NULL,
    modes TEXT DEFAULT '',
    score INTEGER NOT NULL,
    total INTEGER NOT NULL,
    wrong_words TEXT DEFAULT '[]',
    duration_sec INTEGER DEFAULT 0,
    created_at TEXT
);
"""


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def gen_class_code(db):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉易混淆字符
    while True:
        code = "".join(random.choices(alphabet, k=6))
        if not db.execute("SELECT 1 FROM classes WHERE code=?", (code,)).fetchone():
            return code


DEMO_WORDS = [
    ("grammar", "/ˈɡræmə(r)/", "n. 语法",
     "grammar rules 语法规则", "There are some grammar mistakes in your writing. 你的作文里有一些语法错误。"),
    ("vocabulary", "/vəˈkæbjələri/", "n. 词汇；词汇量",
     "enlarge one's vocabulary 扩大词汇量", ""),
    ("pronounce", "/prəˈnaʊns/", "v. 发音",
     "pronounce the word correctly 正确读出这个单词", "名词形式为 pronunciation。"),
    ("improve", "/ɪmˈpruːv/", "v. 改进；提高",
     "improve on/upon 改进；superior to 优于", "improve 后直接接宾语：improve your English。"),
    ("memory", "/ˈmeməri/", "n. 记忆；记忆力",
     "in memory of 为纪念…；have a good memory 记忆力好", ""),
    ("review", "/rɪˈvjuː/", "v.&n. 复习；回顾",
     "review the lesson 复习功课", "review 也可表示\"评论\"，如 book review 书评。"),
    ("effort", "/ˈefət/", "n. 努力",
     "make an effort to do sth 努力做某事；spare no effort 不遗余力", ""),
    ("achieve", "/əˈtʃiːv/", "v. 实现；达到",
     "achieve one's dream/goal 实现梦想/目标", "achievement n. 成就。"),
]


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    cur = db.execute("SELECT COUNT(*) FROM teachers")
    if cur.fetchone()[0] == 0:
        db.execute(
            "INSERT INTO teachers (username, password_hash, display_name, created_at) VALUES (?,?,?,?)",
            ("admin", generate_password_hash(os.environ.get("ADMIN_PASSWORD", "admin123")),
             "管理员", now_str()))
        # 示例班级，便于第一次打开就能看到完整流程，可在后台删除
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        code = "".join(random.choices(alphabet, k=6))
        db.execute(
            "INSERT INTO classes (teacher_id, name, level, textbook, code, created_at) VALUES (1,?,?,?,?,?)",
            ("示例班级（可删除）", "初中", "牛津译林版 七年级上册", code, now_str()))
        class_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.execute(
            "INSERT INTO lessons (class_id, title, note, position, created_at) VALUES (?,?,?,?,?)",
            (class_id, "第1次课 · 示例词汇", "演示用，展示复习和检测的完整流程", 1, now_str()))
        lesson_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        for i, (w, p, m, ph, u) in enumerate(DEMO_WORDS):
            db.execute(
                "INSERT INTO words (lesson_id, word, phonetic, meaning, phrases, usage, position)"
                " VALUES (?,?,?,?,?,?,?)", (lesson_id, w, p, m, ph, u, i))
    db.commit()
    db.close()


# ---------------------------------------------------------------- 工具
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("teacher_id"):
            return redirect(url_for("admin_login", next=request.path))
        return f(*args, **kwargs)
    return wrapper


def get_class_or_404(class_id):
    row = get_db().execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone()
    if not row:
        abort(404)
    return row


def get_lesson_or_404(lesson_id):
    row = get_db().execute(
        "SELECT l.*, c.name AS class_name, c.code AS class_code, c.id AS cid"
        " FROM lessons l JOIN classes c ON c.id = l.class_id WHERE l.id=?",
        (lesson_id,)).fetchone()
    if not row:
        abort(404)
    return row


def parse_import_lines(text):
    """解析批量导入文本。

    每行一个单词，字段用 | 或 Tab 分隔（兼容 Excel 直接粘贴）：
        单词 | 音标 | 词义 | 短语 | 用法/例句
    只有"单词"和"词义"必填。返回 (词条列表, 错误行列表)。
    """
    items, errors = [], []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if "\t" in line:
            parts = line.split("\t")
        else:
            parts = re.split(r"[|｜]", line)
        parts = [p.strip() for p in parts]
        parts += [""] * (5 - len(parts))
        word, phonetic, meaning, phrases, usage = parts[:5]
        # 常见错误：忘写音标，两段式 "word 词义"（音标位是中文）
        if meaning == "" and re.search(r"[一-鿿]", phonetic):
            phonetic, meaning = "", phonetic
        if not word or not meaning:
            errors.append(f"第 {lineno} 行缺少单词或词义：{raw.strip()}")
            continue
        if phonetic and not phonetic.startswith("/"):
            phonetic = f"/{phonetic.strip('/[]')}/"
        items.append((word, phonetic, meaning, phrases, usage))
    return items, errors


# ================================================================ 学生端
@app.route("/")
def student_index():
    db = get_db()
    classes = db.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM lessons WHERE class_id=c.id) AS lesson_count"
        " FROM classes c ORDER BY c.level, c.name").fetchall()
    grouped = {}
    for c in classes:
        grouped.setdefault(c["level"], []).append(c)
    return render_template("student/index.html", grouped=grouped, levels=LEVELS)


@app.route("/enter", methods=["POST"])
def student_enter():
    code = request.form.get("code", "").strip().upper()
    row = get_db().execute("SELECT code FROM classes WHERE code=?", (code,)).fetchone()
    if not row:
        flash("班级码不存在，请核对后重试")
        return redirect(url_for("student_index"))
    return redirect(url_for("student_lessons", code=row["code"]))


def get_class_by_code(code):
    row = get_db().execute("SELECT * FROM classes WHERE code=?", (code.upper(),)).fetchone()
    if not row:
        abort(404)
    return row


@app.route("/s/<code>")
def student_lessons(code):
    cls = get_class_by_code(code)
    lessons = get_db().execute(
        "SELECT l.*, (SELECT COUNT(*) FROM words WHERE lesson_id=l.id) AS word_count"
        " FROM lessons l WHERE l.class_id=? ORDER BY l.position DESC, l.id DESC",
        (cls["id"],)).fetchall()
    return render_template("student/lessons.html", cls=cls, lessons=lessons)


@app.route("/s/<code>/lesson/<int:lesson_id>")
def student_lesson(code, lesson_id):
    cls = get_class_by_code(code)
    lesson = get_lesson_or_404(lesson_id)
    if lesson["class_id"] != cls["id"]:
        abort(404)
    word_count = get_db().execute(
        "SELECT COUNT(*) FROM words WHERE lesson_id=?", (lesson_id,)).fetchone()[0]
    return render_template("student/lesson.html", cls=cls, lesson=lesson, word_count=word_count)


@app.route("/s/<code>/lesson/<int:lesson_id>/review")
def student_review(code, lesson_id):
    cls = get_class_by_code(code)
    lesson = get_lesson_or_404(lesson_id)
    if lesson["class_id"] != cls["id"]:
        abort(404)
    return render_template("student/review.html", cls=cls, lesson=lesson)


@app.route("/s/<code>/lesson/<int:lesson_id>/quiz")
def student_quiz(code, lesson_id):
    cls = get_class_by_code(code)
    lesson = get_lesson_or_404(lesson_id)
    if lesson["class_id"] != cls["id"]:
        abort(404)
    return render_template("student/quiz.html", cls=cls, lesson=lesson)


@app.route("/api/lesson/<int:lesson_id>/words")
def api_lesson_words(lesson_id):
    code = request.args.get("code", "").upper()
    lesson = get_lesson_or_404(lesson_id)
    if lesson["class_code"] != code:
        abort(403)
    rows = get_db().execute(
        "SELECT id, word, phonetic, meaning, phrases, usage FROM words"
        " WHERE lesson_id=? ORDER BY position, id", (lesson_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/quiz_record", methods=["POST"])
def api_quiz_record():
    data = request.get_json(silent=True) or {}
    code = str(data.get("code", "")).upper()
    lesson_id = data.get("lesson_id")
    name = str(data.get("student_name", "")).strip()[:30]
    if not (code and lesson_id and name):
        return jsonify({"ok": False, "msg": "参数不完整"}), 400
    lesson = get_db().execute(
        "SELECT l.id, l.class_id, c.code FROM lessons l JOIN classes c ON c.id=l.class_id"
        " WHERE l.id=?", (lesson_id,)).fetchone()
    if not lesson or lesson["code"] != code:
        return jsonify({"ok": False, "msg": "课次不存在"}), 404
    wrong = data.get("wrong_words") or []
    if not isinstance(wrong, list):
        wrong = []
    wrong = [str(w)[:60] for w in wrong][:200]
    db = get_db()
    db.execute(
        "INSERT INTO quiz_records (class_id, lesson_id, student_name, modes, score, total,"
        " wrong_words, duration_sec, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (lesson["class_id"], lesson["id"], name, str(data.get("modes", ""))[:100],
         int(data.get("score", 0)), int(data.get("total", 0)),
         json.dumps(wrong, ensure_ascii=False), int(data.get("duration_sec", 0)), now_str()))
    db.commit()
    return jsonify({"ok": True})


# ================================================================ 教师后台
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = get_db().execute("SELECT * FROM teachers WHERE username=?", (username,)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session["teacher_id"] = row["id"]
            session["teacher_name"] = row["display_name"] or row["username"]
            return redirect(request.args.get("next") or url_for("admin_dashboard"))
        flash("用户名或密码错误")
    return render_template("admin/login.html")


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/admin")
@login_required
def admin_dashboard():
    db = get_db()
    classes = db.execute(
        "SELECT c.*,"
        " (SELECT COUNT(*) FROM lessons WHERE class_id=c.id) AS lesson_count,"
        " (SELECT COUNT(*) FROM words w JOIN lessons l ON l.id=w.lesson_id"
        "   WHERE l.class_id=c.id) AS word_count,"
        " (SELECT COUNT(*) FROM quiz_records WHERE class_id=c.id) AS record_count"
        " FROM classes c ORDER BY c.level, c.name").fetchall()
    return render_template("admin/dashboard.html", classes=classes, levels=LEVELS,
                           textbook_suggestions=TEXTBOOK_SUGGESTIONS)


@app.route("/admin/class/add", methods=["POST"])
@login_required
def admin_class_add():
    name = request.form.get("name", "").strip()
    level = request.form.get("level", "初中")
    textbook = request.form.get("textbook", "").strip()
    if not name:
        flash("请填写班级名称")
        return redirect(url_for("admin_dashboard"))
    if level not in LEVELS:
        level = "其他"
    db = get_db()
    db.execute(
        "INSERT INTO classes (teacher_id, name, level, textbook, code, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (session["teacher_id"], name, level, textbook, gen_class_code(db), now_str()))
    db.commit()
    flash(f"班级「{name}」创建成功")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/class/<int:class_id>/delete", methods=["POST"])
@login_required
def admin_class_delete(class_id):
    cls = get_class_or_404(class_id)
    db = get_db()
    db.execute("DELETE FROM classes WHERE id=?", (class_id,))
    db.commit()
    flash(f"班级「{cls['name']}」已删除")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/class/<int:class_id>")
@login_required
def admin_class(class_id):
    cls = get_class_or_404(class_id)
    lessons = get_db().execute(
        "SELECT l.*,"
        " (SELECT COUNT(*) FROM words WHERE lesson_id=l.id) AS word_count,"
        " (SELECT COUNT(*) FROM quiz_records WHERE lesson_id=l.id) AS record_count"
        " FROM lessons l WHERE l.class_id=? ORDER BY l.position DESC, l.id DESC",
        (class_id,)).fetchall()
    return render_template("admin/class.html", cls=cls, lessons=lessons)


@app.route("/admin/class/<int:class_id>/lesson/add", methods=["POST"])
@login_required
def admin_lesson_add(class_id):
    get_class_or_404(class_id)
    title = request.form.get("title", "").strip()
    note = request.form.get("note", "").strip()
    if not title:
        flash("请填写课次名称")
        return redirect(url_for("admin_class", class_id=class_id))
    db = get_db()
    pos = db.execute("SELECT COALESCE(MAX(position),0)+1 FROM lessons WHERE class_id=?",
                     (class_id,)).fetchone()[0]
    db.execute("INSERT INTO lessons (class_id, title, note, position, created_at) VALUES (?,?,?,?,?)",
               (class_id, title, note, pos, now_str()))
    lesson_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.commit()
    return redirect(url_for("admin_lesson", lesson_id=lesson_id))


@app.route("/admin/lesson/<int:lesson_id>")
@login_required
def admin_lesson(lesson_id):
    lesson = get_lesson_or_404(lesson_id)
    words = get_db().execute(
        "SELECT * FROM words WHERE lesson_id=? ORDER BY position, id", (lesson_id,)).fetchall()
    return render_template("admin/lesson.html", lesson=lesson, words=words)


@app.route("/admin/lesson/<int:lesson_id>/delete", methods=["POST"])
@login_required
def admin_lesson_delete(lesson_id):
    lesson = get_lesson_or_404(lesson_id)
    db = get_db()
    db.execute("DELETE FROM lessons WHERE id=?", (lesson_id,))
    db.commit()
    flash(f"课次「{lesson['title']}」已删除")
    return redirect(url_for("admin_class", class_id=lesson["class_id"]))


@app.route("/admin/lesson/<int:lesson_id>/import", methods=["POST"])
@login_required
def admin_lesson_import(lesson_id):
    get_lesson_or_404(lesson_id)
    text = request.form.get("text", "")
    items, errors = parse_import_lines(text)
    db = get_db()
    pos = db.execute("SELECT COALESCE(MAX(position),0)+1 FROM words WHERE lesson_id=?",
                     (lesson_id,)).fetchone()[0]
    for i, (word, phonetic, meaning, phrases, usage) in enumerate(items):
        db.execute(
            "INSERT INTO words (lesson_id, word, phonetic, meaning, phrases, usage, position)"
            " VALUES (?,?,?,?,?,?,?)",
            (lesson_id, word, phonetic, meaning, phrases, usage, pos + i))
    db.commit()
    msg = f"成功导入 {len(items)} 个单词"
    if errors:
        msg += "；以下行未导入 —— " + "；".join(errors[:5])
    flash(msg)
    return redirect(url_for("admin_lesson", lesson_id=lesson_id))


@app.route("/admin/word/<int:word_id>/edit", methods=["GET", "POST"])
@login_required
def admin_word_edit(word_id):
    db = get_db()
    word = db.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()
    if not word:
        abort(404)
    if request.method == "POST":
        fields = {k: request.form.get(k, "").strip()
                  for k in ("word", "phonetic", "meaning", "phrases", "usage")}
        if not fields["word"] or not fields["meaning"]:
            flash("单词和词义为必填项")
        else:
            db.execute(
                "UPDATE words SET word=?, phonetic=?, meaning=?, phrases=?, usage=? WHERE id=?",
                (fields["word"], fields["phonetic"], fields["meaning"],
                 fields["phrases"], fields["usage"], word_id))
            db.commit()
            return redirect(url_for("admin_lesson", lesson_id=word["lesson_id"]))
    return render_template("admin/word_edit.html", word=word)


@app.route("/admin/word/<int:word_id>/delete", methods=["POST"])
@login_required
def admin_word_delete(word_id):
    db = get_db()
    word = db.execute("SELECT * FROM words WHERE id=?", (word_id,)).fetchone()
    if not word:
        abort(404)
    db.execute("DELETE FROM words WHERE id=?", (word_id,))
    db.commit()
    return redirect(url_for("admin_lesson", lesson_id=word["lesson_id"]))


@app.route("/admin/class/<int:class_id>/results")
@login_required
def admin_results(class_id):
    cls = get_class_or_404(class_id)
    db = get_db()
    lesson_id = request.args.get("lesson_id", type=int)
    lessons = db.execute(
        "SELECT id, title FROM lessons WHERE class_id=? ORDER BY position DESC, id DESC",
        (class_id,)).fetchall()
    sql = ("SELECT r.*, l.title AS lesson_title FROM quiz_records r"
           " LEFT JOIN lessons l ON l.id = r.lesson_id WHERE r.class_id=?")
    params = [class_id]
    if lesson_id:
        sql += " AND r.lesson_id=?"
        params.append(lesson_id)
    sql += " ORDER BY r.id DESC LIMIT 300"
    records = db.execute(sql, params).fetchall()

    # 高频错词统计
    wrong_counter = {}
    for r in records:
        try:
            for w in json.loads(r["wrong_words"] or "[]"):
                wrong_counter[w] = wrong_counter.get(w, 0) + 1
        except (ValueError, TypeError):
            pass
    top_wrong = sorted(wrong_counter.items(), key=lambda kv: -kv[1])[:20]
    return render_template("admin/results.html", cls=cls, lessons=lessons,
                           records=records, top_wrong=top_wrong,
                           current_lesson_id=lesson_id)


@app.route("/admin/password", methods=["GET", "POST"])
@login_required
def admin_password():
    if request.method == "POST":
        old = request.form.get("old_password", "")
        new = request.form.get("new_password", "")
        db = get_db()
        row = db.execute("SELECT * FROM teachers WHERE id=?", (session["teacher_id"],)).fetchone()
        if not check_password_hash(row["password_hash"], old):
            flash("原密码错误")
        elif len(new) < 6:
            flash("新密码至少 6 位")
        else:
            db.execute("UPDATE teachers SET password_hash=? WHERE id=?",
                       (generate_password_hash(new), row["id"]))
            db.commit()
            flash("密码已修改")
            return redirect(url_for("admin_dashboard"))
    return render_template("admin/password.html")


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
