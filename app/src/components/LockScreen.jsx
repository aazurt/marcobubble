import React, { useState } from 'react';

export default function LockScreen({ errorMsg, onUnlock, loading }) {
  const [keyInput, setKeyInput] = useState('');
  const [showKey, setShowKey] = useState(false);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!keyInput.trim() || loading) return;
    onUnlock(keyInput.trim());
  };

  return (
    <div className="lock-screen">
      <div className="lock-card">
        <div className="lock-icon">🔐</div>
        <h2 className="lock-title">MacroBubble 访问验证</h2>
        <p className="lock-desc">
          当前看板数据已启用 AES-256-GCM 端到端加密。请输入你在 GitHub Secrets
          中配置的匿名访问密钥（<code>APP_ACCESS_KEY</code>）以解锁查看。
        </p>

        <form onSubmit={handleSubmit} className="lock-form">
          <div className="lock-input-wrap">
            <input
              type={showKey ? 'text' : 'password'}
              className="lock-input"
              placeholder="输入匿名访问密钥..."
              value={keyInput}
              onChange={(e) => setKeyInput(e.target.value)}
              autoFocus
            />
            <button
              type="button"
              className="lock-toggle-btn"
              onClick={() => setShowKey((v) => !v)}
            >
              {showKey ? '隐藏' : '显示'}
            </button>
          </div>

          {errorMsg && <div className="lock-error">{errorMsg}</div>}

          <button
            type="submit"
            className="lock-submit-btn"
            disabled={!keyInput.trim() || loading}
          >
            {loading ? '正在解密...' : '解锁看板'}
          </button>
        </form>

        <div className="lock-footnote">
          密钥仅保存在本机浏览器/App 存储中，不会上传到任何第三方服务器。
        </div>
      </div>
    </div>
  );
}
