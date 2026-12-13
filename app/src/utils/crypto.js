function base64ToBytes(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) {
    bytes[i] = bin.charCodeAt(i);
  }
  return bytes;
}

/**
 * Unwraps either a plain envelope `{ encrypted: false, data }`
 * or decrypts an AES-256-GCM envelope `{ encrypted: true, salt, iv, iter, ciphertext }`.
 */
export async function unwrapEnvelope(envelope, accessKey) {
  if (!envelope || typeof envelope !== 'object') {
    throw new Error('数据格式无效');
  }

  // Backward compatibility with legacy plain JSON payloads
  if (envelope.encrypted === undefined) {
    return { encrypted: false, data: envelope };
  }

  if (!envelope.encrypted) {
    return { encrypted: false, data: envelope.data };
  }

  const keyStr = (accessKey || '').trim();
  if (!keyStr) {
    const err = new Error('NEED_ACCESS_KEY');
    err.code = 'NEED_ACCESS_KEY';
    throw err;
  }

  if (!window.crypto?.subtle) {
    throw new Error('当前环境不支持 WebCrypto 解密');
  }

  try {
    const enc = new TextEncoder();
    const baseKey = await window.crypto.subtle.importKey(
      'raw',
      enc.encode(keyStr),
      'PBKDF2',
      false,
      ['deriveKey']
    );

    const aesKey = await window.crypto.subtle.deriveKey(
      {
        name: 'PBKDF2',
        salt: base64ToBytes(envelope.salt),
        iterations: envelope.iter || 100000,
        hash: 'SHA-256'
      },
      baseKey,
      { name: 'AES-GCM', length: 256 },
      false,
      ['decrypt']
    );

    const plainBuffer = await window.crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: base64ToBytes(envelope.iv) },
      aesKey,
      base64ToBytes(envelope.ciphertext)
    );

    const jsonText = new TextDecoder().decode(plainBuffer);
    return { encrypted: true, data: JSON.parse(jsonText) };
  } catch {
    const err = new Error('INVALID_ACCESS_KEY');
    err.code = 'INVALID_ACCESS_KEY';
    throw err;
  }
}
