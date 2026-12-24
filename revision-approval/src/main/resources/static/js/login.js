import { request } from './api.js';
import { $, submitting } from './dom.js';

const form = $('form');
const session = await request('/api/session').catch((error) => {
  form.querySelector('[role=alert]').textContent = error.message;
});
if (session?.authenticated) location.replace('/');

form.addEventListener('submit', (event) => {
  event.preventDefault();
  submitting(form, async () => {
    await request('/api/session');
    await request('/api/login', { method: 'POST', body: { password: form.elements.password.value } });
    location.replace('/');
  });
});
