// 浏览器端流程测试：学生复习闪卡 + 检测答题 + 成绩提交
const { chromium } = require('playwright-core');

(async () => {
  const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium-1194/chrome-linux/chrome' });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } }); // iPhone 尺寸
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });

  // 找到测试班级的班级码（登录后台读取）
  await page.goto('http://localhost:5000/admin/login');
  await page.fill('input[name=username]', 'admin');
  await page.fill('input[name=password]', 'admin123');
  await page.click('button[type=submit]');
  await page.waitForSelector('.code-badge');
  const code = await page.locator('.code-badge').last().textContent();
  console.log('class code:', code);

  // 预设学生姓名，避免 prompt 阻塞
  await page.goto('http://localhost:5000/s/' + code);
  await page.evaluate(() => localStorage.setItem('vocab_student_name', '浏览器测试生'));

  // ---- 复习模式 ----
  await page.click('.list-item');                       // 进入课次
  await page.click('a.btn.block:not(.green)');          // 复习模式
  await page.waitForSelector('.flashcard .word');
  const firstWord = await page.locator('.flashcard .word').textContent();
  console.log('flashcard word:', firstWord);
  await page.click('.flashcard');                       // 翻面
  await page.waitForSelector('.flashcard .meaning');
  console.log('meaning revealed ok');
  // 标一个不认识 → 应重新入队；然后全部点认识直到完成
  await page.click('.judge-row .btn.red');
  for (let i = 0; i < 12; i++) {
    const done = await page.locator('text=已全部过完').count();
    if (done) break;
    await page.click('.flashcard');
    await page.waitForSelector('.judge-row .btn.green');
    await page.click('.judge-row .btn.green');
  }
  const finished = await page.locator('text=已全部过完').count();
  console.log('review finished:', finished > 0);
  const hasUnknownSummary = await page.locator('text=需重点记忆').count();
  console.log('unknown words summary shown:', hasUnknownSummary > 0);

  // ---- 检测模式 ----
  await page.click('a.btn.block.green');                // 去检测
  await page.waitForSelector('input[name=mode]');
  // 只留看词选义+看义选词（避免拼写题需要真实输入正确答案——不，拼写也测，故意答错看反馈）
  await page.click('button.btn.block.green');           // 开始检测（默认题型）
  await page.waitForSelector('.quiz-question, #spell-input');

  let answered = 0;
  for (let i = 0; i < 20; i++) {
    if (await page.locator('.score-circle').count()) break;
    if (await page.locator('#spell-input').count()) {
      await page.fill('#spell-input', 'wronganswer');   // 故意答错
      await page.click('.card .row .btn');
    } else {
      await page.click('.option >> nth=0');             // 随便选一个
    }
    await page.waitForSelector('#next-row .btn');
    answered++;
    await page.click('#next-row .btn');
    await page.waitForTimeout(120);
  }
  await page.waitForSelector('.score-circle', { timeout: 5000 });
  const scoreText = await page.locator('.score-circle').textContent();
  console.log('quiz finished, answered', answered, 'score circle:', scoreText.trim().replace(/\s+/g, ' '));
  const wrongReview = await page.locator('text=错词回顾').count();
  console.log('wrong-word review section:', wrongReview > 0 ? 'shown' : 'none (all correct)');

  // ---- 后台确认成绩到账 ----
  await page.goto('http://localhost:5000/admin');
  const resultsLink = await page.locator('a:has-text("成绩")').last().getAttribute('href');
  await page.goto('http://localhost:5000' + resultsLink);
  const hasRecord = await page.locator('text=浏览器测试生').count();
  console.log('teacher sees browser-test record:', hasRecord > 0);

  console.log('JS errors:', errors.length ? errors : 'none');
  await browser.close();
  if (errors.length || !finished || !hasRecord) process.exit(1);
  console.log('BROWSER TEST PASSED');
})().catch(e => { console.error('TEST FAILED:', e.message); process.exit(1); });
