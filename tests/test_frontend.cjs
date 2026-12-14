const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

class Element {
  constructor() {
    this.listeners = {};
    this.options = [];
    this.value = '';
    this.files = [];
    this.disabled = false;
    this.checked = false;
    this.classList = { add() {}, remove() {}, toggle() {} };
  }
  add(option) { this.options.push(option); if (option.selected) this.value = option.value; }
  addEventListener(event, callback) { this.listeners[event] = callback; }
  get selectedOptions() { return this.options.filter(option => option.value === this.value); }
  reportValidity() { return true; }
  removeAttribute() {}
}

const ids = ['form', 'submit', 'status', 'transcript', 'result', 'audio', 'record', 'record-label', 'recording-time',
  'progress-wrap', 'progress', 'progress-caption', 'language', 'mode', 'device', 'beams', 'chunk-seconds',
  'temperature', 'max-tokens', 'timestamps', 'timestamps-result', 'timed-text', 'global-dictation',
  'dictation-button-label', 'dictation-status', 'shortcut-modifiers', 'shortcut-key', 'dictation-action',
  'version-warning', 'alignment-warning', 'copy', 'download', 'download-timestamps'];
const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
elements.language.value = 'es'; elements.mode.value = 'verbatim';
elements.temperature.value = '0'; elements['max-tokens'].value = '0'; elements.beams.value = '1';
elements['shortcut-modifiers'].options = [{value: '2', text: 'Ctrl +'}]; elements['shortcut-modifiers'].value = '2';
elements['dictation-action'].options = [{value: 'paste', text: 'Pegar'}]; elements['dictation-action'].value = 'paste';

let resolvePermission, rejectPermission, uploads = 0, stopped = false;
const navigator = {mediaDevices: {getUserMedia: () => new Promise((resolve, reject) => {
  resolvePermission = resolve; rejectPermission = reject;
})}};
class Recorder {
  constructor() { this.state = 'inactive'; this.mimeType = 'audio/webm'; Recorder.instance = this; }
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.onstop(); }
}
class XHR { constructor() { this.upload = {}; } open() {} send() { uploads++; } }
class Option { constructor(text, value, _defaultSelected, selected) { Object.assign(this, {text, value, selected}); } }
const advanced = ['device', 'beams', 'chunk-seconds', 'temperature', 'max-tokens', 'timestamps'].map(id => elements[id]);
const context = vm.createContext({
  document: {querySelector: selector => elements[selector.slice(1)], querySelectorAll: () => advanced},
  window: {MediaRecorder: Recorder}, navigator, MediaRecorder: Recorder, XMLHttpRequest: XHR, Option,
  localStorage: {getItem: () => null, setItem() {}}, sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  fetch: async url => ({ok: true, json: async () => url === '/version-aplicacion' ? {advanced_options: true} : {active: false}}),
  setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout, File, Blob, URL, console,
});
const html = fs.readFileSync('templates/index.html', 'utf8');
vm.runInContext(html.match(/<script>([\s\S]*?)<\/script>/)[1], context);

(async () => {
  elements.audio.files = [new File(['audio'], 'sample.wav')];
  const firstAttempt = elements.record.listeners.click();
  assert.equal(elements.submit.disabled, true, 'La carga debe bloquearse mientras se solicita el micrófono');
  elements.form.listeners.submit({preventDefault() {}});
  assert.equal(uploads, 0, 'No se debe iniciar otro trabajo durante la solicitud');
  const denied = new Error('denied'); denied.name = 'NotAllowedError'; rejectPermission(denied);
  await firstAttempt;
  assert.equal(elements.submit.disabled, false, 'El formulario debe recuperarse si se rechaza el permiso');

  const secondAttempt = elements.record.listeners.click();
  resolvePermission({getTracks: () => [{stop: () => { stopped = true; }}]});
  await secondAttempt;
  assert.equal(elements.submit.disabled, true);
  Recorder.instance.onerror();
  Recorder.instance.stop();
  assert.equal(stopped, true);
  assert.equal(elements.submit.disabled, false, 'El formulario debe recuperarse al detener la grabación');
  assert.equal(uploads, 0, 'No se debe enviar una grabación fallida');
  console.log('OK: permiso pendiente, rechazo y recuperación de grabación.');
})().catch(error => { console.error(error); process.exitCode = 1; });
