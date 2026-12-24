/** 요소를 만든다. 문자열은 항상 텍스트로 들어가므로 HTML로 해석되지 않는다. */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

/** 부모의 내용을 바꾼다. h와 같이 null과 false는 건너뛴다. */
export function fill(parent, ...children) {
  parent.replaceChildren(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
}

export const $ = (selector) => document.querySelector(selector);

/** 폼 제출 동안 버튼을 잠그고, 실패하면 폼 안의 오류 자리에 이유를 적는다. */
export async function submitting(form, action) {
  const buttons = [...form.querySelectorAll('button')];
  const error = form.querySelector('[role=alert]');
  error.textContent = '';
  buttons.forEach((button) => { button.disabled = true; });
  try {
    return await action();
  } catch (problem) {
    error.textContent = problem.message;
    return undefined;
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}
