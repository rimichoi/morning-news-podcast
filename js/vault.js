// 잠근 방송을 푼다. 형식은 maker/vault.py 와 같다: "MB1" + iv(12) + AES-256-GCM, 열쇠는 SHA-256(암호)

const KEY_NAME = 'vault_key';

export const hasKey = () => localStorage.getItem(KEY_NAME) !== null;

export const isSealed = (buffer) => new TextDecoder().decode(buffer.slice(0, 3)) === 'MB1';

async function open(buffer, hexKey) {
    if (!isSealed(buffer)) throw new Error('잠근 파일이 아닙니다');
    const raw = Uint8Array.from(hexKey.match(/../g), (byte) => parseInt(byte, 16));
    const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
    return crypto.subtle.decrypt({ name: 'AES-GCM', iv: buffer.slice(3, 15) }, key, buffer.slice(15));
}

/** 저장된 열쇠로 푼다. 열쇠가 틀리면 OperationError */
export const unseal = (buffer) => open(buffer, localStorage.getItem(KEY_NAME));

export async function unlock(passphrase, sealed) {
    const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(passphrase.trim()));
    const hexKey = Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0')).join('');
    try {
        await open(sealed, hexKey);
    } catch (error) {
        if (error.name === 'OperationError') return false;
        throw error;
    }
    localStorage.setItem(KEY_NAME, hexKey);
    return true;
}
