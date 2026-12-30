import { request } from './api.js';
import { $, fill, h, submitting } from './dom.js';
import { dateTime, onePhoto, summaryText } from './format.js';
import { preparePhoto } from './photo.js';

const form = $('#upload');
const alertLine = form.querySelector('[role=alert]');
let photo = null;
let choosing = 0;

const open = (ledger) => { location.href = `/ledger.html?id=${ledger.id}`; };

async function choose(file) {
  if (!file) return;
  const turn = ++choosing;
  alertLine.textContent = '';
  photo = null;
  form.classList.remove('chosen');
  try {
    const prepared = await preparePhoto(file);
    if (turn !== choosing) return;
    photo = prepared;
    const image = $('#preview');
    if (image.src) URL.revokeObjectURL(image.src);
    image.src = URL.createObjectURL(photo);
    form.classList.add('chosen');
    $('#pick-text').textContent = '다른 사진 고르기';
  } catch (error) {
    if (turn === choosing) alertLine.textContent = error.message;
  }
}

$('#photo').addEventListener('change', (event) => choose(event.target.files[0]));
for (const type of ['dragover', 'dragleave', 'drop']) {
  form.addEventListener(type, (event) => {
    event.preventDefault();
    form.classList.toggle('dragging', type === 'dragover');
    if (type !== 'drop') return;
    try {
      choose(onePhoto(event.dataTransfer.files));
    } catch (error) {
      alertLine.textContent = error.message;
    }
  });
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  submitting(form, async () => {
    if (!photo) throw new Error('먼저 장부 사진을 골라 주세요.');
    const body = new FormData();
    body.append('photo', photo, 'ledger.jpg');
    for (const name of ['title', 'year', 'openingBalance']) body.append(name, form.elements[name].value.trim());
    open(await request('/api/ledgers', { method: 'POST', body }));
  });
});

$('#sample').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    open(await request('/api/ledgers/sample', { method: 'POST' }));
  } catch (error) {
    alertLine.textContent = error.message;
    button.disabled = false;
  }
});

async function showLedgers() {
  const ledgers = await request('/api/ledgers');
  fill($('#ledgers'), ledgers.length
    ? h('ul', {}, ledgers.map((ledger) => h('li', {}, h('a', { href: `/ledger.html?id=${ledger.id}` },
      h('strong', {}, ledger.title),
      h('span', { class: ledger.status === 'FAILED' || ledger.summary.needsReview || ledger.summary.unverified ? 'attention' : '' }, summaryText(ledger)),
      h('time', { datetime: ledger.createdAt }, dateTime(ledger.createdAt))))))
    : h('p', {}, '아직 읽은 장부가 없어요. 사진을 올리거나 예시 장부를 열어 보세요.'));
}

form.elements.year.value = new Date().getFullYear();
form.elements.title.value = `${new Date().getMonth() + 1}월 장부`;
showLedgers().catch((error) => fill($('#ledgers'), h('p', { class: 'error' }, error.message)));
request('/api/engine').then((engine) => {
  const usable = engine.ready || engine.quick;
  $('#engine').textContent = engine.ready && engine.quick ? '사진과 장부는 이 컴퓨터에 저장돼요.'
    : engine.ready ? '지금은 초안과 교차 확인 없이 꼼꼼히 읽기만 해요. 서버 기록에서 빠른 읽기가 꺼진 이유를 확인해 주세요.'
    : engine.quick ? '지금은 빠른 읽기만 쓸 수 있어요. 읽은 칸을 모두 확인해 주세요.' : engine.message;
  $('#engine').classList.toggle('error', !usable);
}).catch(() => {});
