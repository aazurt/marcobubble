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
        <h2 className="lock-title">输入访问密码</h2>
        <p className="lock-desc">密码请找把 App 分享给你的人要。</p>

        <form onSubmit={handleSubmit} className="lock-form">
          <div className="lock-input-wrap">
            <input
              type={showKey ? 'text' : 'password'}
              className="lock-input"
              placeholder="访问密码"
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
            {loading ? '正在进入...' : '进入'}
          </button>
        </form>
      </div>
    </div>
  );
}
