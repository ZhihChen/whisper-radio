/* 晚风电台 · 前端主控
 * 三个精髓（来自原型实测）：
 * 1. 持久单一 audio 传输：节目刷新不换 audio 对象，避免打断播放。
 * 2. 音频是唯一节目时钟：进度以 audio.currentTime 为准，轮询只同步节目结构。
 * 3. 断点续听：进度存 localStorage，刷新后接着听。
 */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const audio = $('audio');
  const clock = n => Number.isFinite(n) ? Math.floor(n / 60) + ':' + String(Math.floor(n % 60)).padStart(2, '0') : '—';

  const radio = {
    state: null,
    selected: '',
    position: 0,
    loading: false,
    finished: false,
    polling: false,
    lastSave: 0,
    bars: [...document.querySelectorAll('#meter i')],

    get program() { return this.state?.program; },
    get segments() { return this.program?.segments || []; },
    get current() { return this.segments.find(s => s.id === this.selected); },
    get isPlaying() { return !audio.paused || this.loading; },

    note(t) { $('note').textContent = t || ''; },

    // 从后端拉取最新节目状态（2.5s 轮询）
    async refresh() {
      if (this.polling) return;
      this.polling = true;
      try {
        const res = await fetch('/api/music');
        if (!res.ok) return;
        this.accept(await res.json());
      } catch (_) { /* 网络抖动忽略，下轮再取 */ }
      finally { this.polling = false; }
    },

    accept(state) {
      // 旧 revision 直接丢弃，防止乱序响应覆盖新节目
      if (this.state && (state.revision || 0) < (this.state.revision || 0)) return;
      const oldId = this.program?.id, newId = state.program?.id;
      const changed = oldId !== newId;
      if (changed) {
        this.position = 0; this.finished = false;
        audio.pause(); audio.removeAttribute('src'); audio.load();
        const local = this._local();
        const prog = (local?.program === newId && local.updated > (state.playback?.updated || 0)) ? local : (state.playback || {});
        this.selected = this.segments.some(s => s.id === prog.segment) ? prog.segment : this.segments[0]?.id || '';
        this.position = prog.program === newId ? Math.max(0, prog.position || 0) : 0;
        this.finished = prog.program === newId && prog.status === 'ended';
        this.note(this.finished ? '这期听完了，可点任意一段重听' : this.position > 0 ? '已保留进度，点播放接着听' : '');
      }
      this.state = state;
      if (changed) { this.renderQueue(); this.emoteForSegment(); }
      this.paint();
    },

    // 播放/暂停：按段落类型 speech/bilibili 决定音频源
    async play() {
      const seg = this.current;
      if (!seg) return;
      if (seg.type === 'speech') {
        if (seg.audio) audio.src = seg.audio;
        else { this.note('这段主持词还没有配音；可导出整期 MP3 后收听'); return; }
      } else {
        // 先请后端预解析流地址，再由 /api/music/stream 代理
        await fetch('/api/music/prepare', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ bvid: seg.bvid }) }).catch(() => {});
        audio.src = '/api/music/stream?bvid=' + encodeURIComponent(seg.bvid);
      }
      try { await audio.play(); this.finished = false; }
      catch (e) { this.note('点一下播放按钮即可开始'); }
      this.paint();
    },

    toggle() { if (this.isPlaying) { audio.pause(); } else { this.play(); } },

    async next(auto = false) {
      const i = this.segments.indexOf(this.current);
      if (i < this.segments.length - 1) { await this.select(this.segments[i + 1].id); }
      else if (auto) { this.finished = true; this.save(); this.paint(); }
    },

    async prev() {
      const i = this.segments.indexOf(this.current);
      if (i > 0) await this.select(this.segments[i - 1].id);
    },

    async select(id) {
      this.selected = id; this.position = 0;
      audio.pause(); audio.removeAttribute('src'); audio.load();
      this.emoteForSegment();
      if (this.isPlaying) await this.play();
      this.save(); this.paint();
    },

    renderQueue() {
      const list = $('queue-list');
      list.replaceChildren();
      if (!this.segments.length) {
        const li = document.createElement('li'); li.className = 'empty';
        li.textContent = '还没有节目，Agent 编排后会出现在这里'; list.appendChild(li); return;
      }
      this.segments.forEach((s, i) => {
        const li = document.createElement('li');
        li.dataset.id = s.id;
        const kind = s.type === 'speech' ? '主持' : '歌曲';
        li.innerHTML = `<span class="idx">${i + 1}</span><span class="kind">${kind}</span>` +
          `<span class="txt"></span>`;
        li.querySelector('.txt').textContent = s.type === 'speech' ? (s.text || '').slice(0, 40) : (s.title || s.bvid || '');
        li.onclick = () => this.select(s.id);
        list.appendChild(li);
      });
    },

    // 形象联动：只在段落切换时触发一次，避免 timeupdate 高频重启动作。
    emoteForSegment() {
      const s = this.current;
      if (!window.AvatarHost || !s) return;
      if (this.finished) window.AvatarHost.onEnd();
      else if (s.type === 'speech') window.AvatarHost.onSpeech();
      else window.AvatarHost.onSong();
    }

    paint() {
      const s = this.current, i = this.segments.indexOf(s);
      $('program-title').textContent = this.program?.title || '还没有节目';
      $('segment-label').textContent = s ? (s.type === 'speech' ? '主持 · ' : '歌曲 · ') + (s.title || (s.text || '').slice(0, 22) || '电台主持') : '发一段话，说说想听什么氛围';
      $('caption').textContent = s?.type === 'speech' ? (s.text || '') : '';
      $('seg-count').textContent = this.segments.length ? `· ${this.segments.length} 段` : '';
      $('radio-status').textContent = !s ? '等你点一首' : this.loading ? '准备中' : !audio.paused ? (s.type === 'speech' ? '正在主持' : '正在播放') : this.finished ? '本期听完' : '已暂停';
      $('play').textContent = !audio.paused ? '❚❚' : this.finished ? '↻' : '▶';
      $('play').disabled = !s;
      $('prev').disabled = i <= 0;
      $('next').disabled = i < 0 || i >= this.segments.length - 1;
      [...list()].forEach(li => li.classList.toggle('active', li.dataset.id === this.selected));
      $('time-now').textContent = clock(this.position);
      $('time-total').textContent = clock(audio.duration);
      if (!this.seeking) $('seek').value = audio.duration ? (this.position / audio.duration * 100) : 0;
      document.body.classList.toggle('playing', !audio.paused);
    },

    save(force = false) {
      if (!force && Date.now() - this.lastSave < 5000) return;
      this.lastSave = Date.now();
      try {
        localStorage.setItem('whisper-radio-progress', JSON.stringify({
          program: this.program?.id, segment: this.selected,
          position: this.position, status: audio.paused ? 'paused' : 'playing', updated: Date.now(),
        }));
      } catch (_) {}
    },

    _local() { try { return JSON.parse(localStorage.getItem('whisper-radio-progress') || 'null'); } catch (_) { return null; } },
  };
  const list = () => document.querySelectorAll('#queue-list li[data-id]');

  // 音频事件
  audio.addEventListener('play', () => { radio.finished = false; radio.paint(); });
  audio.addEventListener('pause', () => { radio.save(); radio.paint(); });
  audio.addEventListener('timeupdate', () => {
    if (audio.readyState) radio.position = audio.currentTime;
    radio.save(); radio.paint();
  });
  audio.addEventListener('loadedmetadata', () => radio.paint());
  audio.addEventListener('ended', () => radio.next(true));
  audio.addEventListener('error', () => { if (audio.getAttribute('src')) radio.note('这段暂时无法播放，可点下一段'); radio.paint(); });

  // 控件
  $('play').onclick = () => radio.toggle();
  $('next').onclick = () => radio.next();
  $('prev').onclick = () => radio.prev();
  let seeking = false;
  $('seek').oninput = () => { seeking = true; $('time-now').textContent = clock(audio.duration * $('seek').value / 100); };
  $('seek').onchange = () => { seeking = false; if (audio.readyState && Number.isFinite(audio.duration)) { audio.currentTime = audio.duration * $('seek').value / 100; radio.position = audio.currentTime; radio.save(); } };

  // 主循环
  radio.refresh();
  setInterval(() => radio.refresh(), 2500);
  window.addEventListener('pagehide', () => radio.save(true));
})();
