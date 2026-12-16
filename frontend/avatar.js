/* 晚风电台 · Live2D 形象适配层（默认八千代辉夜姬）
 *
 * 加载链路：/api/avatar 取配置 → 按序加载渲染库 → import live2d-view.js
 *           → create(canvas, asset, audioLevel) → 随播放状态联动表情/动作。
 *
 * 设计原则（与音频时钟一致）：形象是"呈现层"，绝不参与播放控制。
 * 任何一步失败都静默降级为 CSS 占位形象，不影响听歌。
 */
(() => {
  'use strict';
  const state = { renderer: null, level: 0, timer: 0, ready: false };

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error('渲染库加载失败: ' + src));
      document.head.appendChild(s);
    });
  }

  function layout() {
    if (!state.renderer) return;
    const w = window.innerWidth, h = window.innerHeight;
    state.renderer.layout({
      width: w, height: h,
      mobile: w < 720,
      zoom: w < 720 ? 1.0 : 1.15,
      // 原型默认把人物放在 x=0.32；把界面卡片推到右侧，故这里微调到左中。
      offset: { x: 0, y: 0 },
    });
  }

  // 伪电平：播放时按时间跳动驱动口型，暂停归零。
  // 不用 Web Audio Analyser，避免外部音频流触发 CORS 污染。
  function startMeter() {
    clearInterval(state.timer);
    state.timer = setInterval(() => {
      const playing = document.body.classList.contains('playing');
      state.level = playing
        ? 0.22 + 0.55 * Math.abs(Math.sin(Date.now() / 190)) * (0.6 + Math.random() * 0.4)
        : 0;
    }, 80);
  }

  function emote(kind, name) {
    if (!state.ready || !state.renderer) return;
    try { state.renderer.action({ kind, name }); } catch (_) { /* 模型无该动作则忽略 */ }
  }

  async function init() {
    try {
      const res = await fetch('/api/avatar');
      if (!res.ok) return;
      const cfg = await res.json();
      if (!cfg.enabled) return;

      // 顺序敏感：pixi 核心 → Cubism Core → display 插件 → 入口
      for (const lib of cfg.libs) await loadScript(lib);
      const mod = await import(cfg.renderer);
      const canvas = document.getElementById('avatar-canvas');
      if (!canvas) return;

      state.renderer = await mod.create(canvas, cfg.asset, () => state.level);
      state.ready = true;
      layout();
      window.addEventListener('resize', layout);
      canvas.addEventListener('pointerdown', () => {
        try { state.renderer.touch(); } catch (_) {}
      });
      document.addEventListener('visibilitychange', () => {
        try { document.hidden ? state.renderer.pause() : state.renderer.resume(); } catch (_) {}
      });
      document.body.classList.add('has-avatar');
      startMeter();
    } catch (e) {
      console.info('[avatar] 形象不可用，已降级为占位形象：', e.message);
    }
  }

  // 供 radio.js 调用的桥接接口
  window.AvatarHost = {
    init,
    onSpeech() { emote('expression', 'smile'); emote('motion', 'Greet'); },
    onSong() { emote('motion', 'Idle'); },
    onEnd() { emote('expression', 'tears'); },
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
