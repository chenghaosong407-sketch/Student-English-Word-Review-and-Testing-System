# -*- coding: utf-8 -*-
"""端到端冒烟测试：教师完整流程 + 学生完整流程"""
import json
import re
import urllib.request
import http.cookiejar

BASE = "http://localhost:5000"
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def get(path):
    r = opener.open(BASE + path)
    return r.status, r.read().decode()


def post(path, data, is_json=False):
    if is_json:
        req = urllib.request.Request(BASE + path, data=json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
    else:
        body = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in data.items())
        req = urllib.request.Request(BASE + path, data=body.encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    r = opener.open(req)
    return r.status, r.read().decode()


import urllib.parse

failures = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  <-- {detail}"))
    if not cond:
        failures.append(name)


# ---- 未登录访问后台应跳登录 ----
s, body = get("/admin")
check("admin redirects to login when logged out", "登录" in body)

# ---- 登录 ----
s, body = post("/admin/login", {"username": "admin", "password": "admin123"})
check("teacher login", "班级" in body or "新建班级" in body)

# ---- 建班级 ----
s, body = post("/admin/class/add", {"name": "高二(1)班", "level": "高中",
                                    "textbook": "译林版(2020) 必修第三册"})
check("create class", "高二(1)班" in body)
m = re.findall(r'/admin/class/(\d+)"', body)
class_id = m[-1]
codes = re.findall(r'code-badge">([A-Z0-9]{6})<', body)
check("class code generated", len(codes) >= 1)

# ---- 建课次 ----
s, body = post(f"/admin/class/{class_id}/lesson/add",
               {"title": "第1次课 Unit1 词汇", "note": "7月4日"})
check("create lesson", "批量录入" in body)
lesson_id = re.search(r"/admin/lesson/(\d+)/import", body).group(1)

# ---- 批量导入（| 分隔 + Tab 分隔 + 缺音标 + 错误行）----
text = """achieve | əˈtʃiːv | v. 实现；达到 | achieve one's dream 实现梦想 | achievement n. 成就
memory || n. 记忆；记忆力 | in memory of 为纪念…
improve\tɪmˈpruːv\tv. 改进；提高\timprove on 改进
justoneword
effort | ˈefət | n. 努力 | make an effort to do sth 努力做某事
challenge | ˈtʃælɪndʒ | n.&v. 挑战 | face the challenge 面对挑战
"""
s, body = post(f"/admin/lesson/{lesson_id}/import", {"text": text})
check("bulk import 5 words", "成功导入 5 个单词" in body, body[:300])
check("bad line reported", "justoneword" in body)
check("phonetic auto-wrapped", "/ɪmˈpruːv/" in body)

# ---- 学生端 API ----
class_page_status, class_page = get(f"/admin/class/{class_id}")
code = re.search(r'code-badge">([A-Z0-9]{6})<', class_page).group(1)
s, body = get(f"/api/lesson/{lesson_id}/words?code={code}")
words = json.loads(body)
check("student words API", len(words) == 5 and words[0]["word"] == "achieve")

# wrong code should be 403
try:
    s, _ = get(f"/api/lesson/{lesson_id}/words?code=XXXXXX")
    check("wrong code rejected", False, "expected 403")
except urllib.error.HTTPError as e:
    check("wrong code rejected", e.code == 403)

# ---- 学生页面 ----
s, body = get(f"/s/{code}")
check("student lessons page", "第1次课 Unit1 词汇" in body)
s, body = get(f"/s/{code}/lesson/{lesson_id}")
check("student lesson page", "复习模式" in body and "检测模式" in body)
s, body = get(f"/s/{code}/lesson/{lesson_id}/review")
check("review page", "自动发音" in body)
s, body = get(f"/s/{code}/lesson/{lesson_id}/quiz")
check("quiz page", "stage" in body)

# ---- 提交成绩 ----
s, body = post("/api/quiz_record", {
    "code": code, "lesson_id": int(lesson_id), "student_name": "张小明",
    "modes": "看词选义+听音拼写", "score": 4, "total": 5,
    "wrong_words": ["memory"], "duration_sec": 95}, is_json=True)
check("submit quiz record", json.loads(body)["ok"])
post("/api/quiz_record", {
    "code": code, "lesson_id": int(lesson_id), "student_name": "李小红",
    "modes": "看词选义", "score": 3, "total": 5,
    "wrong_words": ["memory", "achieve"], "duration_sec": 120}, is_json=True)

# ---- 教师查看成绩 ----
s, body = get(f"/admin/class/{class_id}/results")
check("results page shows records", "张小明" in body and "李小红" in body)
check("wrong-word ranking", "memory ×2" in body, body[body.find("高频"):body.find("高频")+400] if "高频" in body else "no ranking")
check("score percent", "4/5 · 80%" in body)

# ---- 按课次筛选 ----
s, body = get(f"/admin/class/{class_id}/results?lesson_id={lesson_id}")
check("filter by lesson", "张小明" in body)

# ---- 编辑单词 ----
word_id = words[1]["id"]
s, body = post(f"/admin/word/{word_id}/edit",
               {"word": "memory", "phonetic": "/ˈmeməri/", "meaning": "n. 记忆；回忆",
                "phrases": "in memory of 为纪念…", "usage": ""})
check("edit word", "记忆；回忆" in body)

# ---- 修改密码流程（改回去）----
s, body = post("/admin/password", {"old_password": "admin123", "new_password": "test456789"})
check("change password", "密码已修改" in body)
s, body = post("/admin/password", {"old_password": "test456789", "new_password": "admin123"})
check("change password back", "密码已修改" in body)

print()
print("FAILED:" if failures else "ALL TESTS PASSED", failures if failures else "")
