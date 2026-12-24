export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function send(path, { method = 'GET', body } = {}) {
  const headers = {};
  if (method !== 'GET') headers['X-Ledger'] = '1';
  const form = body instanceof FormData;
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch(path, { method, headers, cache: 'no-store', body: form || body === undefined ? body : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, 'OFFLINE', '서버에 연결하지 못했습니다. 서버가 켜져 있는지 확인하세요.');
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, problem?.code ?? 'UNKNOWN', problem?.message ?? '요청을 처리하지 못했습니다. 다시 시도하세요.');
  }
  return response;
}

export async function request(path, options) {
  const response = await send(path, options);
  return response.status === 204 ? null : response.json();
}

export const download = async (path) => (await send(path)).blob();
