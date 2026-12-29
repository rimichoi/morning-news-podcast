// 순수 헬퍼 함수 (날짜/문자열 포맷)

/** HTML 이스케이프 (innerHTML 주입 안전) */
export function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str == null ? '' : String(str);
    return div.innerHTML;
}

/** ISO/날짜 문자열 -> "YYYY.MM.DD(요일)". 파싱 실패 시 원본 반환 */
export function formatDate(dateStr) {
    const date = new Date(dateStr);
    if (isNaN(date.getTime())) return dateStr || '';
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    const days = ['일', '월', '화', '수', '목', '금', '토'];
    return `${year}.${month}.${day}(${days[date.getDay()]})`;
}

/** 오늘 날짜 "YYYY-MM-DD" */
export function todayId() {
    const now = new Date();
    return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
}

/** 초 -> "M:SS" */
export function formatTime(seconds) {
    if (isNaN(seconds)) return '0:00';
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    return `${mins}:${String(secs).padStart(2, '0')}`;
}

/** value를 [min, max] 범위로 제한 */
export function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}
