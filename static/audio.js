/* 单词发音：优先用有道词典真人发音（国内快、覆盖全），失败降级为浏览器 TTS。
 * 口音偏好存 localStorage：1 = 英音，2 = 美音 */
function getAccent() {
  return localStorage.getItem('vocab_accent') === '1' ? 1 : 2;
}
function setAccent(a) {
  localStorage.setItem('vocab_accent', String(a));
}
function playWord(word, accent) {
  if (!word) return;
  var type = accent || getAccent();
  var audio = new Audio('https://dict.youdao.com/dictvoice?audio=' +
                        encodeURIComponent(word) + '&type=' + type);
  audio.onerror = function () { ttsSpeak(word); };
  var p = audio.play();
  if (p && p.catch) p.catch(function () { ttsSpeak(word); });
}
function ttsSpeak(word) {
  if (!('speechSynthesis' in window)) return;
  var u = new SpeechSynthesisUtterance(word);
  u.lang = getAccent() === 1 ? 'en-GB' : 'en-US';
  u.rate = 0.9;
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}

/* 学生姓名存 localStorage，检测提交成绩时使用 */
function getStudentName() {
  return (localStorage.getItem('vocab_student_name') || '').trim();
}
function ensureStudentName() {
  var name = getStudentName();
  while (!name) {
    name = (prompt('请输入你的姓名（用于记录成绩）') || '').trim();
    if (name === null) break;
  }
  if (name) localStorage.setItem('vocab_student_name', name);
  return name;
}

/* Fisher-Yates 洗牌 */
function shuffle(arr) {
  var a = arr.slice();
  for (var i = a.length - 1; i > 0; i--) {
    var j = Math.floor(Math.random() * (i + 1));
    var t = a[i]; a[i] = a[j]; a[j] = t;
  }
  return a;
}

function escapeHtml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/* 生成发音按钮 HTML；点击由下面的全局监听统一处理（capture 阶段，
 * 避免闪卡等父元素的点击事件被一并触发） */
function audioBtn(word, label, style) {
  return '<button type="button" class="audio-btn" data-word="' + escapeHtml(word) + '"' +
         (style ? ' style="' + style + '"' : '') + '>' + (label || '🔊') + '</button>';
}
document.addEventListener('click', function (e) {
  var btn = e.target && e.target.closest ? e.target.closest('.audio-btn[data-word]') : null;
  if (btn) {
    e.stopPropagation();
    playWord(btn.getAttribute('data-word'));
  }
}, true);
