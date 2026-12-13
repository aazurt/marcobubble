import React, { useState } from 'react';
import { APP_VERSION } from '../config';
import { sendTestNotification } from '../utils/notifications';

export default function SettingsModal({
  isOpen,
  onClose,
  isEncrypted,
  hasSavedKey,
  onSaveKey,
  onClearKey,
  updateInfo,
  checkingUpdate,
  onCheckUpdate
}) {
  const [newKey, setNewKey] = useState('');
  const [testMsg, setTestMsg] = useState('');

  if (!isOpen) return null;

  const handleKeySave = (e) => {
    e.preventDefault();
    if (!newKey.trim()) return;
    onSaveKey(newKey.trim());
    setNewKey('');
    onClose();
  };

  const handleTestNotify = async () => {
    setTestMsg('正在发送测试通知...');
    const res = await sendTestNotification();
    setTestMsg(res.message);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3 className="modal-title">设置与更新</h3>
          <button type="button" className="modal-close" onClick={onClose}>
            ✕
          </button>
        </div>

        <section className="modal-section">
          <div className="modal-section-title">版本与更新</div>
          <div className="settings-row">
            <span>当前版本</span>
            <span className="ver-pill">v{APP_VERSION}</span>
          </div>

          {updateInfo?.hasUpdate ? (
            <div className="update-box">
              <div className="update-box-title">
                发现新版本 v{updateInfo.latestVersion}
              </div>
              {updateInfo.releaseNotes && (
                <div className="update-box-notes">{updateInfo.releaseNotes}</div>
              )}
              <a
                href={updateInfo.apkUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="primary-action-btn"
              >
                下载新版 APK
              </a>
            </div>
          ) : (
            <button
              type="button"
              className="secondary-action-btn"
              onClick={onCheckUpdate}
              disabled={checkingUpdate}
            >
              {checkingUpdate
                ? '正在检查更新...'
                : updateInfo
                ? `已是最新版 (v${updateInfo.latestVersion})`
                : '检查应用更新'}
            </button>
          )}
        </section>

        <section className="modal-section">
          <div className="modal-section-title">匿名访问密钥（端到端加密）</div>
          <div className="settings-hint">
            当前数据状态：
            <strong>{isEncrypted ? '已开启加密保护' : '未加密（公开模式）'}</strong>
            。在 GitHub Secrets 配置 <code>APP_ACCESS_KEY</code> 后即自动启用加密。
          </div>

          <form onSubmit={handleKeySave} className="key-form">
            <input
              type="password"
              className="lock-input"
              placeholder={hasSavedKey ? '输入新密钥以替换...' : '预先填入访问密钥...'}
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
            />
            <button type="submit" className="secondary-action-btn" disabled={!newKey.trim()}>
              保存密钥并刷新
            </button>
          </form>

          {hasSavedKey && (
            <button
              type="button"
              className="danger-outline-btn"
              onClick={() => {
                onClearKey();
                onClose();
              }}
            >
              清除本地密钥（锁定应用）
            </button>
          )}
        </section>

        <section className="modal-section">
          <div className="modal-section-title">小米 / 安卓通知测试</div>
          <div className="settings-hint">
            小米 HyperOS 需在「设置 → 应用管理 → MacroBubble → 通知管理」中打开「允许通知」与「悬浮通知」。
          </div>
          <button
            type="button"
            className="secondary-action-btn"
            onClick={handleTestNotify}
          >
            发送一条测试弹窗通知
          </button>
          {testMsg && <div className="test-msg">{testMsg}</div>}
        </section>
      </div>
    </div>
  );
}
