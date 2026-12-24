export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const cookie = (name) => document.cookie.split('; ')
  .find((part) => part.startsWith(`${name}=`))?.slice(name.length + 1);

export async function request(path, { method = 'GET', body, headers = {} } = {}) {
  const sent = { Accept: 'application/json', ...headers };
  if (body !== undefined) sent['Content-Type'] = 'application/json';
  const csrf = method === 'GET' ? null : cookie('XSRF-TOKEN');
  if (csrf) sent['X-XSRF-TOKEN'] = decodeURIComponent(csrf);

  let response;
  try {
    response = await fetch(path, {
      method, headers: sent, cache: 'no-store', body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'OFFLINE', '서버에 연결하지 못했습니다. 인터넷 연결을 확인하고 다시 시도하세요.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, data?.code ?? 'UNKNOWN', data?.message ?? '요청을 처리하지 못했습니다. 잠시 뒤 다시 시도하세요.');
  }
  return data;
}

/** 제작사 화면용 요청. 로그인이 풀렸으면 로그인 화면으로 보낸다. */
export async function makerRequest(path, options) {
  try {
    return await request(path, options);
  } catch (error) {
    if (error.status === 401) location.replace('/login.html');
    throw error;
  }
}
